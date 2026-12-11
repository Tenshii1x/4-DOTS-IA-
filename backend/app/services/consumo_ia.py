"""Consumo de IA (CT-006): registro de cada llamada al proveedor y resumen de costos.

P1 lo llama directo en Python después de cada intento real al proveedor, también los
fallidos o reintentos que consumieron:

    from app.services.consumo_ia import registrar_consumo_ia

    registrar_consumo_ia(db, EventoConsumoIA(request_id=..., cotizacion_id=..., ...))
    db.commit()

Reglas:
- `request_id` único: reenviar el mismo evento no lo duplica (devuelve el guardado);
  reenviarlo con otros datos da 409 `consumo_duplicado`.
- Empresa fija `demo`; otra empresa da 422.
- El costo se guarda con 8 decimales (se redondea antes de comparar un reintento).
- Tokens o costo desconocidos quedan en null (no es lo mismo que 0) y el resumen avisa
  cuántos eventos no tienen costo. Los simulados se reportan aparte, fuera del gasto.
"""

from datetime import UTC
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import Select, distinct, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.errors import AppError
from app.models import ConsumoIA, Cotizacion
from app.schemas.consumo import ConsumoCotizacion, ResumenConsumo, TotalesConsumo
from app.schemas.contrato import EventoConsumoIA
from app.services import cotizaciones

ESTADO_OK = "ok"
DECIMALES_COSTO = Decimal("0.00000001")  # consumo_ia.costo_estimado_usd es NUMERIC(14,8)


def registrar_consumo_ia(db: Session, evento: EventoConsumoIA) -> EventoConsumoIA:
    if evento.empresa_id != cotizaciones.EMPRESA_DEMO:
        raise AppError(
            422, "empresa_invalida", f"El MVP solo registra consumo de la empresa '{cotizaciones.EMPRESA_DEMO}'"
        )
    evento = _normalizar(evento)
    cotizacion = cotizaciones.cargar(db, evento.cotizacion_id) if evento.cotizacion_id else None

    existente = _por_request_id(db, evento.request_id)
    if existente is None:
        fila = ConsumoIA(**evento.model_dump(exclude={"cotizacion_id"}), cotizacion=cotizacion)
        try:
            with db.begin_nested():  # si otra petición lo insertó a la vez, gana la primera
                db.add(fila)
                db.flush()
            return _a_evento(fila)
        except IntegrityError:
            existente = _por_request_id(db, evento.request_id)

    guardado = _a_evento(existente)
    if guardado != evento:
        raise AppError(
            409,
            "consumo_duplicado",
            f"Ya hay un evento '{evento.request_id}' con otros datos",
            {"request_id": evento.request_id},
        )
    return guardado


def resumen_consumo(db: Session, cotizacion_id: str | None = None, limite: int = 50) -> ResumenConsumo:
    """Gasto real y simulado de la empresa, y el gasto real por cotización.

    Con `cotizacion_id`, todo se limita a esa cotización (404 si no existe).
    """
    filtro = [ConsumoIA.empresa_id == cotizaciones.EMPRESA_DEMO]
    if cotizacion_id is not None:
        filtro.append(ConsumoIA.cotizacion_id == cotizaciones.cargar(db, cotizacion_id).id)

    por_cotizacion = (
        select(
            Cotizacion.codigo,
            func.count(),
            func.coalesce(func.sum(ConsumoIA.imagenes), 0),
            func.coalesce(func.sum(ConsumoIA.costo_estimado_usd), 0),
            func.count().filter(ConsumoIA.costo_estimado_usd.is_(None)),
        )
        .join(ConsumoIA.cotizacion)
        .where(*filtro, ConsumoIA.simulado.is_(False))
        .group_by(Cotizacion.codigo)
        .order_by(func.coalesce(func.sum(ConsumoIA.costo_estimado_usd), 0).desc(), Cotizacion.codigo)
        .limit(limite)
    )
    return ResumenConsumo(
        real=_totales(db, _agregados().where(*filtro, ConsumoIA.simulado.is_(False))),
        simulado=_totales(db, _agregados().where(*filtro, ConsumoIA.simulado.is_(True))),
        por_cotizacion=[
            ConsumoCotizacion(
                cotizacion_id=codigo,
                llamadas=llamadas,
                imagenes=imagenes,
                costo_usd=Decimal(costo),
                llamadas_sin_costo=sin_costo,
            )
            for codigo, llamadas, imagenes, costo, sin_costo in db.execute(por_cotizacion)
        ],
    )


