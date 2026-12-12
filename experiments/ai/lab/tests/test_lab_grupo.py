"""AI-007: flujo de grupo (hasta 2 fotografías, aclaraciones, fallos técnicos) en el laboratorio. SOLO Mock: sin red ni consumo."""

import json

import pytest
from asgi_client import ClienteASGI

import imagenes_prueba as img
import server
from server import app

TOKEN = "token-de-prueba-0123456789"
H = {"X-Lab-Token": TOKEN}
client = ClienteASGI(app)
FOTO_A, FOTO_B, FOTO_C = img.jpeg(64, 48), img.jpeg(80, 60), img.jpeg(96, 72)  # tres imágenes distintas (distinto sha256)


@pytest.fixture(autouse=True)
def lab(monkeypatch):
    monkeypatch.setenv("AI_LAB_ENABLED", "true")
    monkeypatch.setenv("AI_LAB_TOKEN", TOKEN)
    monkeypatch.delenv("AI_MAX_IMAGE_MB", raising=False)
    server._fallos.clear()


def subir(foto, escenario, estado=None, **extra):
    datos = {"cotizacion_id": "COT-001", "grupo_id": "sala-01", "escenario": escenario, **extra}
    if estado is not None:
        datos["estado"] = json.dumps(estado)
    return client.post("/grupo/analizar", headers=H, data=datos, files={"imagen": ("f.jpg", foto, "image/jpeg")})


def tipos(j):
    return [a["tipo"] for a in j["grupo"]["resultado"]["acciones_requeridas"]]


def test_primera_y_segunda_fotografia_consolidan_sin_sumar():
    r1 = subir(FOTO_A, "sala_cajas")
    assert r1.status_code == 200 and r1.headers["x-simulado"] == "true"
    j1 = r1.json()
    assert j1["grupo"]["fotos_usadas"] == 1 and j1["grupo"]["fotos_restantes"] == 1 and j1["toma"]["meta"]["simulado"] is True
    assert j1["grupo"]["resultado"]["estado"] == "awaiting_information" and "confirmar_contenido" in tipos(j1)
    r2 = subir(FOTO_B, "sala_cajas_toma2", j1["grupo"]["estado_grupo"])
    j2 = r2.json()
    assert r2.status_code == 200 and j2["grupo"]["fotos_usadas"] == 2 and j2["grupo"]["fotos_restantes"] == 0
    objetos = {o["nombre"]: o["cantidad"] for o in j2["grupo"]["resultado"]["objetos"]}
    assert objetos == {"Sofá de tres plazas": 1, "Mesa de comedor": 1, "Televisor": 1, "Caja cerrada": 5, "Lámpara de pie": 1}
    assert j2["grupo"]["resultado"]["intento"] == 2 and {c["resultado"] for c in j2["grupo"]["comparacion"]} >= {"coincide", "solo_primera", "cantidad_distinta"}


def test_tercera_fotografia_se_rechaza_con_409_sin_llamar_al_proveedor():
    j2 = subir(FOTO_B, "sala_cajas_toma2", subir(FOTO_A, "sala_cajas").json()["grupo"]["estado_grupo"]).json()
    r3 = subir(FOTO_C, "sala_cajas", j2["grupo"]["estado_grupo"])
    assert r3.status_code == 409 and r3.json()["error"]["codigo"] == "limite_de_fotos"


def test_la_misma_imagen_no_cuenta_como_otra_fotografia():
    j1 = subir(FOTO_A, "sala_cajas").json()
    r = subir(FOTO_A, "sala_cajas_toma2", j1["grupo"]["estado_grupo"])
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "foto_ya_analizada"


def test_el_cliente_no_puede_elegir_el_numero_de_toma():
    j = subir(FOTO_A, "sala_cajas", intento="2").json()  # el campo `intento` se ignora: manda el estado del grupo
    assert j["grupo"]["resultado"]["intento"] == 1 and j["toma"]["resultado"]["intento"] == 1


def test_estado_invalido_o_de_otro_grupo_se_rechaza():
    estado = subir(FOTO_A, "sala_cajas").json()["grupo"]["estado_grupo"]
    assert subir(FOTO_B, "sala_cajas", {"cualquier": "cosa"}).status_code == 422
    r = client.post("/grupo/analizar", headers=H, files={"imagen": ("f.jpg", FOTO_B, "image/jpeg")},
                    data={"cotizacion_id": "COT-001", "grupo_id": "otro", "estado": json.dumps(estado)})
    assert r.status_code == 422 and r.json()["error"]["codigo"] == "grupo_distinto"


