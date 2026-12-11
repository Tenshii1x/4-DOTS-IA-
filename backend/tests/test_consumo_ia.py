"""Registro del consumo de IA y resumen de costos para el panel (CT-006)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.config import Settings, get_settings
from app.errors import AppError
from app.main import app
from app.models import ConsumoIA
from app.schemas.contrato import EventoConsumoIA, SolicitudCotizacion, Traslado
from app.services import consumo_ia as servicio
from app.services import cotizaciones

AHORA = datetime(2026, 12, 10, 22, 0, tzinfo=UTC)


def _cotizacion(db) -> str:
    solicitud = SolicitudCotizacion(traslado=Traslado(origen="A", destino="B", distancia_km=10))
    return cotizaciones.crear_cotizacion(db, solicitud).cotizacion_id


def _evento(request_id: str, cotizacion_id: str | None = None, **cambios) -> EventoConsumoIA:
    datos = {
        "request_id": request_id,
        "cotizacion_id": cotizacion_id,
        "proveedor": "gemini",
        "modelo": "modelo-configurado",
        "tokens_entrada": 1500,
        "tokens_salida": 500,
        "tokens_razonamiento": None,
        "imagenes": 1,
        "costo_estimado_usd": Decimal("0.001125"),
        "version_tarifa": "ejemplo-v0.1",
        "latencia_ms": 2300,
        "estado": "ok",
        "simulado": False,
        "fecha": AHORA,
        **cambios,
    }
    return EventoConsumoIA(**datos)


def _filas(db, request_id: str) -> int:
    return db.scalar(select(func.count()).select_from(ConsumoIA).where(ConsumoIA.request_id == request_id))


def _codigo(error: pytest.ExceptionInfo[AppError]) -> tuple[int, str]:
    return error.value.status_code, error.value.codigo


# --- Registro -----------------------------------------------------------------------


def test_registrar_un_evento(db_session):
    cotizacion_id = _cotizacion(db_session)

    guardado = servicio.registrar_consumo_ia(db_session, _evento("req-001", cotizacion_id))

    assert guardado == _evento("req-001", cotizacion_id)
    assert _filas(db_session, "req-001") == 1


def test_reenviar_el_mismo_evento_no_lo_duplica(db_session):
    cotizacion_id = _cotizacion(db_session)
    servicio.registrar_consumo_ia(db_session, _evento("req-002", cotizacion_id))

    otra_vez = servicio.registrar_consumo_ia(db_session, _evento("req-002", cotizacion_id))

    assert otra_vez.request_id == "req-002"
    assert _filas(db_session, "req-002") == 1


def test_mismo_request_id_con_otros_datos_da_409(db_session):
    servicio.registrar_consumo_ia(db_session, _evento("req-003"))

    with pytest.raises(AppError) as error:
        servicio.registrar_consumo_ia(db_session, _evento("req-003", costo_estimado_usd=Decimal("0.5")))

    assert _codigo(error) == (409, "consumo_duplicado")


def test_solo_empresa_demo(db_session):
    with pytest.raises(AppError) as error:
        servicio.registrar_consumo_ia(db_session, _evento("req-004", empresa_id="otra"))

    assert _codigo(error) == (422, "empresa_invalida")
    assert _filas(db_session, "req-004") == 0


def test_cotizacion_inexistente_da_404(db_session):
    with pytest.raises(AppError) as error:
        servicio.registrar_consumo_ia(db_session, _evento("req-005", "COT-NOEXISTE"))

    assert _codigo(error) == (404, "cotizacion_no_encontrada")


def test_evento_sin_cotizacion(db_session):
    guardado = servicio.registrar_consumo_ia(db_session, _evento("req-006", None))

    assert guardado.cotizacion_id is None


def test_fecha_sin_zona_se_toma_como_utc(db_session):
    sin_zona = _evento("req-007", fecha=AHORA.replace(tzinfo=None))

    guardado = servicio.registrar_consumo_ia(db_session, sin_zona)
    otra_vez = servicio.registrar_consumo_ia(db_session, sin_zona)

    assert guardado.fecha == AHORA
    assert otra_vez == guardado


def test_desconocido_queda_null_y_no_cero(db_session):
    sin_datos = _evento("req-008", tokens_entrada=None, tokens_salida=None, costo_estimado_usd=None)

    guardado = servicio.registrar_consumo_ia(db_session, sin_datos)
    fila = db_session.scalar(select(ConsumoIA).where(ConsumoIA.request_id == "req-008"))

    assert guardado.costo_estimado_usd is None
    assert fila.costo_estimado_usd is None and fila.tokens_entrada is None


# --- Resumen ------------------------------------------------------------------------


def test_resumen_de_una_cotizacion(db_session):
    cotizacion_id = _cotizacion(db_session)
    for evento in (
        _evento("r-1", cotizacion_id),
        _evento("r-2", cotizacion_id, costo_estimado_usd=Decimal("0.002"), tokens_razonamiento=300),
        _evento("r-3", cotizacion_id, estado="error_proveedor", costo_estimado_usd=None, tokens_salida=None),
        _evento("r-4", cotizacion_id, simulado=True, costo_estimado_usd=Decimal("9.99"), imagenes=3),
    ):
        servicio.registrar_consumo_ia(db_session, evento)

    resumen = servicio.resumen_consumo(db_session, cotizacion_id)

    real = resumen.real
    assert real.llamadas == 3
    assert real.llamadas_fallidas == 1
    assert real.imagenes == 3
    assert real.cotizaciones == 1
    assert (real.tokens_entrada, real.tokens_salida, real.tokens_razonamiento) == (4500, 1000, 300)
    assert real.costo_usd == Decimal("0.003125")  # el mock no suma al gasto
    assert real.llamadas_sin_costo == 1
    assert real.costo_completo is False  # falta el costo de r-3
    assert resumen.simulado.llamadas == 1
    assert resumen.simulado.costo_usd == Decimal("9.99")
    assert [(c.cotizacion_id, c.llamadas, c.costo_usd) for c in resumen.por_cotizacion] == [
        (cotizacion_id, 3, Decimal("0.003125"))
    ]


def test_resumen_acumulado_ordena_por_costo(db_session):
    barata, cara = _cotizacion(db_session), _cotizacion(db_session)
    antes = servicio.resumen_consumo(db_session).real

    servicio.registrar_consumo_ia(db_session, _evento("a-1", barata, costo_estimado_usd=Decimal("0.001")))
    servicio.registrar_consumo_ia(db_session, _evento("a-2", cara, costo_estimado_usd=Decimal("0.010")))
    servicio.registrar_consumo_ia(db_session, _evento("a-3", None, costo_estimado_usd=Decimal("0.100")))

    despues = servicio.resumen_consumo(db_session)
    orden = [c.cotizacion_id for c in despues.por_cotizacion if c.cotizacion_id in (barata, cara)]

    assert despues.real.llamadas - antes.llamadas == 3
    assert despues.real.costo_usd - antes.costo_usd == Decimal("0.111")  # incluye la llamada sin cotización
    assert despues.real.cotizaciones - antes.cotizaciones == 2
    assert orden == [cara, barata]


def test_resumen_sin_consumo(db_session):
    resumen = servicio.resumen_consumo(db_session, _cotizacion(db_session))

    assert resumen.real.llamadas == 0
    assert resumen.real.costo_usd == 0
    assert resumen.real.costo_completo is True
    assert resumen.por_cotizacion == []


def test_listar_eventos_filtra_y_ordena(db_session):
    cotizacion_id = _cotizacion(db_session)
    servicio.registrar_consumo_ia(db_session, _evento("l-1", cotizacion_id))
    servicio.registrar_consumo_ia(db_session, _evento("l-2", cotizacion_id, fecha=AHORA + timedelta(minutes=1)))
    servicio.registrar_consumo_ia(db_session, _evento("l-3", cotizacion_id, simulado=True))

    todos = servicio.listar_eventos(db_session, cotizacion_id)
    reales = servicio.listar_eventos(db_session, cotizacion_id, simulado=False)

    assert [e.request_id for e in todos] == ["l-2", "l-3", "l-1"]
    assert [e.request_id for e in reales] == ["l-2", "l-1"]


# --- HTTP ---------------------------------------------------------------------------


@pytest.fixture
def panel_token(client) -> str:
    token = "token-de-prueba"
    app.dependency_overrides[get_settings] = lambda: Settings(panel_token=token)
    return token


def test_resumen_por_http(client, db_session, panel_token):
    cotizacion_id = _cotizacion(db_session)
    servicio.registrar_consumo_ia(db_session, _evento("h-1", cotizacion_id))
    cabecera = {"X-Panel-Token": panel_token}

    resumen = client.get("/api/consumo-ia", params={"cotizacion_id": cotizacion_id}, headers=cabecera)
    eventos = client.get("/api/consumo-ia/eventos", params={"cotizacion_id": cotizacion_id}, headers=cabecera)

    assert resumen.status_code == 200
    assert resumen.json()["real"]["costo_usd"] == 0.001125
    assert resumen.json()["por_cotizacion"][0]["cotizacion_id"] == cotizacion_id
    assert [e["request_id"] for e in eventos.json()] == ["h-1"]


def test_consumo_por_http_pide_token(client, panel_token):
    assert client.get("/api/consumo-ia").status_code == 401
    assert client.get("/api/consumo-ia/eventos", headers={"X-Panel-Token": "otro"}).status_code == 401


def test_consumo_por_http_cotizacion_inexistente(client, panel_token):
    cabecera = {"X-Panel-Token": panel_token}

    respuesta = client.get("/api/consumo-ia", params={"cotizacion_id": "COT-NOEXISTE"}, headers=cabecera)

    assert respuesta.status_code == 404


def test_costo_con_mas_de_8_decimales_se_redondea_y_el_reintento_no_choca(db_session):
    costo = Decimal("0.075") / 1_000_000 * 1537  # 0.000115275: 9 decimales
    evento = _evento("dec-1", costo_estimado_usd=costo)

    guardado = servicio.registrar_consumo_ia(db_session, evento)
    db_session.expire_all()  # el reintento llega en otra petición: lee de la BD
    otra_vez = servicio.registrar_consumo_ia(db_session, evento)

    assert guardado.costo_estimado_usd == Decimal("0.00011528")
    assert otra_vez == guardado
    assert _filas(db_session, "dec-1") == 1
