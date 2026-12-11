"""PDF y caso de una cotización completada (CT-005) y su seguimiento.

    from app.services import casos

    casos.registrar_caso(db, "COT-…")     # idempotente: reintentar no duplica el caso
    casos.generar_pdf(db, "COT-…")        # vuelve a generar el PDF (p. ej. si falló)
    db.commit()

confirmar_inventario ya registra el caso solo cuando la cotización queda completed, así
que P1 normalmente no necesita llamar a nada de aquí.

Reglas:
- Un caso por cotización (UNIQUE en la BD); la cotización se bloquea con FOR UPDATE.
- El PDF se guarda en el caso. Si generarlo falla, el caso queda registrado con
  pdf_url null y se puede reintentar: nunca se anuncia un PDF que no existe.
- El enlace de seguimiento usa un token aleatorio (256 bits), no el código del caso.
"""

import logging
import secrets
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.errors import AppError
from app.models import Caso, CasoEvento, Cotizacion
from app.models.caso import ESTADOS_CASO_FINALES
from app.schemas.caso import (
    CambioEstadoCaso,
    CasoPanel,
    CasoRegistrado,
    EstadoCaso,
    EventoCaso,
    EventoCasoPanel,
    Seguimiento,
)
from app.schemas.contrato import Estado, PrecioRango, Traslado
from app.services import cotizaciones
from app.services import pdf as documento

log = logging.getLogger(__name__)

ESTADO_INICIAL = "registrado"


# --- Cotización → caso y PDF --------------------------------------------------------


def registrar_caso(db: Session, cotizacion_id: str) -> CasoRegistrado:
    """Registra el caso de una cotización completada, o devuelve el que ya existe."""
    cotizacion = cotizaciones.cargar(db, cotizacion_id, bloquear=True)
    if cotizacion.estado != Estado.COMPLETED.value:
        raise AppError(
            409,
            "estado_incompatible",
            "El caso se registra cuando la cotización está completada",
            {"estado": cotizacion.estado},
        )
    return _caso_registrado(registrar_para(db, cotizacion))


def registrar_para(db: Session, cotizacion: Cotizacion) -> Caso:
    """Para quien ya tiene la cotización cargada y bloqueada (confirmar_inventario)."""
    caso = cotizacion.caso
    if caso is None:
        caso = Caso(
            cotizacion=cotizacion,
            token_seguimiento=secrets.token_urlsafe(32),
            estado=ESTADO_INICIAL,
            eventos=[CasoEvento(estado=ESTADO_INICIAL)],
        )
        db.add(caso)
        db.flush()
        db.refresh(caso)  # trae el código CASO-… que calcula la BD
    if caso.pdf_generado_en is None:
        _guardar_pdf(db, caso)
    return caso


def generar_pdf(db: Session, cotizacion_id: str) -> bytes:
    """Vuelve a generar el PDF del caso y lo guarda."""
    caso = _caso_de(cotizaciones.cargar(db, cotizacion_id, bloquear=True))
    if not _guardar_pdf(db, caso):
        raise AppError(500, "pdf_no_generado", "No se pudo generar el PDF; intenta de nuevo")
    return caso.pdf


def obtener_pdf(db: Session, cotizacion_id: str) -> tuple[bytes, str]:
    """(contenido, nombre de archivo) del PDF ya generado."""
    cotizacion = cotizaciones.cargar(db, cotizacion_id)
    caso = cotizacion.caso
    if caso is None or caso.pdf_generado_en is None:
        raise AppError(
            404, "pdf_no_disponible", "El PDF se genera cuando la cotización queda completada"
        )
    return caso.pdf, f"cotizacion-{cotizacion.folio}.pdf"


# --- Seguimiento público ------------------------------------------------------------


def consultar_seguimiento(db: Session, token: str) -> Seguimiento:
    caso = db.scalar(
        select(Caso)
        .join(Caso.cotizacion)
        .where(Caso.token_seguimiento == token, Cotizacion.empresa_id == cotizaciones.EMPRESA_DEMO)
    )
    if caso is None:
        raise AppError(404, "seguimiento_no_encontrado", "El enlace de seguimiento no es válido")
    resultado = caso.cotizacion.resultado or {}
    vehiculo = resultado.get("vehiculo") or {}
    precio = resultado.get("precio")
    return Seguimiento(
        caso_id=caso.codigo,
        estado=caso.estado,
        vehiculo=vehiculo.get("nombre"),
        ayudantes=resultado.get("ayudantes"),
        precio=PrecioRango.model_validate(precio) if precio else None,
        historial=[EventoCaso(estado=e.estado, fecha=e.creado_en) for e in caso.eventos],
        creado_en=caso.creado_en,
        actualizado_en=caso.actualizado_en,
    )


# --- Panel del negocio --------------------------------------------------------------


