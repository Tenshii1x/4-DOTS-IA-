import re
import shutil
import subprocess
from pathlib import Path

import pytest
from asgi_client import ClienteASGI

import server
from server import app

TOKEN = "token-de-prueba-0123456789"
H = {"X-Lab-Token": TOKEN}
FORM = {"cotizacion_id": "COT-001", "grupo_id": "sala-01"}
import imagenes_prueba as img

# AI-004: la foto ahora se DECODIFICA con Pillow, así que los fixtures son imágenes reales (antes, cabeceras mínimas).
JPEG, PNG, WEBP = img.jpeg(), img.png(), img.webp()
client = ClienteASGI(app)  # sin TestClient: ver asgi_client.py


@pytest.fixture(autouse=True)
def lab_habilitado(monkeypatch):
    monkeypatch.setenv("AI_LAB_ENABLED", "true")
    monkeypatch.setenv("AI_LAB_TOKEN", TOKEN)
    monkeypatch.delenv("AI_MAX_IMAGE_MB", raising=False)
    server._fallos.clear()


def subir(datos=JPEG, nombre="foto.jpg", tipo="image/jpeg", headers=H, **form):
    return client.post("/analizar", headers=headers, data={**FORM, **form}, files={"imagen": (nombre, datos, tipo)})


# --- deshabilitado por defecto ---------------------------------------------------------------------------


@pytest.mark.parametrize("ruta", ["/", "/docs", "/openapi.json", "/config"])
def test_deshabilitado_responde_404(monkeypatch, ruta):
    monkeypatch.delenv("AI_LAB_ENABLED")
    assert client.get(ruta, headers=H).status_code == 404


def test_deshabilitado_tampoco_acepta_posts(monkeypatch):
    monkeypatch.setenv("AI_LAB_ENABLED", "false")
    assert subir().status_code == 404
    assert client.post("/analizar-simulado", headers=H, json=FORM).status_code == 404


def test_health_siempre_disponible_y_sin_datos_sensibles(monkeypatch):
    monkeypatch.delenv("AI_LAB_ENABLED")
    j = client.get("/health").json()
    assert j == {"estado": "ok", "servicio": "ai-lab", "habilitado": False, "simulado": True}
    assert TOKEN not in client.get("/health").text


def test_habilitado_sin_token_valido_no_arranca(monkeypatch):
    monkeypatch.setenv("AI_LAB_TOKEN", "corto")
    with pytest.raises(RuntimeError):
        server.validar_configuracion()
    monkeypatch.delenv("AI_LAB_TOKEN")
    with pytest.raises(RuntimeError):
        server.validar_configuracion()
    monkeypatch.setenv("AI_LAB_ENABLED", "false")
    server.validar_configuracion()  # deshabilitado: no exige token


# --- token ------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("headers", [{}, {"X-Lab-Token": "incorrecto"}, {"X-Lab-Token": ""}, {"X-Lab-Token": TOKEN + "x"}])
def test_sin_token_o_incorrecto_401(headers):
    assert subir(headers=headers).status_code == 401
    assert client.post("/analizar-simulado", headers=headers, json=FORM).status_code == 401
    assert client.get("/config", headers=headers).status_code == 401


def test_el_token_no_se_acepta_por_query():
    assert client.get(f"/config?token={TOKEN}").status_code == 401


def test_respuesta_401_no_revela_el_token():
    r = subir(headers={"X-Lab-Token": "incorrecto"})
    assert r.json()["error"]["codigo"] == "no_autorizado" and TOKEN not in r.text


def test_demasiados_intentos_fallidos_429(monkeypatch):
    monkeypatch.setattr(server, "MAX_FALLOS_POR_MINUTO", 3)
    codigos = [client.get("/config", headers={"X-Lab-Token": "mal"}).status_code for _ in range(5)]
    assert codigos == [401, 401, 401, 429, 429]


# --- página y Swagger --------------------------------------------------------------------------------------