def listar_eventos(
    db: Session, cotizacion_id: str | None = None, simulado: bool | None = None, limite: int = 100
) -> list[EventoConsumoIA]:
    """Eventos más recientes primero, para el detalle del panel."""
    consulta = (
        select(ConsumoIA)
        .where(ConsumoIA.empresa_id == cotizaciones.EMPRESA_DEMO)
        .order_by(ConsumoIA.fecha.desc(), ConsumoIA.id.desc())
        .limit(limite)
    )
    if cotizacion_id is not None:
        consulta = consulta.where(ConsumoIA.cotizacion_id == cotizaciones.cargar(db, cotizacion_id).id)
    if simulado is not None:
        consulta = consulta.where(ConsumoIA.simulado.is_(simulado))
    return [_a_evento(fila) for fila in db.scalars(consulta)]


# --- Internos ---------------------------------------------------------------------


def _normalizar(evento: EventoConsumoIA) -> EventoConsumoIA:
    """Deja el evento como quedará guardado, para que un reintento idéntico coincida.

    - Fecha sin zona: se toma como UTC (el contrato pide UTC).
    - Costo: se redondea a los 8 decimales de la columna.
    """
    cambios = {}
    if evento.fecha.tzinfo is None:
        cambios["fecha"] = evento.fecha.replace(tzinfo=UTC)
    if evento.costo_estimado_usd is not None:
        cambios["costo_estimado_usd"] = evento.costo_estimado_usd.quantize(DECIMALES_COSTO, ROUND_HALF_UP)
    return evento.model_copy(update=cambios) if cambios else evento


def _por_request_id(db: Session, request_id: str) -> ConsumoIA | None:
    return db.scalar(select(ConsumoIA).where(ConsumoIA.request_id == request_id))


def _a_evento(fila: ConsumoIA) -> EventoConsumoIA:
    return EventoConsumoIA(
        request_id=fila.request_id,
        cotizacion_id=fila.cotizacion.codigo if fila.cotizacion else None,
        empresa_id=fila.empresa_id,
        proveedor=fila.proveedor,
        modelo=fila.modelo,
        tokens_entrada=fila.tokens_entrada,
        tokens_salida=fila.tokens_salida,
        tokens_razonamiento=fila.tokens_razonamiento,
        imagenes=fila.imagenes,
        costo_estimado_usd=fila.costo_estimado_usd,
        version_tarifa=fila.version_tarifa,
        latencia_ms=fila.latencia_ms,
        estado=fila.estado,
        simulado=fila.simulado,
        fecha=fila.fecha,
    )


def _agregados() -> Select:
    def suma(columna):
        return func.coalesce(func.sum(columna), 0)

    return select(
        func.count(),
        func.count().filter(ConsumoIA.estado != ESTADO_OK),
        suma(ConsumoIA.imagenes),
        func.count(distinct(ConsumoIA.cotizacion_id)),
        suma(ConsumoIA.tokens_entrada),
        suma(ConsumoIA.tokens_salida),
        suma(ConsumoIA.tokens_razonamiento),
        suma(ConsumoIA.costo_estimado_usd),
        func.count().filter(ConsumoIA.costo_estimado_usd.is_(None)),
    )


def _totales(db: Session, consulta: Select) -> TotalesConsumo:
    llamadas, fallidas, imagenes, cotizaciones_, entrada, salida, razonamiento, costo, sin_costo = (
        db.execute(consulta).one()
    )
    return TotalesConsumo(
        llamadas=llamadas,
        llamadas_fallidas=fallidas,
        imagenes=imagenes,
        cotizaciones=cotizaciones_,
        tokens_entrada=entrada,
        tokens_salida=salida,
        tokens_razonamiento=razonamiento,
        costo_usd=Decimal(costo),
        llamadas_sin_costo=sin_costo,
        costo_completo=sin_costo == 0,
    )