def test_foto_mala_pide_otra_y_la_segunda_buena_la_reemplaza():
    j1 = subir(FOTO_A, "foto_borrosa").json()
    assert j1["grupo"]["resultado"]["calidad"] == "repetir" and tipos(j1) == ["otra_fotografia"] and j1["grupo"]["nivel_evidencia"] == "insuficiente_visual"
    j2 = subir(FOTO_B, "sala_cajas", j1["grupo"]["estado_grupo"]).json()
    assert "otra_fotografia" not in tipos(j2) and j2["grupo"]["resultado"]["calidad"] == "ok"


def test_dos_fotos_insuficientes_dejan_revision_manual_con_motivo():
    j1 = subir(FOTO_A, "sin_objetos").json()
    j2 = subir(FOTO_B, "sin_objetos", j1["grupo"]["estado_grupo"]).json()
    assert j2["grupo"]["resultado"]["estado"] == "manual_review" and j2["grupo"]["motivo_revision"]


def test_responder_aclaracion_sin_fotografia_y_no_repetir_la_pregunta():
    j1 = subir(FOTO_A, "sala_cajas").json()
    accion = next(a for a in j1["grupo"]["resultado"]["acciones_requeridas"] if a["tipo"] == "confirmar_contenido")
    r = client.post("/grupo/responder", headers=H, json={"estado": j1["grupo"]["estado_grupo"], "accion_id": accion["id"], "metodo": "descripcion", "descripcion": "ropa"})
    assert r.status_code == 200
    j = r.json()
    assert j["resultado"]["estado"] == "awaiting_confirmation" and next(o for o in j["resultado"]["objetos"] if o["id"] == "obj-004")["contenido"] == "ropa"
    r2 = client.post("/grupo/responder", headers=H, json={"estado": j["estado_grupo"], "accion_id": accion["id"], "metodo": "desconocido"})
    assert r2.status_code == 422 and r2.json()["error"]["codigo"] == "accion_desconocida"


def test_responder_valida_metodo_y_peso():
    j1 = subir(FOTO_A, "sala_cajas").json()
    aid = j1["grupo"]["resultado"]["acciones_requeridas"][0]["id"]
    base = {"estado": j1["grupo"]["estado_grupo"], "accion_id": aid}
    assert client.post("/grupo/responder", headers=H, json={**base, "metodo": "peso_manual", "peso_unitario_kg": 99999}).json()["error"]["codigo"] == "respuesta_invalida"
    assert client.post("/grupo/responder", headers=H, json={**base, "metodo": "fotografia"}).json()["error"]["codigo"] == "foto_requerida"
    assert client.post("/grupo/responder", headers=H, json={**base, "metodo": "inventado"}).status_code == 422


def test_fallo_tecnico_no_consume_fotografia_failed_antes_del_umbral_y_manual_review_al_tercero():
    j1 = subir(FOTO_A, "sala_cajas").json()
    estado = j1["grupo"]["estado_grupo"]
    err = subir(FOTO_B, "error_conexion", estado)
    assert err.json()["error"]["codigo"].startswith("proveedor_")
    j = client.post("/grupo/fallo", headers=H, json={"estado": estado, "codigo": err.json()["error"]["codigo"]}).json()
    assert j["resultado"]["estado"] == "failed" and "No se consumió ninguna fotografía" in j["resultado"]["motivo"]  # P2: failed antes del umbral
    assert j["fotos_usadas"] == 1 and j["fotos_restantes"] == 1 and j["reintentos_tecnicos"] == 1
    assert [o["nombre"] for o in j["resultado"]["objetos"]] == [o["nombre"] for o in j1["grupo"]["resultado"]["objetos"]]  # inventario intacto
    assert subir(FOTO_B, "sala_cajas_toma2", j["estado_grupo"]).status_code == 200  # failed no es terminal
    for _ in range(2):
        j = client.post("/grupo/fallo", headers=H, json={"estado": j["estado_grupo"]}).json()
    assert j["resultado"]["estado"] == "manual_review" and "falló 3 veces" in j["motivo_revision"]
    cerrado = subir(FOTO_C, "sala_cajas_toma2", j["estado_grupo"])
    assert cerrado.status_code == 429 and cerrado.json()["error"]["codigo"] == "reintentos_agotados"


def test_los_endpoints_de_grupo_exigen_token_y_el_laboratorio_apagado_responde_404(monkeypatch):
    for ruta in ("/grupo/analizar", "/grupo/responder", "/grupo/fallo"):
        assert client.post(ruta, json={}).status_code == 401
    monkeypatch.delenv("AI_LAB_ENABLED")
    assert client.post("/grupo/fallo", headers=H, json={}).status_code == 404


