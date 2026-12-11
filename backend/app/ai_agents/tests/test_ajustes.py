"""Ajustes finales de AI-004 (AJ-001…AJ-004): modelos, razonamiento, clasificación de contenedores, evidencia, atribución."""

import asyncio
import dataclasses
import json

import httpx
import imagenes_prueba as gen
import pytest

from app.ai_agents.agents import AgenteAnalisis
from app.ai_agents.clasificacion import ClaseContenedor, clasificar, pregunta_contenido_procede
from app.ai_agents.config import ConfigIA, ErrorConfiguracion
from app.ai_agents.consumo import RegistroUso
from app.ai_agents.controles import ControlesIA
from app.ai_agents.imagenes import procesar_imagen
from app.ai_agents.providers.mock import MockProvider
from app.ai_agents.providers.openrouter import OpenRouterProvider
from app.ai_agents.schemas.analisis import Deteccion, SolicitudAnalisis
from app.ai_agents.schemas.contrato import TipoAccion
from app.ai_agents.tools import FakeBackendTools

GEMINI, QWEN = "google/gemini-3.5-flash-lite", "qwen/qwen3.8-flash"
SALIDA = {"objetos": [{"nombre": "Sofá", "categoria": "sala", "cantidad": 1, "caja_cerrada": False,
                       "contenido_visible": "", "incertidumbre": ""}], "calidad": "ok", "motivo": "", "incertidumbres": []}
IMAGEN = procesar_imagen(gen.jpeg())


