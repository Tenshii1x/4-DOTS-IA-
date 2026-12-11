"""Consumo de IA (CT-006): registro de cada llamada al proveedor y resumen de costos.

P1 lo llama directo en Python después de cada intento real al proveedor, también los
fallidos o reintentos que consumieron:

    from app.services.consumo_ia import registrar_consumo_ia

    registrar_consumo_ia(db, EventoConsumoIA(request_id=..., cotizacion_id=..., ...))
    db.commit()

Reglas:
- `request_id` único (P1 usa su `intento_id`): reenviar el mismo evento no lo duplica
  (devuelve el guardado); reenviarlo con otros datos, metadatos incluidos, da 409
  `consumo_duplicado`. En los metadatos cuenta también el tipo (`true` no es `1`).
- Empresa fija `demo`; otra empresa da 422.
- Dos costos, ambos con 8 decimales (se redondean antes de comparar un reintento):
  `costo_reportado_usd` (lo informa el proveedor) y `costo_estimado_usd` (lo calcula P1).
  El costo efectivo de una llamada es el reportado si existe y si no el estimado; el
  resumen suma ese costo y lo desglosa (reportado + estimado de las que no tienen
  reportado = costo_usd).
- Tokens o costo desconocidos quedan en null (no es lo mismo que 0) y el resumen avisa
  cuántos eventos no tienen ningún costo. Los simulados se reportan aparte, fuera del gasto.
- Una reserva sin resultado (`estado="resultado_desconocido"`, costos null) cuenta como
  llamada fallida y sin costo. Es la única que se puede completar después: el mismo
  `request_id` con un estado final la reemplaza una vez (reserva → resultado), siempre
  que conserve su identidad (cotización, empresa, grupo, simulado, proveedor y modelo;
  si no, 409). Cambian fecha, tokens, costos, estado y metadatos: el resultado trae sus
  metadatos completos, no se fusionan con los de la reserva. Después rige la
  idempotencia normal.
- `grupo_id` y `metadatos` son opcionales y no se validan contra otras tablas. Como un
  `grupo_id` solo es único dentro de su cotización, filtrar por grupo exige la cotización.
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
ESTADO_DESCONOCIDO = "resultado_desconocido"  # reserva de P1 sin resultado (aún)
# Lo que un resultado no puede cambiar de su reserva: moverlo es casi seguro un error de P1
# (gasto en otra cotización, o un mock que pasa a gasto real).
CAMPOS_IDENTIDAD = ("cotizacion_id", "empresa_id", "grupo_id", "simulado", "proveedor", "modelo")
DECIMALES_COSTO = Decimal("0.00000001")  # los costos de consumo_ia son NUMERIC(14,8)
CAMPOS_COSTO = ("costo_estimado_usd", "costo_reportado_usd")

# Costo efectivo de cada llamada: el que reporta el proveedor manda sobre el estimado.
COSTO_EFECTIVO = func.coalesce(ConsumoIA.costo_reportado_usd, ConsumoIA.costo_estimado_usd)
SIN_COSTO = COSTO_EFECTIVO.is_(None)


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
    if _mismo_evento(guardado, evento):
        return guardado
    if _es_reserva(guardado) and evento.estado != ESTADO_DESCONOCIDO and _misma_identidad(guardado, evento):
        # Reserva → resultado. Con FOR UPDATE: si dos resultados llegan a la vez, el
        # segundo ve la reserva ya completada y sigue la idempotencia normal.
        fila = db.scalar(
            select(ConsumoIA)
            .where(ConsumoIA.id == existente.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if _es_reserva(_a_evento(fila)):
            for campo, valor in evento.model_dump(exclude={"request_id", "cotizacion_id"}).items():
                setattr(fila, campo, valor)
            fila.cotizacion = cotizacion
            db.flush()
            return _a_evento(fila)
        guardado = _a_evento(fila)
        if _mismo_evento(guardado, evento):
            return guardado
    raise AppError(
        409,
        "consumo_duplicado",
        f"Ya hay un evento '{evento.request_id}' con otros datos",
        {"request_id": evento.request_id},
    )


def resumen_consumo(db: Session, cotizacion_id: str | None = None, limite: int = 50) -> ResumenConsumo:
    """Gasto real y simulado de la empresa, y el gasto real por cotización.

    Con `cotizacion_id`, todo se limita a esa cotización (404 si no existe).
    """
    filtro = [ConsumoIA.empresa_id == cotizaciones.EMPRESA_DEMO]
    if cotizacion_id is not None:
        filtro.append(ConsumoIA.cotizacion_id == cotizaciones.cargar(db, cotizacion_id).id)

    costo = _suma(COSTO_EFECTIVO)
    por_cotizacion = (
        select(
            Cotizacion.codigo,
            func.count(),
            _suma(ConsumoIA.imagenes),
            costo,
            func.count().filter(SIN_COSTO),
        )
        .join(ConsumoIA.cotizacion)
        .where(*filtro, ConsumoIA.simulado.is_(False))
        .group_by(Cotizacion.codigo)
        .order_by(costo.desc(), Cotizacion.codigo)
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
    db: Session,
    cotizacion_id: str | None = None,
    simulado: bool | None = None,
    limite: int = 100,
    grupo_id: str | None = None,
) -> list[EventoConsumoIA]:
    """Eventos más recientes primero, para el detalle del panel.

    `grupo_id` solo es único dentro de una cotización: filtrar por grupo exige `cotizacion_id` (422).
    """
    if grupo_id is not None and cotizacion_id is None:
        raise AppError(422, "filtro_invalido", "Para filtrar por grupo_id indica también cotizacion_id")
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
    if grupo_id is not None:
        consulta = consulta.where(ConsumoIA.grupo_id == grupo_id)
    return [_a_evento(fila) for fila in db.scalars(consulta)]


# --- Internos ---------------------------------------------------------------------


def _normalizar(evento: EventoConsumoIA) -> EventoConsumoIA:
    """Deja el evento como quedará guardado, para que un reintento idéntico coincida.

    - Fecha sin zona: se toma como UTC (el contrato pide UTC).
    - Costos: se redondean a los 8 decimales de la columna.
    """
    cambios = {}
    if evento.fecha.tzinfo is None:
        cambios["fecha"] = evento.fecha.replace(tzinfo=UTC)
    for campo in CAMPOS_COSTO:
        valor = getattr(evento, campo)
        if valor is not None:
            cambios[campo] = valor.quantize(DECIMALES_COSTO, ROUND_HALF_UP)
    return evento.model_copy(update=cambios) if cambios else evento


def _misma_identidad(reserva: EventoConsumoIA, resultado: EventoConsumoIA) -> bool:
    return all(getattr(reserva, campo) == getattr(resultado, campo) for campo in CAMPOS_IDENTIDAD)


def _es_reserva(evento: EventoConsumoIA) -> bool:
    return (
        evento.estado == ESTADO_DESCONOCIDO
        and evento.costo_estimado_usd is None
        and evento.costo_reportado_usd is None
    )


def _mismo_evento(guardado: EventoConsumoIA, evento: EventoConsumoIA) -> bool:
    """Igualdad del reintento. Pydantic compara los metadatos con ==, donde True == 1 == 1.0;
    por eso también se compara el tipo de cada valor (JSONB lo conserva: bool, entero,
    float, texto o null)."""
    return guardado == evento and _tipos(guardado.metadatos) == _tipos(evento.metadatos)


def _tipos(metadatos: dict | None) -> dict[str, type] | None:
    return None if metadatos is None else {clave: type(valor) for clave, valor in metadatos.items()}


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
        costo_reportado_usd=fila.costo_reportado_usd,
        version_tarifa=fila.version_tarifa,
        latencia_ms=fila.latencia_ms,
        estado=fila.estado,
        simulado=fila.simulado,
        fecha=fila.fecha,
        grupo_id=fila.grupo_id,
        metadatos=fila.metadatos,
    )


def _suma(expresion, donde=None):
    """SUM (con FILTER opcional) que da 0, y no NULL, si no hay filas o todas son NULL."""
    suma = func.sum(expresion)
    return func.coalesce(suma if donde is None else suma.filter(donde), 0)


def _agregados() -> Select:
    return select(
        func.count(),
        func.count().filter(ConsumoIA.estado != ESTADO_OK),
        _suma(ConsumoIA.imagenes),
        func.count(distinct(ConsumoIA.cotizacion_id)),
        _suma(ConsumoIA.tokens_entrada),
        _suma(ConsumoIA.tokens_salida),
        _suma(ConsumoIA.tokens_razonamiento),
        _suma(COSTO_EFECTIVO),
        _suma(ConsumoIA.costo_reportado_usd),
        # El estimado solo cuenta donde no hay reportado: reportado + estimado = efectivo.
        _suma(ConsumoIA.costo_estimado_usd, donde=ConsumoIA.costo_reportado_usd.is_(None)),
        func.count().filter(SIN_COSTO),
    )


def _totales(db: Session, consulta: Select) -> TotalesConsumo:
    (
        llamadas,
        fallidas,
        imagenes,
        cotizaciones_,
        entrada,
        salida,
        razonamiento,
        costo,
        reportado,
        estimado,
        sin_costo,
    ) = db.execute(consulta).one()
    return TotalesConsumo(
        llamadas=llamadas,
        llamadas_fallidas=fallidas,
        imagenes=imagenes,
        cotizaciones=cotizaciones_,
        tokens_entrada=entrada,
        tokens_salida=salida,
        tokens_razonamiento=razonamiento,
        costo_usd=Decimal(costo),
        costo_reportado_usd=Decimal(reportado),
        costo_estimado_usd=Decimal(estimado),
        llamadas_sin_costo=sin_costo,
        costo_completo=sin_costo == 0,
    )