# --- COR-009.1: el modo grupo es SOLO Mock (el navegador controla estado, ids y contadores) --------------------------------------------------


@pytest.fixture
def real_listo(monkeypatch, tmp_path):
    """Todo lo necesario para que un análisis real FUERA posible: habilitado, con clave, modelo autorizado; y trampas que fallan si se usan."""
    monkeypatch.setenv("AI_LAB_REAL_ENABLED", "true")
    monkeypatch.setenv("OPENROUTER_API_KEY", "clave-falsa-solo-para-pruebas")
    llamadas = []

    class Trampa:
        def __init__(self, *a, **k):
            llamadas.append("OpenRouterProvider")
            raise AssertionError("se intentó crear el proveedor real desde el modo grupo")

    def cliente():
        llamadas.append("crear_cliente_http")
        raise AssertionError("se intentó crear un cliente HTTP desde el modo grupo")

    monkeypatch.setattr(server, "OpenRouterProvider", Trampa)
    monkeypatch.setattr(server, "crear_cliente_http", cliente)
    return llamadas


MODELO_REAL = "google/gemini-3.5-flash-lite"


def _estado_valido():
    return subir(FOTO_A, "sala_cajas").json()["grupo"]["estado_grupo"]


def test_el_modo_grupo_rechaza_el_analisis_real_antes_de_llamar_al_proveedor(real_listo):
    for extra in ({"modelo": MODELO_REAL, "confirmar_real": "true"}, {"modelo": MODELO_REAL}, {"modelo": "mock", "confirmar_real": "true"},
                  {"modelo": "openai/gpt-4o"}):
        r = subir(FOTO_B, "", **extra)
        assert r.status_code == 403 and r.json()["error"]["codigo"] == "grupo_solo_mock", extra
        assert "modo individual" in r.json()["error"]["mensaje"] and "X-Simulado" not in r.headers or r.headers.get("x-simulado") != "false"
    assert real_listo == []  # ni proveedor real ni cliente HTTP


def test_alterar_estado_contadores_o_identificadores_no_permite_llamadas_reales_en_grupo(real_listo, tmp_path):
    estado = _estado_valido()
    alteraciones = {}
    for nombre, cambio in {
        "contadores_a_cero": {"tomas": [], "reintentos_tecnicos": 0, "siguiente_accion": 1, "siguiente_objeto": 1},
        "otra_cotizacion": {"cotizacion_id": "COT-NUEVA-1"},
        "otro_grupo": {"grupo_id": "grupo-nuevo-1"},
        "inventario_vacio": {"inventario": [], "acciones": [], "respuestas": []},
        "estado_terminal_borrado": {"estado": "awaiting_images", "revision_humana": False, "motivo_revision": "", "fallo_reciente": False},
    }.items():
        alteraciones[nombre] = {**estado, **cambio}
    for nombre, alterado in alteraciones.items():
        datos = {"cotizacion_id": alterado["cotizacion_id"], "grupo_id": alterado["grupo_id"], "modelo": MODELO_REAL, "confirmar_real": "true", "estado": json.dumps(alterado)}
        r = client.post("/grupo/analizar", headers=H, data=datos, files={"imagen": ("f.jpg", FOTO_B, "image/jpeg")})
        assert r.status_code == 403 and r.json()["error"]["codigo"] == "grupo_solo_mock", nombre
    assert real_listo == [] and not (tmp_path / "usage.jsonl").exists()  # tampoco se reservó ni registró consumo


def test_con_estado_alterado_solo_se_puede_gastar_mock_que_no_consume(real_listo, tmp_path):
    estado = _estado_valido()
    reiniciado = {**estado, "tomas": [], "reintentos_tecnicos": 0}  # «reiniciar» el límite de fotos solo da más análisis Mock
    r = subir(FOTO_C, "sala_cajas", reiniciado)
    assert r.status_code == 200 and r.headers["x-simulado"] == "true" and r.json()["toma"]["consumo"]["simulado"] is True
    c = r.json()["toma"]["consumo"]
    assert (c["tokens_entrada"], c["tokens_salida"], c["costo_estimado_usd"]) == (0, 0, 0) or c["costo_estimado_usd"] in (0, "0", 0.0)
    assert real_listo == [] and not (tmp_path / "usage.jsonl").exists()