def listar_casos(db: Session, estado: EstadoCaso | None = None, limite: int = 50) -> list[CasoPanel]:
    consulta = (
        select(Caso)
        .join(Caso.cotizacion)
        .where(Cotizacion.empresa_id == cotizaciones.EMPRESA_DEMO)
        .order_by(Caso.id.desc())
        .limit(limite)
    )
    if estado is not None:
        consulta = consulta.where(Caso.estado == estado)
    return [_caso_panel(caso) for caso in db.scalars(consulta)]


def detalle_caso(db: Session, caso_id: str) -> CasoPanel:
    return _caso_panel(_buscar_caso(db, caso_id))


def cambiar_estado(db: Session, caso_id: str, cambio: CambioEstadoCaso) -> CasoPanel:
    """El negocio avanza el caso (contactado, programado…). Completado y cancelado son finales."""
    caso = _buscar_caso(db, caso_id, bloquear=True)
    if caso.estado in ESTADOS_CASO_FINALES and cambio.estado != caso.estado:
        raise AppError(
            409,
            "caso_cerrado",
            f"El caso está '{caso.estado}' y ya no cambia de estado",
            {"estado": caso.estado},
        )
    if cambio.estado != caso.estado or cambio.nota:
        caso.estado = cambio.estado
        caso.eventos.append(CasoEvento(estado=cambio.estado, nota=cambio.nota))
        caso.actualizado_en = _ahora()
        db.flush()
        db.refresh(caso)
    return _caso_panel(caso)


# --- Internos ---------------------------------------------------------------------


def _ahora() -> datetime:
    return datetime.now(UTC)


def _caso_de(cotizacion: Cotizacion) -> Caso:
    if cotizacion.caso is None:
        raise AppError(
            409,
            "caso_no_registrado",
            "La cotización aún no tiene caso: se registra al quedar completada",
            {"estado": cotizacion.estado},
        )
    return cotizacion.caso


def _buscar_caso(db: Session, caso_id: str, bloquear: bool = False) -> Caso:
    consulta = (
        select(Caso)
        .join(Caso.cotizacion)
        .where(Caso.codigo == caso_id, Cotizacion.empresa_id == cotizaciones.EMPRESA_DEMO)
    )
    if bloquear:
        consulta = consulta.with_for_update(of=Caso).execution_options(populate_existing=True)
    caso = db.scalar(consulta)
    if caso is None:
        raise AppError(404, "caso_no_encontrado", f"No existe el caso '{caso_id}'")
    return caso


def _guardar_pdf(db: Session, caso: Caso) -> bool:
    datos = _datos_pdf(caso)  # un error de BD aquí sí debe propagarse
    try:
        contenido = documento.generar(datos)
    except Exception:
        # Solo falla el render (WeasyPrint). Sin datos del cliente en el log: solo el caso.
        log.exception("No se pudo generar el PDF del caso %s", caso.codigo)
        return False
    caso.pdf = contenido
    caso.pdf_generado_en = _ahora()
    db.flush()
    return True


def _datos_pdf(caso: Caso) -> documento.DatosPDF:
    cotizacion = caso.cotizacion
    return documento.DatosPDF(
        folio=cotizacion.folio,
        caso_id=caso.codigo,
        emitido_en=_ahora(),
        seguimiento_url=_url_absoluta(_seguimiento_url(caso)),
        tipo_servicio=cotizacion.tipo_servicio.nombre,
        traslado=Traslado.model_validate(cotizacion.traslado),
        resultado=cotizaciones.armar_resultado(cotizacion),
        precio_manual=((cotizacion.resultado or {}).get("revision") or {}).get("decision") == "precio_manual",
    )


def _seguimiento_url(caso: Caso) -> str:
    return f"/api/seguimiento/{caso.token_seguimiento}"


def _pdf_url(caso: Caso) -> str | None:
    return f"/api/cotizaciones/{caso.cotizacion.codigo}/pdf" if caso.pdf_generado_en else None


def _url_absoluta(ruta: str) -> str:
    return get_settings().public_base_url.rstrip("/") + ruta


def _caso_registrado(caso: Caso) -> CasoRegistrado:
    return CasoRegistrado(
        caso_id=caso.codigo,
        cotizacion_id=caso.cotizacion.codigo,
        estado=caso.estado,
        pdf_url=_pdf_url(caso),
        seguimiento_url=_seguimiento_url(caso),
        creado_en=caso.creado_en,
    )


def _caso_panel(caso: Caso) -> CasoPanel:
    return CasoPanel(
        caso_id=caso.codigo,
        cotizacion_id=caso.cotizacion.codigo,
        folio=caso.cotizacion.folio,
        estado=caso.estado,
        pdf_url=_pdf_url(caso),
        seguimiento_url=_seguimiento_url(caso),
        historial=[
            EventoCasoPanel(estado=e.estado, fecha=e.creado_en, nota=e.nota) for e in caso.eventos
        ],
        creado_en=caso.creado_en,
        actualizado_en=caso.actualizado_en,
    )
