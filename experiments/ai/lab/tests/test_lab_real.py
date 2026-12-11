"""Laboratorio con modo REAL (AI-004). OpenRouter se simula con `httpx.MockTransport`: sin red ni consumo de API."""

import base64
import io
import json
import re
from pathlib import Path

import httpx
import imagenes_prueba as img
import pytest
from asgi_client import ClienteASGI
from PIL import Image

import server
from app.ai_agents import imagenes as imagenes_mod
from server import app

TOKEN = "token-de-prueba-0123456789"
CLAVE = "sk-or-v1-CLAVE-DE-PRUEBA-NO-REAL-0123456789abcdef"
H = {"X-Lab-Token": TOKEN}
QWEN, GEMINI = "qwen/qwen3.8-flash", "google/gemini-3.5-flash-lite"
FORM = {"cotizacion_id": "COT-001", "grupo_id": "sala-01"}
SALIDA = {"objetos": [{"nombre": "Sofá", "categoria": "sala", "cantidad": 2, "caja_cerrada": False,
                       "contenido_visible": "", "incertidumbre": "uno parcialmente tapado"}],
          "calidad": "ok", "motivo": "", "incertidumbres": ["foto algo oscura"]}
USAGE = {"prompt_tokens": 800, "completion_tokens": 200, "total_tokens": 1000,
         "completion_tokens_details": {"reasoning_tokens": 50}, "cost": 0.0004}
FOTO = img.jpeg()
cli = ClienteASGI(app)
ARCHIVO_USO = lambda tmp: Path(tmp) / "usage.jsonl"  # noqa: E731


