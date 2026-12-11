import pytest

from app.ai_agents.providers import ErrorProveedor, MockProvider
from app.ai_agents.providers.base import validar_respuesta
from app.ai_agents.schemas.analisis import SolicitudAnalisis


def solicitud(**kw):
    return SolicitudAnalisis(cotizacion_id="COT-001", grupo_id="sala-01", **kw)


def test_mock_es_determinista():
    a = MockProvider().analizar(solicitud())
    b = MockProvider().analizar(solicitud())
    assert a == b
    assert a.meta.request_id == b.meta.request_id
    assert MockProvider().analizar(solicitud(intento=2)).meta.request_id != a.meta.request_id


def test_mock_identifica_resultado_simulado():
    r = MockProvider().analizar(solicitud())
    assert r.meta.simulado is True and r.consumo.simulado is True
    assert r.meta.proveedor == "mock" and r.meta.escenario == "sala_cajas"


def test_mock_consumo_real_es_cero():
    c = MockProvider().analizar(solicitud()).consumo
    assert (c.tokens_entrada, c.tokens_salida, c.tokens_razonamiento, c.imagenes) == (0, 0, 0, 0)
    assert c.costo_estimado_usd == 0 and c.latencia_ms == 0


def test_mock_sala_cajas_detecciones():
    d = {x.nombre: x for x in MockProvider().analizar(solicitud()).detecciones}
    assert [x.cantidad for x in d.values()] == [1, 1, 1, 5]
    assert d["Caja cerrada"].cerrada and d["Caja cerrada"].contenido is None


@pytest.mark.parametrize(
    "escenario,tipo",
    [
        ("error_conexion", "conexion"),
        ("error_autenticacion", "autenticacion"),
        ("error_cuota", "cuota"),
        ("respuesta_invalida", "respuesta_invalida"),
        ("no_existe", "escenario_desconocido"),
    ],
)
def test_mock_errores_controlados(escenario, tipo):
    with pytest.raises(ErrorProveedor) as exc:
        MockProvider().analizar(solicitud(escenario=escenario))
    assert exc.value.tipo == tipo
    if tipo != "escenario_desconocido":
        assert exc.value.consumo.simulado and exc.value.consumo.tokens_entrada == 0
        assert exc.value.consumo.estado.startswith("error_")


def test_mensajes_de_error_no_contienen_credenciales():
    for escenario in ("error_autenticacion", "error_cuota", "error_conexion"):
        with pytest.raises(ErrorProveedor) as exc:
            MockProvider().analizar(solicitud(escenario=escenario))
        texto = exc.value.mensaje.lower()
        assert "key" not in texto and "token" not in texto and "bearer" not in texto


def test_validar_respuesta_rechaza_salida_fuera_de_esquema():
    with pytest.raises(ErrorProveedor) as exc:
        validar_respuesta({"detecciones": [{"nombre": "x", "cantidad": 0}]})
    assert exc.value.tipo == "respuesta_invalida"
