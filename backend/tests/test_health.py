def test_health_responde_ok_con_base_de_datos(client):
    respuesta = client.get("/health")

    assert respuesta.status_code == 200
    assert respuesta.json() == {"status": "ok", "db": "ok"}


def test_ruta_inexistente_usa_formato_de_error(client):
    respuesta = client.get("/api/v1/no-existe")

    assert respuesta.status_code == 404
    assert respuesta.json()["error"]["codigo"] == "no_encontrado"


def test_cors_permite_el_frontend(client):
    respuesta = client.options(
        "/health",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"},
    )

    assert respuesta.headers.get("access-control-allow-origin") == "http://localhost:5173"