def test_pagina_movil_con_camara_y_sin_recursos_externos():
    r = client.get("/")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    html = r.text
    assert 'name="viewport"' in html and "width=device-width" in html
    assert 'capture="environment"' in html and 'accept="image/jpeg,image/png,image/webp"' in html
    assert "SIMULADO" in html and 'type="password"' in html
    assert not re.search(r'(src|href)="https?://', html)  # sin CDN: funciona por túnel y no filtra datos
    csp = r.headers["content-security-policy"]
    assert "default-src 'none'" in csp and "frame-ancestors 'none'" in csp
    assert "unsafe-inline" not in csp and "script-src 'self'" in csp and "style-src 'self'" in csp


def test_cabeceras_de_seguridad():
    r = client.get("/health")
    assert r.headers["cache-control"] == "no-store" and r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["referrer-policy"] == "no-referrer"


def test_swagger_accesible_con_boton_authorize():
    assert client.get("/docs").status_code == 200
    esquema = client.get("/openapi.json").json()
    assert "/analizar" in esquema["paths"] and "/analizar-simulado" in esquema["paths"]
    assert "APIKeyHeader" in esquema["components"]["securitySchemes"]


# --- /config -----------------------------------------------------------------------------------------------


def test_config():
    j = client.get("/config", headers=H).json()
    assert "sala_cajas" in j["escenarios"] and j["max_imagen_mb"] == 10 and j["proveedor_defecto"] == "mock"  # AI-004: sustituye al antiguo "simulado": true fijo


# --- multipart --------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "datos,nombre,mime",
    [(JPEG, "a.jpg", "image/jpeg"), (PNG, "b.png", "image/png"), (WEBP, "c.webp", "image/webp")],
    ids=["jpeg", "png", "webp"],
)
def test_multipart_formatos_validos(datos, nombre, mime):
    r = subir(datos, nombre)
    assert r.status_code == 200 and r.headers["X-Simulado"] == "true"
    j = r.json()
    assert j["imagen"]["tipo_mime"] == mime and j["imagen"]["tamano_bytes"] == len(datos)
    assert len(j["imagen"]["sha256"]) == 64
    assert j["meta"]["simulado"] is True and j["consumo"]["tokens_entrada"] == 0 and j["consumo"]["imagenes"] == 0
    assert j["resultado"]["estado"] == "awaiting_information"
    assert [o["cantidad"] for o in j["resultado"]["objetos"]] == [1, 1, 1, 5]
    assert j["resultado"]["objetos"][-1]["peso_unitario_kg"] is None


def test_multipart_el_tipo_se_verifica_por_contenido_no_por_nombre():
    r = subir(b"esto no es una imagen", "foto.jpg", "image/jpeg")
    assert r.status_code == 422
    assert subir(b"<script>alert(1)</script>", "x.png", "image/png").status_code == 422


def test_multipart_vacia_422():
    assert subir(b"").status_code == 422


def test_multipart_demasiado_grande_413(monkeypatch):
    monkeypatch.setenv("AI_MAX_IMAGE_MB", "0.001")  # ~1 KB
    r = subir(JPEG + b"\x00" * 2000)
    assert r.status_code == 413 and r.json()["error"]["codigo"] == "imagen_demasiado_grande"
    assert subir(JPEG).status_code == 200  # el límite no afecta a imágenes pequeñas


def test_multipart_campos_invalidos_422():
    assert subir(intento="3").status_code == 422
    assert subir(intento="abc").status_code == 422
    assert client.post("/analizar", headers=H, data=FORM).status_code == 422  # sin imagen
    assert client.post("/analizar", headers=H, data={"grupo_id": "g"}, files={"imagen": ("a.jpg", JPEG)}).status_code == 422


def test_multipart_segunda_toma_y_accion():
    j = subir(intento="2", accion_id="act-001").json()
    assert j["resultado"]["intento"] == 2
    assert "fotografia" not in j["resultado"]["acciones_requeridas"][0]["metodos_permitidos"]


