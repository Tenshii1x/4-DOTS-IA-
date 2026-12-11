import pytest
from fastapi.testclient import TestClient

from server import app

client = TestClient(app)
BODY = {"cotizacion_id": "COT-001", "grupo_id": "sala-01"}


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    j = r.json()
    assert j["estado"] == "ok" and j["simulado"] is True and j["proveedor"] == "mock"
    assert "sala_cajas" in j["escenarios"]


def test_swagger_accesible():
    assert client.get("/docs").status_code == 200
    assert "/analizar-simulado" in client.get("/openapi.json").json()["paths"]


def test_analizar_simulado_ok():
    r = client.post("/analizar-simulado", json=BODY)
    assert r.status_code == 200
    assert r.headers["X-Simulado"] == "true"
    j = r.json()
    assert j["meta"]["simulado"] is True
    assert j["consumo"]["tokens_entrada"] == 0 and j["consumo"]["costo_estimado_usd"] == 0
    assert j["resultado"]["estado"] == "awaiting_information"
    assert [o["cantidad"] for o in j["resultado"]["objetos"]] == [1, 1, 1, 5]
    assert j["resultado"]["objetos"][-1]["peso_unitario_kg"] is None


def test_analizar_simulado_es_determinista():
    assert client.post("/analizar-simulado", json=BODY).json() == client.post("/analizar-simulado", json=BODY).json()


@pytest.mark.parametrize(
    "escenario,status,codigo",
    [
        ("error_conexion", 503, "proveedor_conexion"),
        ("error_autenticacion", 503, "proveedor_autenticacion"),
        ("error_cuota", 429, "proveedor_cuota"),
        ("respuesta_invalida", 503, "proveedor_respuesta_invalida"),
        ("no_existe", 422, "proveedor_escenario_desconocido"),
    ],
)
def test_errores_controlados(escenario, status, codigo):
    r = client.post("/analizar-simulado", json={**BODY, "escenario": escenario})
    assert r.status_code == status
    assert r.headers["X-Simulado"] == "true"
    assert r.json()["error"]["codigo"] == codigo


def test_entrada_invalida_422():
    assert client.post("/analizar-simulado", json={**BODY, "intento": 3}).status_code == 422
    assert client.post("/analizar-simulado", json={"grupo_id": "x"}).status_code == 422
