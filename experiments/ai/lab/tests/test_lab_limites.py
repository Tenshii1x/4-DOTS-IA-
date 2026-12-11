"""COR-001 (límite del cuerpo HTTP) y COR-002 (autenticación previa al multipart).

Cada prueba demuestra el RECHAZO TEMPRANO con la traza del cliente ASGI (cuántas veces y cuántos bytes leyó la
aplicación), no solo el código HTTP final.
"""

import os
import socket
import tempfile

import pytest
import starlette.formparsers
import starlette.requests
import imagenes_prueba
from asgi_client import ClienteASGI

import server
from server import app

TOKEN = "token-de-prueba-0123456789"
H = {"X-Lab-Token": TOKEN}
FORM = {"cotizacion_id": "COT-001", "grupo_id": "sala-01"}
KB = 1024
MB = 1024 * 1024


def jpeg(n: int) -> bytes:
    """JPEG válido de n bytes (relleno tras EOI): AI-004 decodifica la foto, ya no basta una cabecera."""
    return imagenes_prueba.jpeg_con_relleno(n)


def multipart(extra_data=None, archivos=1, tam=2 * KB, nombre="foto.jpg"):
    files = [("imagen", (nombre if i == 0 else f"otra{i}.jpg", jpeg(tam), "image/jpeg")) for i in range(archivos)]
    return {"data": {**FORM, **(extra_data or {})}, "files": files}


@pytest.fixture(autouse=True)
def entorno(monkeypatch):
    monkeypatch.setenv("AI_LAB_ENABLED", "true")
    monkeypatch.setenv("AI_LAB_TOKEN", TOKEN)
    monkeypatch.delenv("AI_MAX_IMAGE_MB", raising=False)
    monkeypatch.delenv("AI_MAX_BODY_MB", raising=False)
    server._fallos.clear()


@pytest.fixture
def cli():
    return ClienteASGI(app)


@pytest.fixture
def limites_pequenos(monkeypatch):
    """Foto máxima 256 KB y cuerpo máximo 512 KB: permite probar excesos sin mover megabytes."""
    monkeypatch.setenv("AI_MAX_IMAGE_MB", "0.25")
    monkeypatch.setenv("AI_MAX_BODY_MB", "0.5")
    return 512 * KB


@pytest.fixture
def vigila_parseo(monkeypatch):
    """Falla si algo intenta leer o parsear el cuerpo de la petición."""
    llamadas = []

    def prohibido(nombre):
        def _f(*a, **k):
            llamadas.append(nombre)
            raise AssertionError(f"se intentó leer el cuerpo: {nombre}")
        return _f

    for nombre in ("form", "stream", "body", "json"):
        monkeypatch.setattr(starlette.requests.Request, nombre, prohibido(nombre))
    return llamadas


@pytest.fixture
def temporales(monkeypatch):
    """Registra los SpooledTemporaryFile que crea Starlette para el multipart."""
    creados = []

    class Rastreado(tempfile.SpooledTemporaryFile):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            creados.append(self)

    monkeypatch.setattr(starlette.formparsers, "SpooledTemporaryFile", Rastreado)
    return creados


def sin_excepciones(cli):
    assert cli.traza.app_error is None, f"excepción ASGI: {cli.traza.app_error!r}"
    assert cli.traza.inicios_de_respuesta <= 1, "respuesta duplicada"


# =========================== COR-002: autenticación ANTES de parsear el cuerpo ==============================


@pytest.mark.parametrize("ruta", ["/analizar", "/analizar-simulado", "/config"])
@pytest.mark.parametrize("headers", [{}, {"X-Lab-Token": "incorrecto"}])
def test_no_autenticada_se_rechaza_sin_leer_ni_parsear_el_cuerpo(cli, vigila_parseo, ruta, headers):
    r = cli.post(ruta, headers=headers, **multipart(tam=300 * KB))
    assert r.status_code == 401 and r.json()["error"]["codigo"] == "no_autorizado"
    assert cli.traza.receive_llamadas == 0 and cli.traza.bytes_entregados == 0  # nunca llamó a receive()
    assert vigila_parseo == []
    sin_excepciones(cli)


def test_deshabilitado_404_sin_leer_el_cuerpo(cli, vigila_parseo, monkeypatch):
    monkeypatch.delenv("AI_LAB_ENABLED")
    r = cli.post("/analizar", headers=H, **multipart())
    assert r.status_code == 404 and cli.traza.receive_llamadas == 0 and vigila_parseo == []


