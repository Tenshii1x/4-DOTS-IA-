"""Une las respuestas del usuario (P2) con el inventario que armó el agente de IA (P1).

Lo usan /api/ai/cotizaciones/{id}/responder y /confirmar. El análisis de fotos
(/analizar) es de P1 (app.ai_agents.router): guarda el inventario con los servicios
de P2 (registrar_intento, guardar_analisis), así que aquí se responde y confirma
sobre ese mismo inventario.

Idempotency-Key: la llave se reserva (commit) antes de actuar. Un reintento de una acción que
ya terminó recibe la misma respuesta; uno que llega mientras la primera sigue en curso recibe
409 solicitud_en_curso. Si la acción falla, la llave se libera y el reintento vuelve a ejecutarla.
"""

import hashlib
from datetime import timedelta

from sqlalchemy import delete, func, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.errors import AppError
from app.models import SolicitudIdempotente
from app.schemas.catalogo import ItemCatalogo
from app.schemas.contrato import (
    AccionRequerida,
    ConfirmacionInventario,
    MetodoRespuesta,
    ObjetoInventario,
    OrigenDato,
    RespuestaAccion,
    TipoAccion,
)
from app.services import catalogo, cotizaciones

# Una llave reservada por una petición que murió (reinicio del proceso) se puede volver a tomar.
RESERVA_VENCIDA = timedelta(minutes=10)


def _liberar_vencidos(db: Session, cotizacion_id: str) -> None:
    """Se guarda de inmediato: un error después (409, 422) no debe devolver el grupo a analyzing."""
    if cotizaciones.liberar_analisis_vencidos(db, cotizacion_id):
        db.commit()


def responder(db: Session, cotizacion_id: str, respuesta: RespuestaAccion, clave: str | None) -> tuple[dict, bool]:
    """Guarda la respuesta a una pregunta y devuelve el estado (inventario y preguntas pendientes).

    Si la pregunta era qué contiene una caja y la descripción dice un contenido conocido
    ("libros", "trastes"), la caja toma las medidas y el peso de esa caja del catálogo.
    Si no se reconoce, el peso no se inventa: la caja queda para revisión.
    """
    firma = _huella("responder", respuesta.model_dump_json())
    previa = _reservar(db, cotizacion_id, clave, "responder", firma)
    if previa is not None:
        return previa, True
    try:
        accion = cotizaciones.registrar_respuesta(db, cotizacion_id, respuesta)
        if (
            accion.tipo is TipoAccion.CONFIRMAR_CONTENIDO
            and respuesta.metodo is MetodoRespuesta.DESCRIPCION
            and respuesta.descripcion
        ):
            _aplicar_contenido(db, cotizacion_id, accion, respuesta.descripcion)
        cuerpo = cotizaciones.recuperar_estado(db, cotizacion_id).model_dump(mode="json")
        _completar(db, cotizacion_id, clave, cuerpo)
        db.commit()
    except Exception:
        _liberar(db, cotizacion_id, clave)
        raise
    return cuerpo, False


def confirmar(
    db: Session, cotizacion_id: str, confirmacion: ConfirmacionInventario, clave: str | None
) -> tuple[dict, bool]:
    """Confirma el inventario editado y calcula la cotización (o la deja en revisión manual)."""
    firma = _huella("confirmar", confirmacion.model_dump_json())
    previa = _reservar(db, cotizacion_id, clave, "confirmar", firma)
    if previa is not None:
        return previa, True
    try:
        _liberar_vencidos(db, cotizacion_id)
        estado = cotizaciones.confirmar_inventario(db, cotizacion_id, confirmacion.inventario)
        cuerpo = estado.model_dump(mode="json")
        _completar(db, cotizacion_id, clave, cuerpo)
        db.commit()
    except Exception:
        _liberar(db, cotizacion_id, clave)
        raise
    return cuerpo, False


def _aplicar_contenido(db: Session, cotizacion_id: str, accion: AccionRequerida, descripcion: str) -> None:
    estado = cotizaciones.recuperar_estado(db, cotizacion_id)
    grupo = next((g for g in estado.grupos if g.grupo_id == accion.grupo_id), None)
    objetos = [o for o in estado.inventario if o.grupo_id == accion.grupo_id]
    objeto = next((o for o in objetos if o.id == accion.objeto_id), None)
    if grupo is None or grupo.estado is None or objeto is None:
        return

    contenido = catalogo.contenido_de_caja(db, descripcion, estado.tipo_servicio)
    caja = catalogo.caja_con_contenido(db, contenido, _volumen(objeto), estado.tipo_servicio) if contenido else None
    if caja is None:
        nuevo = objeto.model_copy(update={"contenido": descripcion[:200], "requiere_revision": True})
    else:
        cambios: dict = {"catalogo_id": caja.id, "nombre": caja.nombre, "categoria": caja.categoria, "contenido": contenido}
        if objeto.origen_medidas is not OrigenDato.USUARIO:
            cambios |= {"medidas_cm": caja.medidas_cm, "origen_medidas": OrigenDato.CATALOGO}
        if objeto.origen_peso is not OrigenDato.USUARIO:
            cambios |= {"peso_unitario_kg": caja.peso_unitario_kg, "origen_peso": OrigenDato.CATALOGO}
        nuevo = objeto.model_copy(update=cambios)
        nuevo = nuevo.model_copy(
            update={"requiere_revision": nuevo.medidas_cm is None or nuevo.peso_unitario_kg is None}
        )
    cotizaciones.guardar_estado(
        db,
        cotizacion_id,
        grupo.estado,
        [nuevo if o.id == objeto.id else o for o in objetos],
        None,
        grupo_id=accion.grupo_id,
        motivo=grupo.motivo,
    )


def _volumen(objeto: ObjetoInventario) -> float | None:
    if objeto.medidas_cm is None:
        return None
    largo, ancho, alto = objeto.medidas_cm
    return largo * ancho * alto / 1_000_000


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