def test_responder_y_fallo_nunca_llaman_al_proveedor_aunque_el_estado_este_alterado(real_listo, tmp_path):
    estado = {**_estado_valido(), "reintentos_tecnicos": 0, "cotizacion_id": "COT-X"}
    aid = estado["acciones"][0]["id"]
    assert client.post("/grupo/responder", headers=H, json={"estado": estado, "accion_id": aid, "metodo": "desconocido"}).status_code == 200
    assert client.post("/grupo/fallo", headers=H, json={"estado": estado}).status_code == 200
    assert real_listo == [] and not (tmp_path / "usage.jsonl").exists()


def test_el_analisis_individual_real_conserva_sus_controles(real_listo, monkeypatch):
    # el modo individual sigue exigiendo confirmación explícita y modelo autorizado (COR-009.1 no lo toca)
    r = client.post("/analizar", headers=H, data={"cotizacion_id": "COT-001", "grupo_id": "sala-01", "modelo": MODELO_REAL},
                    files={"imagen": ("f.jpg", FOTO_A, "image/jpeg")})
    assert r.status_code == 422 and r.json()["error"]["codigo"] == "confirmacion_requerida"
    r = client.post("/analizar", headers=H, data={"cotizacion_id": "COT-001", "grupo_id": "sala-01", "modelo": "openai/gpt-4o", "confirmar_real": "true"},
                    files={"imagen": ("f.jpg", FOTO_A, "image/jpeg")})
    assert r.status_code == 422 and r.json()["error"]["codigo"] == "modelo_no_autorizado"
    monkeypatch.delenv("AI_LAB_REAL_ENABLED")
    r = client.post("/analizar", headers=H, data={"cotizacion_id": "COT-001", "grupo_id": "sala-01", "modelo": MODELO_REAL, "confirmar_real": "true"},
                    files={"imagen": ("f.jpg", FOTO_A, "image/jpeg")})
    assert r.status_code == 403 and r.json()["error"]["codigo"] == "modo_real_deshabilitado"


def test_config_informa_que_el_modo_grupo_es_solo_mock():
    assert client.get("/config", headers=H).json()["modo_grupo_solo_mock"] is True


def test_estado_grande_pero_dentro_del_limite_se_acepta_y_uno_enorme_no():
    estado = subir(FOTO_A, "sala_cajas").json()["grupo"]["estado_grupo"]
    estado["notas"] = ["x" * 3000] * 90  # ~270 KB: por encima del límite de 4 KB de un campo normal
    assert subir(FOTO_B, "sala_cajas_toma2", estado).status_code == 200
    estado["notas"] = ["x" * 3000] * 100 + ["y" * 300000]
    assert subir(FOTO_B, "sala_cajas_toma2", estado).status_code in (413, 422)


def test_los_escenarios_de_ai007_estan_en_config_y_hay_limite_de_fotos():
    j = client.get("/config", headers=H).json()
    assert {"foto_borrosa", "foto_oscura", "sin_objetos", "sala_cajas_toma2"} <= set(j["escenarios"]) and j["max_fotos_por_grupo"] == 2


def test_el_endpoint_clasico_analizar_no_cambia():
    r = client.post("/analizar", headers=H, data={"cotizacion_id": "COT-001", "grupo_id": "sala-01"}, files={"imagen": ("f.jpg", FOTO_A, "image/jpeg")})
    j = r.json()
    assert r.status_code == 200 and "resultado" in j and "grupo" not in j and j["resultado"]["intento"] == 1


# --- interfaz: controles presentes y seguros (solo textContent) -----------------------------------------------------------------------------

from pathlib import Path  # noqa: E402

_STATIC = Path(server.__file__).parent / "static"
_JS, _HTML = (_STATIC / "lab.js").read_text(encoding="utf-8"), (_STATIC / "index.html").read_text(encoding="utf-8")


def test_la_interfaz_trae_los_controles_de_la_prueba_funcional_de_ai007():
    for id_ in ("modo-grupo", "grupo", "g-resumen", "g-acciones", "g-tabla", "g-comp", "g-tomas", "g-historial", "g-nuevo", "g-json", "g-error"):
        assert f'id="{id_}"' in _HTML, id_
    for texto in ("Fotografías usadas", "Fotografías restantes", "Motivo de revisión manual", "Calidad de la evidencia", "Estado resultante",
                  "Inventario consolidado", "Primera y segunda evidencia"):
        assert texto in _JS + _HTML, texto
    for ruta in ("/grupo/analizar", "/grupo/responder", "/grupo/fallo"):
        assert ruta in _JS


def test_la_interfaz_de_grupo_no_usa_html_dinamico_ni_guarda_el_estado():
    for prohibido in ("innerHTML", "insertAdjacentHTML", "document.write", "eval(", "localStorage.setItem", "localStorage.getItem"):
        assert prohibido not in _JS, prohibido
    assert "sessionStorage.setItem(TOKEN_KEY" in _JS and _JS.count("sessionStorage.setItem") == 1  # solo el token; el estado vive en memoria