@pytest.fixture(autouse=True)
def _clave(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-v1-CLAVE-DE-PRUEBA-NO-REAL-0123456789abcdef")


# --- AJ-001: modelos por defecto ---------------------------------------------------------------------------------


def test_aj001_gemini_es_el_primario_y_qwen_la_revision_con_cascada_apagada():
    c = ConfigIA.desde_entorno()
    assert (c.modelo_primario, c.modelo_revision) == (GEMINI, QWEN)
    assert c.cascada_habilitada is False and c.proveedor == "mock" and c.real_habilitado is False
    assert set(c.modelos_autorizados) == {GEMINI, QWEN}  # la selección manual de ambos se conserva


def test_aj001_los_roles_se_pueden_invertir_por_entorno(monkeypatch):
    monkeypatch.setenv("AI_PRIMARY_MODEL", QWEN)
    monkeypatch.setenv("AI_REVIEW_MODEL", GEMINI)
    c = ConfigIA.desde_entorno()
    assert (c.modelo_primario, c.modelo_revision) == (QWEN, GEMINI)


# --- AJ-002: razonamiento por modelo -----------------------------------------------------------------------------


def _payload(modelo, cfg=None):
    return OpenRouterProvider(modelo, cfg or ConfigIA.desde_entorno(), ControlesIA(RegistroUso()), request_id="r") \
        .construir_payload(IMAGEN)


def test_aj002_gemini_usa_razonamiento_minimo_y_qwen_conserva_low():
    assert _payload(GEMINI)["reasoning"] == {"effort": "minimal"}
    assert _payload(QWEN)["reasoning"] == {"effort": "low"}


def test_aj002_qwen_experimental_se_configura_por_entorno(monkeypatch):
    monkeypatch.setenv("AI_REASONING_EFFORTS", f"{QWEN}=none")
    cfg = ConfigIA.desde_entorno()
    assert _payload(QWEN, cfg)["reasoning"] == {"effort": "none"}
    assert _payload(GEMINI, cfg)["reasoning"] == {"effort": "minimal"}  # el otro modelo no cambia


def test_aj002_omitir_no_envia_el_parametro_reasoning(monkeypatch):
    monkeypatch.setenv("AI_REASONING_EFFORTS", f"{QWEN}=omitir")
    assert "reasoning" not in _payload(QWEN, ConfigIA.desde_entorno())


def test_aj002_no_se_toca_max_tokens_ni_el_esquema_estricto(monkeypatch):
    monkeypatch.setenv("AI_REASONING_EFFORTS", f"{GEMINI}=none")
    p = _payload(GEMINI, ConfigIA.desde_entorno())
    assert p["max_tokens"] == 4000 and p["response_format"]["json_schema"]["strict"] is True
    assert p["provider"] == {"require_parameters": True, "allow_fallbacks": False}


@pytest.mark.parametrize("valor", ["x", f"{QWEN}", f"{QWEN}=extremo", "sin-barra=low", f"{QWEN}=low,roto"])
def test_aj002_esfuerzo_invalido_falla_cerrado(monkeypatch, valor):
    monkeypatch.setenv("AI_REASONING_EFFORTS", valor)
    with pytest.raises(ErrorConfiguracion):
        ConfigIA.desde_entorno()


# --- AJ-003: clasificación de contenedores y regresión ------------------------------------------------------------


@pytest.mark.parametrize("nombre,clase", [
    ("Torre de computadora", ClaseContenedor.EQUIPO_ELECTRONICO),
    ("Computadora de escritorio", ClaseContenedor.EQUIPO_ELECTRONICO),
    ("Televisor", ClaseContenedor.EQUIPO_ELECTRONICO),
    ("Monitor", ClaseContenedor.EQUIPO_ELECTRONICO),
    ("Archivador de cajones", ClaseContenedor.MUEBLE_CON_GAVETAS),
    ("Archivador metálico", ClaseContenedor.MUEBLE_CON_GAVETAS),
    ("Cómoda", ClaseContenedor.MUEBLE_CON_GAVETAS),
    ("Cajonera", ClaseContenedor.MUEBLE_CON_GAVETAS),
    ("Mesa de noche con cajón", ClaseContenedor.MUEBLE_CON_GAVETAS),
    ("Maleta", ClaseContenedor.OTRO_CONTENEDOR),
    ("Baúl de madera", ClaseContenedor.OTRO_CONTENEDOR),
    ("Caja de herramientas", ClaseContenedor.OTRO_CONTENEDOR),
    ("Caja fuerte", ClaseContenedor.OTRO_CONTENEDOR),
    ("Caja cerrada", ClaseContenedor.CAJA_MUDANZA),
    ("Cajas de cartón", ClaseContenedor.CAJA_MUDANZA),
    ("CAJA DE MUDANZA", ClaseContenedor.CAJA_MUDANZA),
    ("Caja plástica", ClaseContenedor.CAJA_MUDANZA),
    ("Sofá de tres plazas", ClaseContenedor.NO_CONTENEDOR),
])
def test_aj003_clasificacion_por_nombre(nombre, clase):
    assert clasificar(nombre) is clase
    assert pregunta_contenido_procede(nombre) is (clase is ClaseContenedor.CAJA_MUDANZA)


class _Proveedor:
    """Proveedor Mock cuyas detecciones se sustituyen: simula a un modelo que marca `cerrada` donde no debe."""

    def __init__(self, detecciones):
        self._d = detecciones

    def analizar(self, solicitud):
        base = MockProvider().analizar(solicitud)
        return base.model_copy(update={"detecciones": self._d})


def _acciones(*detecciones):
    sol = SolicitudAnalisis(cotizacion_id="COT-1", grupo_id="g1")
    return AgenteAnalisis(_Proveedor(list(detecciones)), FakeBackendTools()).analizar(sol).resultado


def test_aj003_regresion_torre_y_archivador_no_generan_confirmar_contenido():
    # Caso real de la primera prueba: Qwen marcó ambos como cerrados.
    r = _acciones(Deteccion(nombre="Torre de computadora", cantidad=1, cerrada=True),
                  Deteccion(nombre="Archivador de cajones", cantidad=1, cerrada=True))
    assert r.acciones_requeridas == []
    assert r.estado.value == "awaiting_confirmation"


def test_aj003_las_cajas_de_mudanza_siguen_preguntando_por_su_contenido():
    r = _acciones(Deteccion(nombre="Cajas de cartón", cantidad=4, cerrada=True),
                  Deteccion(nombre="Archivador de cajones", cantidad=1, cerrada=True),
                  Deteccion(nombre="Maleta", cantidad=2, cerrada=True))
    assert [(a.tipo, a.objeto_id) for a in r.acciones_requeridas] == [(TipoAccion.CONFIRMAR_CONTENIDO, "obj-001")]
    assert r.acciones_requeridas[0].bloquea_cotizacion and r.objetos[0].requiere_revision
    assert {a.objeto_id for a in r.acciones_requeridas} == {"obj-001"}  # ni el archivador ni la maleta tienen pregunta


def test_aj003_caja_cerrada_con_contenido_visible_no_pregunta():
    r = _acciones(Deteccion(nombre="Caja de cartón", cantidad=1, cerrada=True, contenido="libros"))
    assert r.acciones_requeridas == [] and r.objetos[0].contenido == "libros"


# --- AJ-004: cabeceras de atribución y evidencia ------------------------------------------------------------------


def _llamar(tmp_path, cfg=None, sol=None, modelo=GEMINI):
    cuerpos = []

    def guion(req):
        cuerpos.append(req)
        return httpx.Response(200, json={"id": "gen-1", "model": modelo, "provider": "X",
                                         "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(SALIDA)}}],
                                         "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15, "cost": 0.0001}})

    async def main():
        async with httpx.AsyncClient(transport=httpx.MockTransport(guion)) as c:
            return await OpenRouterProvider(modelo, cfg or ConfigIA.desde_entorno(),
                                            ControlesIA(RegistroUso(tmp_path / "u.jsonl")), request_id="lab-1", cliente=c) \
                .analizar_async(sol or SolicitudAnalisis(cotizacion_id="COT-1", grupo_id="g1", evidencia_id="ev-aaa"), IMAGEN)

    r = asyncio.run(main())
    ev = gen.resultados_libro(tmp_path / "u.jsonl")
    return r, cuerpos, ev


def test_aj004_cabeceras_de_atribucion_oficiales_sin_datos_del_proyecto(tmp_path):
    _, req, _ = _llamar(tmp_path)
    h = req[0].headers
    assert h["x-title"] == "Cotiza Carga AI Lab" and "http-referer" not in h  # sin URL concreta por defecto
    assert set(h) >= {"authorization", "x-title"} and not any("mail" in k or "user" in k for k in h if k != "user-agent")


def test_aj004_url_de_atribucion_solo_si_se_configura(tmp_path, monkeypatch):
    monkeypatch.setenv("AI_APP_URL", "https://lab.ejemplo.test")
    monkeypatch.setenv("AI_APP_TITLE", "Mi Lab")
    _, req, _ = _llamar(tmp_path, cfg=ConfigIA.desde_entorno())
    assert req[0].headers["http-referer"] == "https://lab.ejemplo.test" and req[0].headers["x-title"] == "Mi Lab"


@pytest.mark.parametrize("var,valor", [("AI_APP_URL", "http://inseguro.test"), ("AI_APP_URL", "no es url"),
                                       ("AI_APP_TITLE", "x" * 81)])
def test_aj004_atribucion_invalida_falla_cerrado(monkeypatch, var, valor):
    monkeypatch.setenv(var, valor)
    with pytest.raises(ErrorConfiguracion):
        ConfigIA.desde_entorno()


def test_aj004_el_evento_lleva_evidencia_razonamiento_y_primera_vez(tmp_path):
    r, _, ev = _llamar(tmp_path)
    assert ev[0]["evidencia_id"] == "ev-aaa" and ev[0]["misma_imagen_ya_analizada"] is False
    assert ev[0]["razonamiento_solicitado"] == "minimal"
    assert r.consumo.evidencia_id == "ev-aaa" and r.consumo.misma_imagen_ya_analizada is False


def test_aj004_segunda_llamada_a_la_misma_imagen_es_revision_y_otra_foto_no(tmp_path):
    _llamar(tmp_path)
    _, _, ev = _llamar(tmp_path, modelo=QWEN, sol=SolicitudAnalisis(cotizacion_id="COT-1", grupo_id="g1", evidencia_id="ev-aaa", rol="revision"))
    assert ev[1]["misma_imagen_ya_analizada"] is True and ev[1]["rol"] == "revision"
    _, _, ev = _llamar(tmp_path, sol=SolicitudAnalisis(cotizacion_id="COT-1", grupo_id="g1", evidencia_id="ev-bbb"))
    assert ev[2]["misma_imagen_ya_analizada"] is False and ev[2]["evidencia_id"] == "ev-bbb"
    _, _, ev = _llamar(tmp_path, sol=SolicitudAnalisis(cotizacion_id="COT-2", grupo_id="g1", evidencia_id="ev-aaa"))
    assert ev[3]["misma_imagen_ya_analizada"] is False  # misma evidencia pero OTRA cotización


def test_aj004_el_evento_no_guarda_imagenes_ni_credenciales(tmp_path):
    _llamar(tmp_path)
    texto = (tmp_path / "u.jsonl").read_text()
    assert "sk-or" not in texto and "base64" not in texto and "Bearer" not in texto
