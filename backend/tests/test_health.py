import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy.exc import DataError

from app.errors import register_error_handlers


def test_health_responde_ok_con_base_de_datos(client):
    respuesta = client.get("/health")

    assert respuesta.status_code == 200
    assert respuesta.json() == {"status": "ok", "db": "ok"}


def test_ruta_inexistente_usa_formato_de_error(client):
    respuesta = client.get("/api/no-existe")

    assert respuesta.status_code == 404
    assert respuesta.json()["error"]["codigo"] == "no_encontrado"


def test_cors_permite_el_frontend(client):
    respuesta = client.options(
        "/health",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"},
    )

    assert respuesta.headers.get("access-control-allow-origin") == "http://localhost:5173"


@pytest.mark.parametrize(
    ("status", "codigo"),
    [
        (413, "archivo_demasiado_grande"),  # imagen demasiado grande (ruta de P1)
        (429, "limite_alcanzado"),
        (503, "servicio_no_disponible"),  # proveedor de IA caído
    ],
)
def test_codigos_http_del_contrato_usan_el_formato_de_error(status, codigo):
    app = FastAPI()
    register_error_handlers(app)

    @app.get("/falla")
    def falla():
        raise HTTPException(status_code=status)

    respuesta = TestClient(app).get("/falla")

    assert respuesta.status_code == status
    assert respuesta.json()["error"]["codigo"] == codigo


def test_dato_rechazado_por_la_bd_da_422_sin_detalles_internos():
    app = FastAPI()
    register_error_handlers(app)

    @app.get("/falla")
    def falla():
        raise DataError("INSERT INTO secreta ...", {}, Exception("value too long for type character varying(60)"))

    respuesta = TestClient(app).get("/falla")

    assert respuesta.status_code == 422
    assert respuesta.json()["error"]["codigo"] == "dato_fuera_de_rango"
    assert "secreta" not in respuesta.text and "varying" not in respuesta.text