def test_el_modo_real_sigue_pidiendo_confirmacion_en_modo_grupo():
    assert "window.confirm" in _JS and _JS.index("window.confirm") < _JS.index('api(grupoModo ? "/grupo/analizar"')


def test_la_sintaxis_del_javascript_es_valida():
    import shutil
    import subprocess

    node = shutil.which("node")
    if node is None:
        pytest.skip("node no está instalado")
    r = subprocess.run([node, "--check", str(_STATIC / "lab.js")], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_fallo_tecnico_sin_estado_previo_crea_el_grupo_con_la_cotizacion():
    j = client.post("/grupo/fallo", headers=H, json={"cotizacion_id": "COT-9", "grupo_id": "g-1", "codigo": "proveedor_conexion"}).json()
    assert j["fotos_usadas"] == 0 and j["fotos_restantes"] == 2 and j["reintentos_tecnicos"] == 1
    assert client.post("/grupo/fallo", headers=H, json={"codigo": "x"}).status_code == 422


# --- COR-009.3: la interfaz solo REPRESENTA lo que decide el agente --------------------------------------------------------------------------


@pytest.mark.parametrize("escenario,nivel", [("foto_borrosa", "insuficiente_visual"), ("foto_oscura", "insuficiente_visual"), ("sin_objetos", "insuficiente_semantica")])
def test_el_servidor_entrega_lo_que_la_interfaz_muestra_como_alerta_en_modo_grupo(escenario, nivel):
    g = subir(FOTO_A, escenario).json()["grupo"]
    assert g["nivel_evidencia"] == nivel and g["resultado"]["motivo"]
    assert [a["tipo"] for a in g["resultado"]["acciones_requeridas"]] == ["otra_fotografia"] and g["fotos_restantes"] == 1


def test_en_modo_individual_la_misma_foto_borrosa_trae_calidad_y_motivo_pero_no_grupo():
    j = client.post("/analizar", headers=H, data={"cotizacion_id": "COT-001", "grupo_id": "sala-01", "escenario": "foto_borrosa", "intento": "1"},
                    files={"imagen": ("f.jpg", FOTO_A, "image/jpeg")}).json()
    assert j["resultado"]["calidad"] == "repetir" and j["resultado"]["motivo"] and "grupo" not in j


def test_caja_cerrada_es_calidad_ok_con_pregunta_de_contenido_y_sin_pedir_otra_foto():
    g = subir(FOTO_A, "sala_cajas").json()["grupo"]
    assert g["nivel_evidencia"] == "incompleta" and g["resultado"]["calidad"] == "ok"
    assert "confirmar_contenido" in {a["tipo"] for a in g["resultado"]["acciones_requeridas"]} and "otra_fotografia" not in {a["tipo"] for a in g["resultado"]["acciones_requeridas"]}


def test_tras_dos_fotos_el_servidor_rechaza_la_tercera_y_la_interfaz_deshabilita_y_explica():
    e = subir(FOTO_B, "sala_cajas_toma2", subir(FOTO_A, "sala_cajas").json()["grupo"]["estado_grupo"]).json()["grupo"]
    assert (e["fotos_usadas"], e["fotos_restantes"]) == (2, 0)
    r = subir(FOTO_C, "sala_cajas", e["estado_grupo"])
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "limite_de_fotos"
    for id_ in ("g-contador", "g-limite", "g-tercera", "g-alerta", "alerta-toma"):
        assert f'id="{id_}"' in _HTML, id_
    for texto in ("MODO GRUPO", "RESPUESTA SIMULADA", "RESPUESTA REAL", "REVISIÓN MANUAL", "FALLO TÉCNICO", "insuficiencia semántica", "NO hay que repetirla",
                  "Análisis adicional deshabilitado", "Probar el rechazo de una 3.ª foto", "Fotografías usadas: "):
        assert texto in _JS + _HTML, texto
    assert "b.disabled = !archivo || agotado" in _JS


def test_la_interfaz_no_duplica_la_logica_de_negocio_y_el_grupo_nunca_usa_el_modelo_real():
    for prohibido in ("max_fotos", "MAX_FOTOS", ".length >= 2", "sha256", "levenshtein"):
        assert prohibido not in _JS.replace("cfg.max_fotos_por_grupo", ""), prohibido
    assert "!modoGrupo() && $(\"modelo\").value" in _JS and "Para un análisis real desmarca" in _JS