def respuesta_ok(modelo, salida=SALIDA, usage=USAGE):
    return httpx.Response(200, json={
        "id": "gen-" + modelo.split("/")[0], "model": modelo + "-efectivo", "provider": "ProveedorX",
        "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(salida)}}], "usage": usage})


class Guion:
    def __init__(self, *pasos):
        self.pasos, self.peticiones = list(pasos), []

    async def __call__(self, request):
        self.peticiones.append(request)
        paso = self.pasos.pop(0) if len(self.pasos) > 1 else self.pasos[0]
        if isinstance(paso, Exception):
            raise paso
        return paso(request) if callable(paso) else paso


@pytest.fixture(autouse=True)
def lab(monkeypatch):
    monkeypatch.setenv("AI_LAB_ENABLED", "true")
    monkeypatch.setenv("AI_LAB_TOKEN", TOKEN)


@pytest.fixture
def real(monkeypatch):
    monkeypatch.setenv("AI_LAB_REAL_ENABLED", "true")
    monkeypatch.setenv("OPENROUTER_API_KEY", CLAVE)


@pytest.fixture
def openrouter(monkeypatch, real):
    """Sustituye el cliente HTTP del proveedor por uno con transporte simulado. Devuelve el guion para inspeccionarlo."""
    def instalar(*pasos):
        g = Guion(*pasos or (lambda r: respuesta_ok(json.loads(r.content)["model"]),))
        monkeypatch.setattr(server, "crear_cliente_http", lambda: httpx.AsyncClient(transport=httpx.MockTransport(g)))
        return g
    return instalar


def subir(modelo="mock", datos=FOTO, headers=H, real_ok=None, **form):
    data = {**FORM, "modelo": modelo, **form}
    if real_ok if real_ok is not None else modelo != "mock":
        data.setdefault("confirmar_real", "true")
    return cli.post("/analizar", headers=headers, data=data, files={"imagen": ("foto.jpg", datos, "image/jpeg")})


def eventos(tmp_path):
    f = ARCHIVO_USO(tmp_path)
    return img.resultados_libro(f)


# --- Mock sigue siendo el predeterminado; modo real deshabilitado por defecto -----------------------------------


def test_sin_modelo_se_usa_mock_y_no_hay_consumo():
    r = cli.post("/analizar", headers=H, data=FORM, files={"imagen": ("f.jpg", FOTO, "image/jpeg")})
    j = r.json()
    assert r.status_code == 200 and r.headers["x-simulado"] == "true" and j["meta"]["simulado"] is True
    assert j["modelo_solicitado"] == "mock" and j["consumo"]["tokens_entrada"] == 0


def test_mock_tambien_procesa_la_foto_y_lo_informa():
    p = subir(datos=img.jpeg(3200, 2400)).json()["procesamiento"]
    assert (p["ancho_original"], p["alto_original"], p["ancho_final"], p["alto_final"]) == (3200, 2400, 1600, 1200)
    assert p["formato_final"] == "JPEG" and p["bytes_finales"] > 0 and p["tiempo_ms"] >= 0 and p["metadatos_eliminados"]


def test_modo_real_deshabilitado_por_defecto(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENROUTER_API_KEY", CLAVE)  # aunque haya clave, sin AI_LAB_REAL_ENABLED no se llama
    monkeypatch.setattr(server, "crear_cliente_http", lambda: pytest.fail("no debe crearse cliente"))
    r = subir(QWEN)
    assert r.status_code == 403 and r.json()["error"]["codigo"] == "modo_real_deshabilitado"
    assert eventos(tmp_path) == []


def test_real_habilitado_pero_sin_clave(monkeypatch):
    monkeypatch.setenv("AI_LAB_REAL_ENABLED", "true")
    r = subir(QWEN)
    assert r.status_code == 503 and r.json()["error"]["codigo"] == "credenciales_ausentes"


def test_modelo_no_autorizado_422_sin_llamar(real, monkeypatch, tmp_path):
    monkeypatch.setattr(server, "crear_cliente_http", lambda: pytest.fail("no debe llamar"))
    for malo in ("openai/gpt-4o", "qwen/qwen3.8-max-0902", "../../etc", "openrouter/auto", QWEN + "x"):
        r = subir(malo)
        assert r.status_code == 422 and r.json()["error"]["codigo"] == "modelo_no_autorizado", malo
    assert eventos(tmp_path) == []


def test_exige_confirmacion_explicita_en_cada_analisis_real(openrouter):
    g = openrouter()
    r = subir(QWEN, real_ok=False)
    assert r.status_code == 422 and r.json()["error"]["codigo"] == "confirmacion_requerida" and not g.peticiones
    assert subir(QWEN, confirmar_real="si").status_code == 422 and not g.peticiones
    assert subir(QWEN).status_code == 200 and len(g.peticiones) == 1


def test_escenarios_simulados_solo_en_mock(openrouter):
    g = openrouter()
    r = subir(QWEN, escenario="sala_cajas")
    assert r.status_code == 422 and r.json()["error"]["codigo"] == "escenario_solo_mock" and not g.peticiones
    assert subir("mock", escenario="sala_cajas").status_code == 200


def test_lista_de_modelos_configurable_desde_el_servidor(openrouter, monkeypatch):
    openrouter()
    monkeypatch.setenv("AI_ALLOWED_MODELS", f"{QWEN},{GEMINI},meta/otro")
    assert subir("meta/otro").status_code == 200
    monkeypatch.setenv("AI_ALLOWED_MODELS", GEMINI)
    monkeypatch.setenv("AI_REVIEW_MODEL", GEMINI)
    assert subir(QWEN).json()["error"]["codigo"] == "modelo_no_autorizado"


# --- análisis real simulado de extremo a extremo -----------------------------------------------------------------


def test_analisis_real_devuelve_resultado_consumo_y_procesamiento(openrouter, tmp_path):
    g = openrouter()
    r = subir(QWEN, datos=img.jpeg(3200, 2400), rol="primario", evidencia_id="EVD-7")
    j = r.json()
    assert r.status_code == 200 and r.headers["x-simulado"] == "false"
    assert j["meta"]["simulado"] is False and j["consumo"]["simulado"] is False and j["modelo_solicitado"] == QWEN
    assert j["resultado"]["objetos"][0]["nombre"] == "Sofá" and j["resultado"]["objetos"][0]["cantidad"] == 2
    assert j["incertidumbres"] == ["Sofá: uno parcialmente tapado", "foto algo oscura", "Sofá: No se distingue la variante del sofá (plazas, en L o en U)."]  # AI-006: regla local de variante
    c = j["consumo"]
    assert (c["tokens_entrada"], c["tokens_salida"], c["tokens_razonamiento"], c["tokens_total"]) == (800, 200, 50, 1000)
    assert c["costo_reportado_usd"] == "0.0004" and c["modelo_devuelto"] == QWEN + "-efectivo"
    assert c["proveedor_inferencia"] == "ProveedorX" and c["generation_id"] == "gen-qwen" and c["latencia_ms"] >= 0
    assert j["procesamiento"]["ancho_final"] == 1600 and len(g.peticiones) == 1
    (ev,) = eventos(tmp_path)
    assert (ev["rol"], ev["evidencia_id"], ev["cotizacion_id"], ev["grupo_id"], ev["modelo_solicitado"]) == \
           ("primario", "EVD-7", "COT-001", "sala-01", QWEN)


def test_se_envia_la_foto_procesada_no_la_original(openrouter):
    g = openrouter()
    gps = Image.Exif()
    gps.get_ifd(0x8825)[1] = "N"
    gps[0x010F] = "MarcaPrivada"
    b = io.BytesIO()
    img.imagen_rgb(3200, 2400).save(b, "JPEG", exif=gps)
    original = b.getvalue()
    assert b"MarcaPrivada" in original
    assert subir(QWEN, datos=original).status_code == 200
    cuerpo = json.loads(g.peticiones[0].content)
    url = next(c for c in cuerpo["messages"][1]["content"] if c["type"] == "image_url")["image_url"]["url"]
    enviada = base64.b64decode(url.split(",", 1)[1])
    assert Image.open(io.BytesIO(enviada)).size == (1600, 1200) and b"MarcaPrivada" not in enviada
    assert len(Image.open(io.BytesIO(enviada)).getexif()) == 0


def test_comparacion_manual_de_dos_modelos_con_la_misma_foto(openrouter, tmp_path):
    g = openrouter()
    a = subir(QWEN, rol="comparacion", evidencia_id="EVD-1").json()
    b = subir(GEMINI, rol="comparacion", evidencia_id="EVD-1").json()
    assert [json.loads(p.content)["model"] for p in g.peticiones] == [QWEN, GEMINI]  # una llamada por acción, en orden
    assert a["modelo_solicitado"] == QWEN and b["modelo_solicitado"] == GEMINI
    assert a["consumo"]["modelo_devuelto"] != b["consumo"]["modelo_devuelto"]
    evs = eventos(tmp_path)
    assert [e["modelo_solicitado"] for e in evs] == [QWEN, GEMINI] and {e["evidencia_id"] for e in evs} == {"EVD-1"}
    assert evs[0]["request_id"] != evs[1]["request_id"] and {e["rol"] for e in evs} == {"comparacion"}


def test_el_modo_real_con_mock_no_se_mezclan_en_el_registro(openrouter, tmp_path):
    openrouter()
    subir("mock")
    assert eventos(tmp_path) == []  # Mock jamás deja eventos de consumo real
    subir(QWEN)
    assert len(eventos(tmp_path)) == 1 and eventos(tmp_path)[0]["simulado"] is False


def test_modelo_gratuito_real_no_se_confunde_con_mock(openrouter):
    openrouter(respuesta_ok(QWEN, usage={"prompt_tokens": 700, "completion_tokens": 90, "cost": 0}))
    c = subir(QWEN).json()["consumo"]
    assert c["simulado"] is False and c["costo_reportado_usd"] == "0" and c["tokens_entrada"] == 700


def test_consumo_desconocido_se_informa_como_null(openrouter):
    openrouter(respuesta_ok(QWEN, usage={}))
    c = subir(QWEN).json()["consumo"]
    assert c["tokens_entrada"] is None and c["costo_reportado_usd"] is None and c["costo_estimado_usd"] is None


# --- errores del proveedor -------------------------------------------------------------------------------------


@pytest.mark.parametrize("paso,http,codigo", [
    (httpx.Response(401, json={}), 503, "proveedor_autenticacion"),
    (httpx.Response(402, json={}), 429, "proveedor_cuota"),
    (httpx.Response(400, json={}), 502, "proveedor_solicitud_invalida"),
    (httpx.ReadTimeout("x"), 504, "proveedor_timeout"),
    (httpx.Response(200, json={"choices": [{"message": {"content": "no es json"}, "finish_reason": "stop"}]}), 503,
     "proveedor_respuesta_invalida"),
])
def test_errores_de_openrouter_son_controlados_y_marcados_como_reales(openrouter, tmp_path, paso, http, codigo):
    openrouter(paso)
    r = subir(QWEN)
    j = r.json()
    assert r.status_code == http and j["error"]["codigo"] == codigo and r.headers["x-simulado"] == "false"
    assert j["error"]["detalles"]["simulado"] is False and CLAVE not in r.text
    assert len(eventos(tmp_path)) == 1  # el intento fallido también queda registrado


def test_no_se_cae_a_mock_silenciosamente(openrouter):
    openrouter(httpx.Response(503, json={}))
    r = subir(QWEN)
    assert r.status_code == 502 and r.json()["error"]["detalles"]["simulado"] is False and "resultado" not in r.json()


def test_reintento_tecnico_cuenta_y_se_registra(openrouter, tmp_path):
    g = openrouter(httpx.Response(503, json={}), respuesta_ok(QWEN))
    assert subir(QWEN, rol="primario").status_code == 200 and len(g.peticiones) == 2
    assert [(e["reintento_tecnico"], e["intento_llamada"], e["rol"]) for e in eventos(tmp_path)] == \
           [(False, 1, "primario"), (True, 2, "primario")]


# --- controles técnicos ------------------------------------------------------------------------------------------


def test_limite_de_analisis_reales_por_minuto(openrouter, monkeypatch):
    g = openrouter()
    monkeypatch.setenv("AI_MAX_REQUESTS_PER_MINUTE", "2")
    assert [subir(QWEN, cotizacion_id=f"C{i}").status_code for i in range(2)] == [200, 200]
    r = subir(QWEN, cotizacion_id="C9")
    assert r.status_code == 429 and r.json()["error"]["codigo"] == "limite_de_uso" and len(g.peticiones) == 2
    assert subir("mock").status_code == 200  # Mock no consume el cupo de llamadas reales


def test_limite_de_llamadas_por_cotizacion(openrouter, monkeypatch):
    g = openrouter()
    monkeypatch.setenv("AI_MAX_CALLS_PER_QUOTE", "2")
    assert [subir(QWEN).status_code for _ in range(2)] == [200, 200]
    r = subir(QWEN)
    assert r.status_code == 429 and r.json()["error"]["codigo"] == "proveedor_limite_llamadas" and len(g.peticiones) == 2
    assert subir(QWEN, cotizacion_id="COT-OTRA").status_code == 200


def test_concurrencia_maxima_rechaza_sin_llamar_y_se_libera(openrouter, monkeypatch):
    g = openrouter()
    monkeypatch.setenv("AI_MAX_CONCURRENT_REQUESTS", "1")
    server.CONTROLES.concurrencia.en_curso = 1  # ya hay un análisis real en curso
    r = subir(QWEN)
    assert r.status_code == 429 and r.json()["error"]["codigo"] == "ocupado" and not g.peticiones
    server.CONTROLES.concurrencia.en_curso = 0
    assert subir(QWEN).status_code == 200 and server.CONTROLES.concurrencia.en_curso == 0


@pytest.mark.parametrize("paso", [httpx.Response(402, json={}), httpx.ReadTimeout("x")])
def test_la_concurrencia_se_libera_aunque_falle(openrouter, paso):
    openrouter(paso)
    subir(QWEN)
    assert server.CONTROLES.concurrencia.en_curso == 0


def test_imagen_invalida_no_llama_y_libera_la_concurrencia(openrouter, tmp_path):
    g = openrouter()
    truncada = FOTO[: len(FOTO) // 2]
    r = subir(QWEN, datos=truncada)
    assert r.status_code == 422 and r.json()["error"]["codigo"] == "imagen_corrupta" and not g.peticiones
    assert server.CONTROLES.concurrencia.en_curso == 0 and eventos(tmp_path) == []


def test_cabecera_con_solo_firma_ya_no_pasa(monkeypatch):
    r = subir(datos=b"\xff\xd8\xff\xe0" + b"\x00" * 64)
    # Pillow ni siquiera la reconoce como imagen decodificable: se rechaza (antes bastaba la firma)
    assert r.status_code == 422 and r.json()["error"]["codigo"] in {"imagen_corrupta", "imagen_formato_no_admitido"}


def test_pixeles_excesivos_responden_413(monkeypatch):
    datos = img.png(64, 48)
    monkeypatch.setattr(imagenes_mod, "MAX_PIXELES_ENTRADA", 100)
    r = subir(datos=datos)
    assert r.status_code == 413 and r.json()["error"]["codigo"] == "imagen_pixeles_excesivos"


def test_cliente_lento_en_la_subida_408(monkeypatch):
    monkeypatch.setattr(server, "_timeout_subida", lambda: 0.05)
    c = ClienteASGI(app)
    r = c.post("/analizar", headers=H, data=FORM, files={"imagen": ("f.jpg", img.jpeg_con_relleno(50_000), "image/jpeg")},
               chunks=1000, bloquear_tras=2)
    assert r.status_code == 408 and r.json()["error"]["codigo"] == "tiempo_de_recepcion_agotado"
    assert c.traza.inicios_de_respuesta == 1 and c.traza.app_error is None  # una sola respuesta, sin excepciones


def test_el_plazo_de_subida_viene_de_la_configuracion(monkeypatch):
    monkeypatch.setenv("AI_UPLOAD_TIMEOUT_S", "17")
    assert server._timeout_subida() == 17
    monkeypatch.setenv("AI_UPLOAD_TIMEOUT_S", "x")
    assert server._timeout_subida() == 60  # config inválida: valor seguro, y las rutas responden 503 configuracion_invalida
    assert cli.get("/config", headers=H).status_code == 503


def test_subida_normal_no_se_ve_afectada_por_el_plazo():
    assert subir(datos=img.jpeg_con_relleno(50_000)).status_code == 200


def test_limite_global_de_solicitudes_autenticadas(monkeypatch):
    monkeypatch.setattr(server, "MAX_AUTENTICADAS_POR_MINUTO", 3)
    c = ClienteASGI(app)
    assert [c.get("/config", headers=H).status_code for _ in range(3)] == [200, 200, 200]
    r = c.get("/config", headers=H)
    assert r.status_code == 429 and r.headers["retry-after"] == "60" and c.traza.receive_llamadas == 0
    assert cli.get("/health").status_code == 200 and cli.get("/").status_code == 200  # públicas: no cuentan


def test_las_peticiones_no_autenticadas_no_consumen_el_cupo_autenticado(monkeypatch):
    monkeypatch.setattr(server, "MAX_AUTENTICADAS_POR_MINUTO", 2)
    for _ in range(5):
        cli.get("/config", headers={"X-Lab-Token": "mal"})
    server._fallos.clear()
    assert cli.get("/config", headers=H).status_code == 200


def test_el_limitador_global_ignora_cabeceras_reenviadas_falsificables():
    for i in range(server.MAX_FALLOS_POR_MINUTO):
        assert cli.get("/config", headers={"X-Lab-Token": "mal", "X-Forwarded-For": f"10.0.0.{i}",
                                           "Forwarded": f"for=10.1.1.{i}", "X-Real-IP": f"10.2.2.{i}"}).status_code == 401
    r = cli.get("/config", headers={**H, "X-Forwarded-For": "203.0.113.99"})
    assert r.status_code == 429  # cambiar de IP «reenviada» no evade el límite


# --- /config, secretos y ausencia de llamadas automáticas -----------------------------------------------------------


def test_config_lista_modelos_y_nunca_la_clave(real):
    r = cli.get("/config", headers=H)
    j = r.json()
    assert j["real_habilitado"] is True and j["credenciales_configuradas"] is True and j["proveedor_defecto"] == "mock"
    assert j["modelos"] == [{"id": GEMINI, "rol": "primario"}, {"id": QWEN, "rol": "revision"}]
    assert j["cascada_habilitada"] is False and CLAVE not in r.text


def test_config_con_real_deshabilitado():
    j = cli.get("/config", headers=H).json()
    assert j["real_habilitado"] is False and j["credenciales_configuradas"] is False


def test_cascada_configurada_no_activa_ningun_escalamiento(openrouter, monkeypatch):
    g = openrouter()
    monkeypatch.setenv("AI_CASCADE_ENABLED", "true")
    assert cli.get("/config", headers=H).json()["cascada_habilitada"] is False
    assert subir(QWEN).status_code == 200 and len(g.peticiones) == 1  # una foto, un modelo, una llamada


def test_la_clave_no_sale_en_ninguna_ruta_ni_error(openrouter, caplog, tmp_path):
    caplog.set_level("DEBUG")
    openrouter(httpx.Response(401, json={"error": {"message": CLAVE}}))
    vistos = [subir(QWEN).text, cli.get("/config", headers=H).text, cli.get("/health").text, cli.get("/").text,
              cli.get("/static/lab.js").text, cli.get("/openapi.json").text, caplog.text]
    f = ARCHIVO_USO(tmp_path)
    vistos.append(f.read_text() if f.exists() else "")
    assert all(CLAVE not in v for v in vistos)


def test_no_hay_llamadas_automaticas(monkeypatch, real, tmp_path):
    """Ni arrancar, ni abrir la página, ni /config, ni cambiar de modelo, ni Mock tocan OpenRouter."""
    async def prohibido(self, *a, **kw):
        raise AssertionError("llamada de red inesperada")

    monkeypatch.setattr(httpx.AsyncClient, "send", prohibido)
    monkeypatch.setattr(server, "crear_cliente_http", lambda: pytest.fail("cliente HTTP creado sin acción del usuario"))
    server.validar_configuracion()  # equivale al arranque (lifespan)
    for ruta in ("/", "/health", "/static/lab.js", "/static/lab.css"):
        assert cli.get(ruta).status_code == 200
    assert cli.get("/config", headers=H).status_code == 200
    assert subir("mock").status_code == 200
    assert eventos(tmp_path) == []


def test_validar_configuracion_falla_cerrado_con_ai_invalida(monkeypatch):
    monkeypatch.setenv("AI_MAX_RETRIES", "5")
    with pytest.raises(RuntimeError):
        server.validar_configuracion()


# --- interfaz ---------------------------------------------------------------------------------------------------


JS = (Path(server.__file__).parent / "static" / "lab.js").read_text(encoding="utf-8")
HTML = (Path(server.__file__).parent / "static" / "index.html").read_text(encoding="utf-8")


def cuerpo_funcion(nombre: str) -> str:
    i = JS.index(f"function {nombre}(")
    return JS[i: JS.index("\n  }\n", i)]


def test_html_tiene_selector_de_modelos_y_mock_inicial():
    assert 'id="modelo"' in HTML and 'id="c-rol"' in HTML and 'id="comparacion"' in HTML and 'id="proc"' in HTML
    assert 'm.value = "mock"' in JS and "Mock (simulado" in JS


def test_cambiar_de_modelo_o_foto_no_hace_llamadas():
    assert re.search(r'\$\("modelo"\)\.addEventListener\("change", actualizarModo\)', JS)
    for nombre in ("actualizarModo", "elegir", "cargarModelos"):
        f = cuerpo_funcion(nombre)
        assert not re.search(r"\bfetch\(|\bapi\(|FormData|enviar\(", f), nombre


def test_el_analisis_real_exige_una_accion_deliberada():
    f = cuerpo_funcion("enviar") if "function enviar(" in JS else JS[JS.index("async function enviar("):]
    assert "window.confirm(" in f and 'confirmar_real", "true"' in f and f.index("window.confirm(") < f.index("api(")
    assert JS.count('addEventListener("submit"') == 1


def test_la_interfaz_conserva_guards_csp_y_object_urls():
    assert "if (!archivo || enviando) return" in JS and "URL.revokeObjectURL" in JS and '"pagehide"' in JS
    assert "script-src 'self'" in server.CSP_PAGINA and "unsafe-inline" not in server.CSP_PAGINA
    assert "<script>" not in HTML and "style=" not in HTML


def test_el_navegador_no_guarda_resultados_ni_la_clave():
    assert JS.count("sessionStorage.setItem") == 1 and "localStorage." not in JS  # solo el token del laboratorio
    # el navegador solo conoce el NOMBRE de la variable (en un aviso), jamás la clave ni cabeceras de OpenRouter
    for prohibido in ("sk-or", "Bearer", "Authorization", "openrouter.ai", "OPENROUTER_API_KEY="):
        assert prohibido not in JS and prohibido not in HTML, prohibido


def test_resultados_y_comparacion_solo_se_pintan_con_textcontent():
    assert "innerHTML" not in JS and "insertAdjacentHTML" not in JS and "document.write" not in JS


def test_se_muestran_los_campos_de_comparacion_pedidos():
    for campo in ("Modelo solicitado", "Modelo efectivo", "Objetos y cantidades", "Incertidumbres", "Calidad visual",
                  "Tokens", "Costo reportado", "Latencia", "JSON"):
        assert campo in JS, campo


# --- AJ-004: evidencia derivada de la foto ------------------------------------------------------------------------


def test_aj004_la_misma_foto_en_dos_modelos_comparte_evidencia_y_es_revision(openrouter, tmp_path):
    openrouter()
    a, b = subir(GEMINI, rol="primario"), subir(QWEN, rol="revision")
    assert a.status_code == b.status_code == 200
    ev = eventos(tmp_path)
    assert ev[0]["evidencia_id"] == ev[1]["evidencia_id"] and ev[0]["evidencia_id"].startswith("ev-")
    assert (ev[0]["misma_imagen_ya_analizada"], ev[1]["misma_imagen_ya_analizada"]) == (False, True)
    assert (ev[0]["rol"], ev[1]["rol"]) == ("primario", "revision")
    assert b.json()["consumo"]["evidencia_id"] == ev[1]["evidencia_id"]


def test_aj004_una_foto_nueva_tiene_otra_evidencia(openrouter, tmp_path):
    openrouter()
    subir(GEMINI)
    subir(GEMINI, datos=img.jpeg(80, 60))
    ev = eventos(tmp_path)
    assert ev[0]["evidencia_id"] != ev[1]["evidencia_id"] and ev[1]["misma_imagen_ya_analizada"] is False


def test_aj004_la_evidencia_indicada_por_el_cliente_se_respeta(openrouter, tmp_path):
    openrouter()
    subir(GEMINI, evidencia_id="EVD-042")
    assert eventos(tmp_path)[0]["evidencia_id"] == "EVD-042"


# --- COR-001: reserva persistente --------------------------------------------------------------------------------


def test_cor001_si_no_se_puede_reservar_no_hay_llamada_y_el_error_es_controlado(openrouter, tmp_path, monkeypatch):
    from app.ai_agents.consumo import RegistroUso
    g = openrouter()
    monkeypatch.setattr(RegistroUso, "_agregar", lambda self, linea: (_ for _ in ()).throw(OSError("/ruta/secreta")))
    r = subir(GEMINI)
    assert r.status_code == 503 and r.json()["error"]["codigo"] == "proveedor_registro_no_confiable"
    assert r.headers["x-simulado"] == "false" and g.peticiones == []  # sin llamada y sin caer a Mock
    assert "/ruta/secreta" not in r.text and str(tmp_path) not in r.text and CLAVE not in r.text


def test_cor001_el_modo_mock_no_escribe_en_el_libro(tmp_path):
    assert subir("mock").status_code == 200
    assert not ARCHIVO_USO(tmp_path).exists()


def test_cor001_la_reserva_y_el_resultado_quedan_asociados(openrouter, tmp_path):
    openrouter()
    assert subir(GEMINI).status_code == 200
    ls = img.lineas_libro(ARCHIVO_USO(tmp_path))
    assert [x["tipo"] for x in ls] == ["reserva", "resultado"] and ls[0]["intento_id"] == ls[1]["intento_id"]


# --- COR-002: libro semánticamente inconsistente -----------------------------------------------------------------


def test_cor002_un_libro_contradictorio_devuelve_503_y_no_llama_al_proveedor(openrouter, tmp_path):
    g = openrouter()
    huerfano = {"tipo": "resultado", "intento_id": "a" * 32, "cotizacion_id": "OTRA-COT", "estado_terminal": "exitoso", "estado": "ok"}
    ARCHIVO_USO(tmp_path).write_text(json.dumps(huerfano) + "\n")
    antes = ARCHIVO_USO(tmp_path).read_bytes()
    r = subir(GEMINI)
    assert r.status_code == 503 and r.json()["error"]["codigo"] == "proveedor_registro_no_confiable"
    assert r.headers["x-simulado"] == "false" and g.peticiones == []
    assert ARCHIVO_USO(tmp_path).read_bytes() == antes and str(tmp_path) not in r.text
    assert subir(GEMINI).status_code == 503 and g.peticiones == []  # y sigue bloqueado


def test_cor002_el_modo_mock_no_depende_del_libro(tmp_path):
    ARCHIVO_USO(tmp_path).write_text("basura\n")
    assert subir("mock").status_code == 200
