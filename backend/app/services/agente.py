"""Lógica de las rutas /api/ai/cotizaciones/{id}/responder y /confirmar (CT-004 / CT-005) con Idempotency-Key.

INT-002: el análisis de fotografías vive SOLO en `app.ai_agents` (ruta, límites, CT-006 e idempotencia persistente de P1); este módulo ya no
llama a ningún proveedor. `responder` aplica la lógica semántica de P1 (contenido de cajas, reparto, variantes, peso, desconocido, reenriquecimiento
del catálogo) mediante `app.ai_agents.persistencia.puente`, en UNA transacción con la cotización bloqueada, y deja el estado del agente (P1) y el
inventario de P2 coherentes. `confirmar` conserva el motor de P2 (validación, cálculo, precio, PDF, caso) y rechaza si hay un análisis en curso.

Idempotency-Key (SolicitudIdempotente, ámbito = cotización + clave + operación + huella): la llave se reserva (commit) antes de actuar. Una
repetición de una acción terminada recibe la misma respuesta; una que llega mientras la primera sigue en curso recibe 409 solicitud_en_curso.
Si la acción falla, la llave se libera y el reintento vuelve a ejecutarla. (El análisis usa `ai_operaciones`, con su propio ámbito.)
"""

import hashlib
from datetime import timedelta

from sqlalchemy import delete, func, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai_agents.persistencia import puente
from app.errors import AppError
from app.models import SolicitudIdempotente
from app.schemas.contrato import ConfirmacionInventario, RespuestaAccion
from app.services import cotizaciones

# Una llave reservada por una petición que murió (reinicio del proceso) se puede volver a tomar.
RESERVA_VENCIDA = timedelta(minutes=10)


# --- responder y confirmar -------------------------------------------------------


def responder(db: Session, cotizacion_id: str, respuesta: RespuestaAccion, clave: str | None) -> tuple[dict, bool]:
    """Guarda la respuesta a una pregunta y devuelve el estado (inventario y preguntas pendientes). Nunca llama a un proveedor de IA.

    La lógica semántica es la de P1: el contenido de una caja ("libros", "2 de ropa y 3 de libros") toma las medidas y el peso del catálogo
    (o reparte las cajas conservando la cantidad total), el peso manual y el desconocido no inventan nada y lo que dijo la persona conserva su procedencia.
    """
    firma = _huella("responder", respuesta.model_dump_json())
    previa = _reservar(db, cotizacion_id, clave, "responder", firma)
    if previa is not None:
        return previa, True
    try:
        cuerpo = puente.aplicar_respuesta(db, cotizacion_id, respuesta).model_dump(mode="json")
        _completar(db, cotizacion_id, clave, cuerpo)
        db.commit()
    except Exception:
        _liberar(db, cotizacion_id, clave)
        raise
    return cuerpo, False


def confirmar(
    db: Session, cotizacion_id: str, confirmacion: ConfirmacionInventario, clave: str | None
) -> tuple[dict, bool]:
    """Confirma el inventario editado y calcula la cotización (o la deja en revisión manual). El motor de cálculo es el de P2."""
    firma = _huella("confirmar", confirmacion.model_dump_json())
    previa = _reservar(db, cotizacion_id, clave, "confirmar", firma)
    if previa is not None:
        return previa, True
    try:
        puente.preparar_confirmacion(db, cotizacion_id, confirmacion.inventario, confirmacion.ids_eliminados)  # bloquea, cierra lo vencido, 409 si hay foto en análisis, 422 si degrada datos
        estado = cotizaciones.confirmar_inventario(db, cotizacion_id, confirmacion.inventario)
        puente.sincronizar_tras_confirmar(db, cotizacion_id)  # el estado del agente refleja lo confirmado / en revisión manual
        cuerpo = estado.model_dump(mode="json")
        _completar(db, cotizacion_id, clave, cuerpo)
        db.commit()
    except Exception:
        _liberar(db, cotizacion_id, clave)
        raise
    return cuerpo, False


# --- Idempotency-Key ---------------------------------------------------------------


def _huella(*partes: str) -> str:
    return hashlib.sha256("\x1f".join(partes).encode()).hexdigest()


def _reservar(db: Session, cotizacion_id: str, clave: str | None, operacion: str, huella: str) -> dict | None:
    """Respuesta de una petición anterior con la misma llave, o None tras reservar la llave (commit).

    409 solicitud_en_curso si otra petición con la llave sigue trabajando.
    """
    cotizacion = cotizaciones.cargar(db, cotizacion_id)  # 404 si no existe, con o sin llave
    if not clave:
        return None
    llave = (cotizacion.id, clave)
    fila = db.get(SolicitudIdempotente, llave, populate_existing=True)
    if fila is None:
        try:
            with db.begin_nested():
                db.add(SolicitudIdempotente(cotizacion_id=cotizacion.id, clave=clave, operacion=operacion, huella=huella))
                db.flush()
            db.commit()
            return None
        except IntegrityError:  # otra petición la reservó a la vez
            fila = db.get(SolicitudIdempotente, llave, populate_existing=True)
    if fila.operacion != operacion or fila.huella != huella:
        raise AppError(
            422,
            "idempotency_key_reutilizada",
            "Esa Idempotency-Key ya se usó con otra petición; genera una nueva para esta acción",
            {"operacion": fila.operacion},
        )
    if fila.respuesta is not None:
        return fila.respuesta
    # Reserva sin respuesta: la otra petición sigue (409) o murió sin terminar (se retoma).
    retomada = db.execute(
        update(SolicitudIdempotente)
        .where(
            SolicitudIdempotente.cotizacion_id == cotizacion.id,
            SolicitudIdempotente.clave == clave,
            SolicitudIdempotente.respuesta.is_(None),
            SolicitudIdempotente.creado_en < func.now() - RESERVA_VENCIDA,
        )
        .values(creado_en=func.now())
    ).rowcount
    db.commit()
    if retomada:
        return None
    raise AppError(
        409,
        "solicitud_en_curso",
        "Esta acción todavía se está procesando; espera unos segundos y vuelve a intentarlo",
    )


def _completar(db: Session, cotizacion_id: str, clave: str | None, respuesta: dict) -> None:
    """Guarda la respuesta en la reserva (el llamador hace commit junto con el resultado)."""
    if not clave:
        return
    cotizacion = cotizaciones.cargar(db, cotizacion_id)
    fila = db.get(SolicitudIdempotente, (cotizacion.id, clave), populate_existing=True)
    if fila is not None:
        fila.respuesta = respuesta


def _liberar(db: Session, cotizacion_id: str, clave: str | None) -> None:
    """La acción falló: se borra la reserva para que el reintento vuelva a ejecutarla."""
    db.rollback()
    if not clave:
        return
    cotizacion = cotizaciones.cargar(db, cotizacion_id)
    db.execute(
        delete(SolicitudIdempotente).where(
            SolicitudIdempotente.cotizacion_id == cotizacion.id,
            SolicitudIdempotente.clave == clave,
            SolicitudIdempotente.respuesta.is_(None),
        )
    )
    db.commit()