def test_nombre_de_archivo_con_ruta_se_sanea():
    assert subir(nombre="../../etc/passwd.jpg").json()["imagen"]["nombre"] == "passwd.jpg"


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
def test_multipart_errores_del_proveedor_mock(escenario, status, codigo):
    r = subir(escenario=escenario)
    assert r.status_code == status and r.headers["X-Simulado"] == "true"
    assert r.json()["error"]["codigo"] == codigo


def test_multipart_no_guarda_la_foto(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert subir().status_code == 200
    assert list(tmp_path.iterdir()) == []


def test_multipart_es_determinista():
    a, b = subir().json(), subir().json()
    assert a == b


# --- JSON sin imagen (AI-002) ----------------------------------------------------------------------------


def test_analizar_simulado_json_ok_con_token():
    r = client.post("/analizar-simulado", headers=H, json=FORM)
    assert r.status_code == 200 and r.json()["meta"]["simulado"] is True
    assert client.post("/analizar-simulado", headers=H, json={**FORM, "intento": 3}).status_code == 422
    assert client.post("/analizar-simulado", headers=H, json={"grupo_id": "x"}).status_code == 422
    e = client.post("/analizar-simulado", headers=H, json={**FORM, "escenario": "error_cuota"})
    assert e.status_code == 429 and e.json()["error"]["codigo"] == "proveedor_cuota"


# --- interfaz sin código ni estilos en línea (CSP sin 'unsafe-inline') -------------------------------------


def test_html_sin_script_ni_estilos_en_linea_y_con_recursos_locales():
    html = client.get("/").text
    assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html)  # ningún <script> con código incrustado
    assert "<style" not in html and "style=" not in html and "onclick=" not in html
    assert 'src="/static/lab.js"' in html and 'href="/static/lab.css"' in html


@pytest.mark.parametrize("ruta,tipo", [("/static/lab.js", "text/javascript"), ("/static/lab.css", "text/css")])
def test_recursos_estaticos_publicos_y_con_cabeceras(ruta, tipo):
    r = client.get(ruta, headers={})
    assert r.status_code == 200 and r.headers["content-type"].startswith(tipo)
    assert r.headers["x-content-type-options"] == "nosniff"


def test_estaticos_404_si_deshabilitado(monkeypatch):
    monkeypatch.delenv("AI_LAB_ENABLED")
    assert client.get("/static/lab.js").status_code == 404


def test_js_tiene_guards_y_libera_object_urls():
    js = (Path(server.__file__).parent / "static" / "lab.js").read_text(encoding="utf-8")
    assert "if (!archivo || enviando) return" in js and "if (conectando) return" in js
    assert "URL.revokeObjectURL" in js and '"pagehide"' in js


@pytest.mark.skipif(shutil.which("node") is None, reason="node no disponible")
def test_js_sintaxis_valida():
    ruta = Path(server.__file__).parent / "static" / "lab.js"
    assert subprocess.run(["node", "--check", str(ruta)], capture_output=True, timeout=30).returncode == 0


# --- AI-006: reconocimiento visible en el laboratorio -------------------------------------------------------


def test_el_laboratorio_expone_incertidumbres_tipificadas_y_descartados_del_mock():
    r = subir(escenario="reco_oficina")
    assert r.status_code == 200
    j = r.json()
    assert j["meta"]["simulado"] is True
    assert {(d["nombre"], d["motivo"]) for d in j["descartados"]} == {("Puerta de entrada", "elemento_estructural_o_fijo"), ("Reflejo del monitor", "reflejo")}
    assert "descartados" not in j["resultado"] and "incertidumbres_detalle" not in j["resultado"]  # el contrato público no cambia
    j2 = subir(escenario="reco_variantes").json()
    assert {(d["objeto"], d["tipo"]) for d in j2["incertidumbres_detalle"]} >= {("Lámpara", "variante")}
    assert "reco_variantes" in client.get("/config", headers=H).json()["escenarios"]