def test_limite_de_intentos_429_sin_leer_el_cuerpo(cli, vigila_parseo, monkeypatch):
    monkeypatch.setattr(server, "MAX_FALLOS_POR_MINUTO", 2)
    for _ in range(2):
        assert cli.post("/analizar", headers={"X-Lab-Token": "mal"}, **multipart()).status_code == 401
    # superado el límite: incluso el token CORRECTO se rechaza (frena la fuerza bruta)
    for headers in ({"X-Lab-Token": "mal"}, H):
        r = cli.post("/analizar", headers=headers, **multipart())
        assert r.status_code == 429 and r.headers["retry-after"] == "60"
        assert cli.traza.receive_llamadas == 0
    assert vigila_parseo == []


def test_un_intento_fallido_se_cuenta_una_sola_vez(cli):
    cli.post("/analizar", headers={"X-Lab-Token": "mal"}, **multipart())
    assert len(server._fallos) == 1
    cli.get("/config", headers={})
    assert len(server._fallos) == 2
    cli.post("/analizar", headers=H, **multipart())  # éxito: no suma fallos
    assert len(server._fallos) == 2


def test_la_dependencia_falla_cerrado_si_el_middleware_no_autentico():
    """Defensa en profundidad: sin pasar por GuardiaLab, las rutas protegidas devuelven 401."""
    directo = ClienteASGI(server.api)
    r = directo.post("/analizar", headers=H, **multipart())
    assert r.status_code == 401 and len(server._fallos) == 0  # y no contó otro fallo


@pytest.mark.parametrize("ruta", ["/", "/health", "/docs", "/openapi.json", "/static/lab.js", "/static/lab.css"])
def test_solo_estas_rutas_son_publicas(cli, ruta):
    assert cli.get(ruta).status_code == 200


@pytest.mark.parametrize("ruta", ["/config", "/analizar", "/analizar-simulado", "/analizar/", "/no-existe", "/admin"])
def test_todo_lo_demas_exige_token(cli, ruta):
    assert cli.get(ruta).status_code == 401 and cli.post(ruta).status_code == 401


def test_token_solo_por_cabecera(cli):
    assert cli.get(f"/config?token={TOKEN}").status_code == 401
    assert cli.get("/config", headers={"Authorization": f"Bearer {TOKEN}"}).status_code == 401
    assert cli.get("/config", headers=H).status_code == 200


# =========================== COR-001: límite del cuerpo HTTP completo =======================================


def test_content_length_excesivo_se_rechaza_sin_leer_nada(cli, vigila_parseo, limites_pequenos):
    r = cli.post("/analizar", headers=H, content_length=50 * MB, **multipart())
    assert r.status_code == 413 and r.json()["error"]["codigo"] == "cuerpo_demasiado_grande"
    assert r.headers["connection"] == "close"
    assert cli.traza.receive_llamadas == 0 and vigila_parseo == []
    sin_excepciones(cli)


def test_sin_content_length_se_cortan_los_bytes_reales(cli, limites_pequenos):
    r = cli.post("/analizar", headers=H, content_length=None, chunks=64 * KB, **multipart(tam=3 * MB))
    t = cli.traza
    assert r.status_code == 413 and r.json()["error"]["codigo"] == "cuerpo_demasiado_grande"
    assert limites_pequenos < t.bytes_entregados <= limites_pequenos + 64 * KB   # cortó al pasar el límite
    assert t.chunks_entregados < t.chunks_totales                                 # no leyó el resto
    sin_excepciones(cli)


def test_transferencia_fragmentada_chunked_se_corta_durante_la_lectura(cli, limites_pequenos):
    r = cli.post("/analizar", headers={**H, "Transfer-Encoding": "chunked"}, content_length=None, chunks=4 * KB,
                 **multipart(tam=2 * MB))
    t = cli.traza
    assert r.status_code == 413
    assert limites_pequenos < t.bytes_entregados <= limites_pequenos + 4 * KB
    assert t.chunks_entregados < t.chunks_totales
    sin_excepciones(cli)


def test_content_length_falso_no_engana_el_conteo(cli, limites_pequenos):
    r = cli.post("/analizar", headers=H, content_length=100, chunks=32 * KB, **multipart(tam=2 * MB))
    t = cli.traza
    assert r.status_code == 413 and t.bytes_entregados <= limites_pequenos + 32 * KB
    assert t.chunks_entregados < t.chunks_totales
    sin_excepciones(cli)


def test_content_length_malformado_se_ignora_y_se_cuentan_los_bytes(cli, limites_pequenos):
    r = cli.post("/analizar", headers=H, content_length="abc", chunks=32 * KB, **multipart(tam=2 * MB))
    assert r.status_code == 413 and cli.traza.chunks_entregados < cli.traza.chunks_totales
    sin_excepciones(cli)


def test_json_sin_foto_tiene_su_propio_limite_pequeno(cli):
    r = cli.post("/analizar-simulado", headers=H, content=b'{"cotizacion_id":"' + b"x" * 200 * KB + b'"}',
                 content_length=None, chunks=16 * KB)
    assert r.status_code == 413
    assert cli.traza.bytes_entregados <= server.MAX_JSON_BYTES + 16 * KB
    sin_excepciones(cli)


def test_multipart_con_muchas_partes_pequenas_excede_el_cuerpo(cli, limites_pequenos):
    campos = {f"campo{i}": "x" * KB for i in range(700)}  # ~700 KB en 700 partes de 1 KB (> 512 KB)
    r = cli.post("/analizar", headers=H, content_length=None, chunks=16 * KB, **multipart(extra_data=campos))
    assert r.status_code == 413 and r.json()["error"]["codigo"] == "cuerpo_demasiado_grande"
    assert cli.traza.chunks_entregados < cli.traza.chunks_totales
    sin_excepciones(cli)


def test_demasiados_campos_dentro_del_limite_de_bytes_413(cli):
    campos = {f"campo{i}": "x" for i in range(server.MAX_CAMPOS + 5)}  # pocos bytes, demasiadas partes
    r = cli.post("/analizar", headers=H, **multipart(extra_data=campos))
    assert r.status_code == 413 and r.json()["error"]["codigo"] == "cuerpo_demasiado_grande"
    sin_excepciones(cli)


def test_mas_de_un_archivo_413(cli):
    r = cli.post("/analizar", headers=H, **multipart(archivos=2))
    assert r.status_code == 413 and r.json()["error"]["codigo"] == "cuerpo_demasiado_grande"
    sin_excepciones(cli)


def test_campo_de_texto_enorme_413(cli):
    r = cli.post("/analizar", headers=H, **multipart(extra_data={"accion_id": "x" * (server.MAX_CAMPO_BYTES + 100)}))
    assert r.status_code == 413
    sin_excepciones(cli)


def test_archivo_individual_excesivo_413_con_codigo_de_imagen(cli, monkeypatch):
    monkeypatch.setenv("AI_MAX_IMAGE_MB", "0.001")           # ~1 KB por foto; el cuerpo (foto + 1 MB) sí cabe
    r = cli.post("/analizar", headers=H, **multipart(tam=20 * KB))
    assert r.status_code == 413 and r.json()["error"]["codigo"] == "imagen_demasiado_grande"
    sin_excepciones(cli)


def test_solicitud_valida_dentro_de_los_limites(cli, limites_pequenos):
    r = cli.post("/analizar", headers=H, chunks=16 * KB, **multipart(tam=100 * KB))
    assert r.status_code == 200 and r.json()["imagen"]["tamano_bytes"] == 100 * KB
    assert cli.traza.chunks_entregados == cli.traza.chunks_totales   # sí se leyó el cuerpo completo
    sin_excepciones(cli)


def test_valida_sin_content_length_y_fragmentada(cli, limites_pequenos):
    r = cli.post("/analizar", headers=H, content_length=None, chunks=8 * KB, **multipart(tam=50 * KB))
    assert r.status_code == 200
    sin_excepciones(cli)


def test_413_conserva_cabeceras_de_seguridad_y_una_sola_respuesta(cli, limites_pequenos):
    r = cli.post("/analizar", headers=H, content_length=None, chunks=64 * KB, **multipart(tam=2 * MB))
    assert r.headers["cache-control"] == "no-store" and r.headers["x-content-type-options"] == "nosniff"
    assert cli.traza.inicios_de_respuesta == 1
    cuerpos = [m for m in cli.traza.mensajes if m["type"] == "http.response.body"]
    assert len(cuerpos) == 1


@pytest.mark.parametrize("peticion,status,codigo", [
    (dict(headers={}), 401, "no_autorizado"),
    (dict(headers=H, content_length=50 * MB), 413, "cuerpo_demasiado_grande"),
])
def test_respuestas_4xx_conservadas(cli, peticion, status, codigo):
    r = cli.post("/analizar", **peticion, **multipart())
    assert r.status_code == status and r.json()["error"]["codigo"] == codigo


def test_respuesta_404_y_429_conservadas(cli, monkeypatch):
    monkeypatch.setattr(server, "MAX_FALLOS_POR_MINUTO", 1)
    cli.post("/analizar", headers={"X-Lab-Token": "mal"}, **multipart())
    assert cli.post("/analizar", headers=H, **multipart()).status_code == 429
    monkeypatch.delenv("AI_LAB_ENABLED")
    assert cli.post("/analizar", headers=H, **multipart()).status_code == 404


def test_limites_de_configuracion_incoherentes_no_arrancan(monkeypatch):
    monkeypatch.setenv("AI_MAX_IMAGE_MB", "10")
    monkeypatch.setenv("AI_MAX_BODY_MB", "10")  # el cuerpo no puede ser menor o igual que la foto
    with pytest.raises(RuntimeError):
        server.validar_configuracion()
    monkeypatch.setenv("AI_MAX_BODY_MB", "mucho")
    with pytest.raises(RuntimeError):
        server.validar_configuracion()
    monkeypatch.setenv("AI_MAX_BODY_MB", "11")
    server.validar_configuracion()


def test_limite_por_defecto_es_foto_mas_sobrecarga():
    assert server.max_imagen_bytes() == 10 * MB and server.max_cuerpo_bytes() == 11 * MB


# =========================== archivos temporales: se cierran siempre ========================================


def test_temporales_se_cierran_tras_413_por_cuerpo(cli, temporales, limites_pequenos, monkeypatch):
    monkeypatch.setattr(starlette.formparsers.MultiPartParser, "spool_max_size", 16 * KB)  # fuerza a disco
    r = cli.post("/analizar", headers=H, content_length=None, chunks=32 * KB, **multipart(tam=2 * MB))
    assert r.status_code == 413
    assert temporales and all(f.closed for f in temporales)
    sin_excepciones(cli)


def test_temporales_se_cierran_tras_413_de_archivo_individual(cli, temporales, monkeypatch):
    monkeypatch.setenv("AI_MAX_IMAGE_MB", "0.05")
    monkeypatch.setattr(starlette.formparsers.MultiPartParser, "spool_max_size", 16 * KB)
    r = cli.post("/analizar", headers=H, **multipart(tam=200 * KB))
    assert r.status_code == 413 and r.json()["error"]["codigo"] == "imagen_demasiado_grande"
    assert temporales and all(f.closed for f in temporales)


def test_temporales_se_cierran_tras_422_de_formato(cli, temporales, monkeypatch):
    monkeypatch.setattr(starlette.formparsers.MultiPartParser, "spool_max_size", 16 * KB)
    r = cli.post("/analizar", headers=H, data=FORM, files={"imagen": ("a.jpg", os.urandom(200 * KB), "image/jpeg")})
    assert r.status_code == 422
    assert temporales and all(f.closed for f in temporales)


def test_temporales_se_cierran_si_el_cliente_se_desconecta_a_mitad(cli, temporales, monkeypatch):
    monkeypatch.setattr(starlette.formparsers.MultiPartParser, "spool_max_size", 16 * KB)
    cli.post("/analizar", headers=H, chunks=32 * KB, desconectar_tras=3, **multipart(tam=1 * MB))
    assert temporales and all(f.closed for f in temporales)
    assert cli.traza.chunks_entregados == 3
    sin_excepciones(cli)  # la desconexión no produce excepciones ASGI hacia el servidor


def test_temporales_se_cierran_tras_exito_y_tras_error_del_proveedor(cli, temporales, monkeypatch):
    monkeypatch.setattr(starlette.formparsers.MultiPartParser, "spool_max_size", 16 * KB)
    assert cli.post("/analizar", headers=H, **multipart(tam=100 * KB)).status_code == 200
    assert cli.post("/analizar", headers=H, **multipart(tam=100 * KB, extra_data={"escenario": "error_cuota"})).status_code == 429
    assert len(temporales) == 2 and all(f.closed for f in temporales)


def test_el_laboratorio_no_deja_archivos_en_disco(cli, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    tempfile.tempdir = None  # que tempfile relea TMPDIR
    try:
        monkeypatch.setattr(starlette.formparsers.MultiPartParser, "spool_max_size", 16 * KB)
        assert cli.post("/analizar", headers=H, **multipart(tam=300 * KB)).status_code == 200
        assert cli.post("/analizar", headers=H, content_length=None, chunks=64 * KB,
                        **multipart(tam=12 * MB)).status_code == 413
        assert list(tmp_path.iterdir()) == []
    finally:
        tempfile.tempdir = None


# =========================== sin consumo real de IA ==========================================================


def test_sin_red_ni_consumo_real(cli, monkeypatch):
    def sin_red(*a, **k):
        raise AssertionError("el laboratorio intentó usar la red")

    for nombre in ("connect", "connect_ex"):
        monkeypatch.setattr(socket.socket, nombre, sin_red)
    monkeypatch.setattr(socket, "getaddrinfo", sin_red)
    r = cli.post("/analizar", headers=H, **multipart(tam=50 * KB))
    j = r.json()
    assert r.status_code == 200 and r.headers["x-simulado"] == "true"
    assert j["meta"]["simulado"] is True and j["meta"]["proveedor"] == "mock"
    c = j["consumo"]
    assert c["simulado"] is True and c["tokens_entrada"] == 0 and c["tokens_salida"] == 0
    assert c["imagenes"] == 0 and c["costo_estimado_usd"] == 0
