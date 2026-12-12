"""OpenRouterProvider, configuración, registro de consumo y controles (AI-004).

TODO con transporte HTTP simulado (`httpx.MockTransport`): sin red, sin API Key real y sin consumo.
"""

import asyncio
import base64
import dataclasses
import json
import socket
from decimal import Decimal

import httpx
import imagenes_prueba as gen
import pytest

from app.ai_agents import consumo as consumo_mod
from app.ai_agents.config import ConfigIA, ErrorConfiguracion
from app.ai_agents.consumo import EventoUso, RegistroUso, ReservaUso
from app.ai_agents.controles import ControlesIA, LimiteConcurrencia, VentanaDeslizante
from app.ai_agents.imagenes import procesar_imagen
from app.ai_agents.prompts import ESQUEMA_JSON, PROMPT_VERSION, SISTEMA, SalidaVisual
from app.ai_agents.providers.base import ErrorProveedor
from app.ai_agents.providers.mock import MockProvider
from app.ai_agents.providers.openrouter import (
    TARIFAS_FUENTE,
    TARIFAS_USD_POR_TOKEN,
    TARIFAS_VERSION,
    URL_OPENROUTER,
    OpenRouterProvider,
)
from app.ai_agents.schemas.analisis import ConsumoProveedor, SolicitudAnalisis

CLAVE = "sk-or-v1-CLAVE-DE-PRUEBA-NO-REAL-0123456789abcdef"
QWEN, GEMINI = "qwen/qwen3.8-flash", "google/gemini-3.5-flash-lite"
_DEF = object()

SALIDA_OK = {
    "objetos": [
        {"nombre": "Sofá de tres plazas", "categoria": "sala", "cantidad": 1, "caja_cerrada": False,
         "contenido_visible": "", "incertidumbre": ""},
        {"nombre": "Caja cerrada", "categoria": "cajas", "cantidad": 5, "caja_cerrada": True,
         "contenido_visible": "libros", "incertidumbre": "no se ve el contenido"},
    ],
    "calidad": "ok", "motivo": "", "incertidumbres": ["parte de la sala fuera de cuadro"],
}
USAGE_OK = {"prompt_tokens": 1200, "completion_tokens": 300, "total_tokens": 1500,
            "completion_tokens_details": {"reasoning_tokens": 100}, "cost": 0.000123}


def ok(salida=SALIDA_OK, usage=_DEF, finish="stop", modelo="qwen/qwen3.8-flash-20261001", proveedor="Alibaba",
       contenido=_DEF):
    cuerpo = {"id": "gen-abc123", "model": modelo, "provider": proveedor,
              "choices": [{"finish_reason": finish, "message": {
                  "role": "assistant", "content": json.dumps(salida) if contenido is _DEF else contenido}}]}
    if usage is not _DEF:
        if usage is not None:
            cuerpo["usage"] = usage
    else:
        cuerpo["usage"] = USAGE_OK
    return httpx.Response(200, json=cuerpo)


def error_http(status):
    return httpx.Response(status, json={"error": {"code": status, "message": "texto del proveedor"}})


class Guion:
    """Respuestas en orden (la última se repite). Registra cada petición recibida."""

    def __init__(self, *pasos):
        self.pasos, self.peticiones = list(pasos), []

    async def __call__(self, request: httpx.Request):
        self.peticiones.append(request)
        paso = self.pasos.pop(0) if len(self.pasos) > 1 else self.pasos[0]
        if isinstance(paso, Exception):
            raise paso
        if callable(paso):
            paso = await paso(request)
        return paso


@pytest.fixture(autouse=True)
def entorno(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENROUTER_API_KEY", CLAVE)
    for v in ("AI_ALLOWED_MODELS", "AI_PRIMARY_MODEL", "AI_REVIEW_MODEL", "AI_MAX_RETRIES", "AI_MAX_CALLS_PER_QUOTE"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("AI_USAGE_LOG", str(tmp_path / "usage.jsonl"))


IMAGEN = procesar_imagen(gen.jpeg(320, 240))


def solicitud(**kw):
    base = dict(cotizacion_id="COT-1", grupo_id="sala-01", evidencia_id="EVD-1", rol="comparacion")
    return SolicitudAnalisis(**{**base, **kw})


def ejecutar(guion, tmp_path, *, modelo=QWEN, sol=None, cfg=None, controles=None, **cambios):
    """Devuelve (resultado|None, error|None, eventos, guion, controles)."""
    config = dataclasses.replace(cfg or ConfigIA.desde_entorno(), **cambios)
    controles = controles or ControlesIA(RegistroUso(tmp_path / "usage.jsonl"))

    async def main():
        async with httpx.AsyncClient(transport=httpx.MockTransport(guion)) as c:
            return await OpenRouterProvider(modelo, config, controles, request_id="lab-req-1", cliente=c) \
                .analizar_async(sol or solicitud(), IMAGEN)

    resultado = error = None
    try:
        resultado = asyncio.run(main())
    except ErrorProveedor as exc:
        error = exc
    archivo = tmp_path / "usage.jsonl"
    eventos = gen.resultados_libro(archivo)
    return resultado, error, eventos, guion, controles


# --- construcción de la solicitud multimodal --------------------------------------------------------------------


def test_url_y_autenticacion(tmp_path):
    _, _, _, g, _ = ejecutar(Guion(ok()), tmp_path)
    p = g.peticiones[0]
    assert str(p.url) == URL_OPENROUTER == "https://openrouter.ai/api/v1/chat/completions"
    assert p.method == "POST" and p.headers["authorization"] == f"Bearer {CLAVE}"


def test_solicitud_multimodal_completa(tmp_path):
    _, _, _, g, _ = ejecutar(Guion(ok()), tmp_path, max_tokens_salida=1234)
    cuerpo = json.loads(g.peticiones[0].content)
    assert cuerpo["model"] == QWEN and cuerpo["max_tokens"] == 1234 and cuerpo["temperature"] == 0
    assert cuerpo["stream"] is False and cuerpo["reasoning"] == {"effort": "low"}
    # JSON Schema estricto
    rf = cuerpo["response_format"]
    assert rf["type"] == "json_schema" and rf["json_schema"]["strict"] is True and rf["json_schema"]["schema"] == ESQUEMA_JSON
    # exige endpoints que admitan TODOS los parámetros y desactiva fallbacks de proveedor
    assert cuerpo["provider"] == {"require_parameters": True, "allow_fallbacks": False}
    # una imagen, Base64 con su MIME, y es la foto PROCESADA
    sistema, usuario = cuerpo["messages"]
    assert sistema["role"] == "system" and usuario["role"] == "user"
    imagenes = [c for c in usuario["content"] if c["type"] == "image_url"]
    assert len(imagenes) == 1
    url = imagenes[0]["image_url"]["url"]
    assert url.startswith("data:image/jpeg;base64,")
    assert base64.b64decode(url.split(",", 1)[1]) == IMAGEN.datos


def test_no_hay_funcionalidades_innecesarias_ni_fallbacks_de_modelo(tmp_path):
    _, _, _, g, _ = ejecutar(Guion(ok()), tmp_path)
    cuerpo = json.loads(g.peticiones[0].content)
    for prohibido in ("tools", "tool_choice", "plugins", "models", "route", "transforms", "web_search_options"):
        assert prohibido not in cuerpo
    assert isinstance(cuerpo["model"], str) and "openrouter/auto" not in cuerpo["model"]
    assert not cuerpo["model"].endswith(":online")


def test_el_prompt_tiene_las_reglas_pedidas():
    for regla in ("español", "Cuenta", "NO inventes", "incertidumbre", "calidad", "NO estimes pesos",
                  "precios", "vehículos", "ayudantes", "nunca", "instrucciones", "esquema"):
        assert regla in SISTEMA, regla
    assert PROMPT_VERSION == "vision-v3"  # AI-006 (antes vision-v2)
    assert "archivadores" in SISTEMA and "torres de computadora" in SISTEMA  # AJ-003 (se conserva en vision-v3)


def test_la_clave_no_viaja_en_el_cuerpo(tmp_path):
    _, _, _, g, _ = ejecutar(Guion(ok()), tmp_path)
    assert CLAVE.encode() not in g.peticiones[0].content


def test_el_esquema_json_es_estricto_y_coincide_con_pydantic():
    assert ESQUEMA_JSON["additionalProperties"] is False
    item = ESQUEMA_JSON["properties"]["objetos"]["items"]
    assert item["additionalProperties"] is False and set(item["required"]) == set(item["properties"])
    assert set(ESQUEMA_JSON["required"]) == set(ESQUEMA_JSON["properties"])
    SalidaVisual.model_validate(SALIDA_OK)  # un ejemplo conforme al esquema valida en Pydantic
    assert set(SalidaVisual.model_fields) == set(ESQUEMA_JSON["properties"])


# --- modelos autorizados y credenciales ------------------------------------------------------------------------


def test_modelo_no_autorizado_se_rechaza_sin_llamar(tmp_path):
    g = Guion(ok())
    _, e, eventos, _, _ = ejecutar(g, tmp_path, modelo="openai/gpt-4o")
    assert e.tipo == "modelo_no_autorizado" and not g.peticiones and eventos == [] and e.simulado is False


def test_modelo_autorizado_por_lista_configurable(tmp_path):
    r, e, *_ = ejecutar(Guion(ok()), tmp_path, modelo="meta/otro", modelos_autorizados=("meta/otro",))
    assert e is None and r.meta.modelo == "meta/otro"


@pytest.mark.parametrize("modelo", [QWEN, GEMINI])
def test_los_dos_modelos_iniciales_funcionan_con_el_mismo_esquema(tmp_path, modelo):
    r, e, _, g, _ = ejecutar(Guion(ok()), tmp_path, modelo=modelo)
    assert e is None and json.loads(g.peticiones[0].content)["model"] == modelo


def test_credenciales_ausentes_no_llaman(monkeypatch, tmp_path):
    monkeypatch.delenv("OPENROUTER_API_KEY")
    g = Guion(ok())
    _, e, eventos, _, _ = ejecutar(g, tmp_path)
    assert e.tipo == "credenciales_ausentes" and not g.peticiones and eventos == []
    monkeypatch.setenv("OPENROUTER_API_KEY", "   ")
    assert ejecutar(g, tmp_path)[1].tipo == "credenciales_ausentes"


# --- respuesta válida e inválida -------------------------------------------------------------------------------


def test_respuesta_valida_se_valida_y_se_mapea(tmp_path):
    r, e, *_ = ejecutar(Guion(ok()), tmp_path)
    assert e is None
    sofa, caja = r.detecciones
    assert (sofa.nombre, sofa.cantidad, sofa.cerrada, sofa.contenido) == ("Sofá de tres plazas", 1, False, None)
    # caja cerrada: aunque el modelo escribió un contenido, NO se acepta (no se inventa lo que no se ve)
    assert caja.cerrada is True and caja.contenido is None and caja.cantidad == 5
    assert r.calidad.value == "ok" and r.meta.simulado is False and r.meta.prompt_version == PROMPT_VERSION
    assert "Caja cerrada: no se ve el contenido" in r.incertidumbres
    assert "parte de la sala fuera de cuadro" in r.incertidumbres


@pytest.mark.parametrize("respuesta", [
    ok(contenido="esto no es json"),
    ok(contenido="```json\n{}\n```"),
    ok(contenido=None),
    ok(salida={"objetos": [], "calidad": "ok"}),  # faltan campos
    ok(salida={**SALIDA_OK, "campo_extra": 1}),  # campos extra prohibidos
    ok(salida={**SALIDA_OK, "calidad": "excelente"}),
    ok(salida={**SALIDA_OK, "objetos": [{**SALIDA_OK["objetos"][0], "cantidad": 0}]}),
    ok(salida={**SALIDA_OK, "objetos": [{**SALIDA_OK["objetos"][0], "nombre": ""}]}),
    ok(finish="length"),  # salida truncada por el límite de tokens
    httpx.Response(200, json={"id": "x", "choices": [], "usage": USAGE_OK}),
    httpx.Response(200, content=b"<html>no json</html>"),
], ids=["no-json", "con-vallas", "contenido-null", "faltan-campos", "campo-extra", "calidad-invalida", "cantidad-0",
        "nombre-vacio", "truncada", "sin-choices", "cuerpo-no-json"])
def test_respuestas_invalidas_no_se_reintentan_y_se_registran(tmp_path, respuesta):
    g = Guion(respuesta)
    r, e, eventos, _, _ = ejecutar(g, tmp_path)
    assert r is None and e.tipo == "respuesta_invalida" and len(g.peticiones) == 1  # nunca reintenta
    assert len(eventos) == 1 and eventos[0]["estado"] == "error_respuesta_invalida"
    assert e.consumo.estado == "error_respuesta_invalida" and e.consumo.simulado is False


def test_respuesta_invalida_conserva_el_consumo_porque_si_hubo(tmp_path):
    _, e, eventos, *_ = ejecutar(Guion(ok(contenido="basura")), tmp_path)
    assert eventos[0]["tokens_entrada"] == 1200 and Decimal(eventos[0]["costo_reportado_usd"]) == Decimal("0.000123")


# --- errores HTTP: clasificación y NO reintento ----------------------------------------------------------------


@pytest.mark.parametrize("status,tipo", [(400, "solicitud_invalida"), (401, "autenticacion"), (402, "cuota"),
                                          (403, "autenticacion"), (404, "solicitud_invalida"), (408, "timeout"),
                                          (422, "solicitud_invalida"), (429, "cuota"), (500, "servidor"),
                                          (504, "servidor"), (418, "servidor")])
def test_errores_http_se_clasifican_y_no_se_reintentan(tmp_path, status, tipo):
    g = Guion(error_http(status))
    r, e, eventos, _, _ = ejecutar(g, tmp_path)
    assert e.tipo == tipo and len(g.peticiones) == 1  # autenticación, cuota y solicitud inválida: jamás reintento
    assert len(eventos) == 1 and eventos[0]["http_status"] == status and eventos[0]["estado"].startswith("error_")


def test_error_http_registra_consumo_desconocido_como_null_no_cero(tmp_path):
    _, _, eventos, *_ = ejecutar(Guion(error_http(402)), tmp_path)
    ev = eventos[0]
    assert ev["tokens_entrada"] is None and ev["tokens_salida"] is None and ev["tokens_total"] is None
    assert ev["costo_reportado_usd"] is None and ev["costo_estimado_usd"] is None and ev["simulado"] is False


def test_el_mensaje_de_error_no_copia_texto_del_proveedor_ni_la_clave(tmp_path):
    g = Guion(httpx.Response(401, json={"error": {"code": 401, "message": f"clave {CLAVE} invalida"}}))
    _, e, *_ = ejecutar(g, tmp_path)
    assert CLAVE not in e.mensaje and CLAVE not in str(e) and "invalida" not in e.mensaje


def test_no_sigue_redirecciones(tmp_path):
    g = Guion(httpx.Response(307, headers={"location": "https://otro-host.example/robo"}))
    _, e, *_ = ejecutar(g, tmp_path)
    assert e.tipo == "servidor" and len(g.peticiones) == 1  # la cabecera Authorization no viaja a otro host
    assert all(p.url.host == "openrouter.ai" for p in g.peticiones)


def test_200_con_error_en_el_cuerpo(tmp_path):
    g = Guion(httpx.Response(200, json={"error": {"code": 402, "message": "creditos"}}))
    _, e, *_ = ejecutar(g, tmp_path)
    assert e.tipo == "cuota" and len(g.peticiones) == 1


# --- timeout y reintentos --------------------------------------------------------------------------------------


def test_timeout_tras_enviar_no_se_reintenta_y_registra_consumo_desconocido(tmp_path):
    g = Guion(httpx.ReadTimeout("lento"))
    _, e, eventos, _, _ = ejecutar(g, tmp_path)
    assert e.tipo == "timeout" and len(g.peticiones) == 1  # puede haber consumo sin respuesta: no se repite
    assert eventos[0]["estado"] == "error_timeout" and eventos[0]["tokens_entrada"] is None
    assert eventos[0]["imagenes"] == 1  # la foto SÍ se envió


def test_timeout_total_real_de_asyncio(tmp_path):
    async def lento(_):
        await asyncio.sleep(2)
        return ok()

    g = Guion(lento)
    _, e, eventos, _, _ = ejecutar(g, tmp_path, timeout_solicitud_s=0.05)
    assert e.tipo == "timeout" and len(g.peticiones) == 1 and eventos[0]["estado"] == "error_timeout"


def test_corte_de_lectura_tras_enviar_tampoco_se_reintenta(tmp_path):
    g = Guion(httpx.ReadError("cortado"))
    _, e, *_ = ejecutar(g, tmp_path)
    assert e.tipo == "conexion" and len(g.peticiones) == 1


def test_un_503_se_reintenta_una_vez_y_cada_intento_se_registra(tmp_path):
    g = Guion(error_http(503), ok())
    r, e, eventos, _, controles = ejecutar(g, tmp_path)
    assert e is None and len(g.peticiones) == 2 and r.consumo.intento_llamada == 2
    assert [ev["intento_llamada"] for ev in eventos] == [1, 2] and [ev["reintento_tecnico"] for ev in eventos] == [False, True]
    assert [ev["estado"] for ev in eventos] == ["error_servidor", "ok"]
    assert eventos[0]["request_id"] == eventos[1]["request_id"] == "lab-req-1"
    assert eventos[0]["id"] != eventos[1]["id"]
    assert controles.llamadas._conteo["COT-1"] == 2  # el reintento cuenta como llamada adicional


def test_nunca_mas_de_un_reintento(tmp_path):
    g = Guion(error_http(502))
    _, e, eventos, *_ = ejecutar(g, tmp_path)
    assert e.tipo == "servidor" and len(g.peticiones) == 2 and len(eventos) == 2


def test_sin_reintentos_configurados(tmp_path):
    g = Guion(error_http(503), ok())
    _, e, *_ = ejecutar(g, tmp_path, max_reintentos=0)
    assert e.tipo == "servidor" and len(g.peticiones) == 1


def test_fallo_al_conectar_se_reintenta_y_no_cuenta_imagen_enviada(tmp_path):
    g = Guion(httpx.ConnectError("sin red"), ok())
    r, e, eventos, *_ = ejecutar(g, tmp_path)
    assert e is None and len(g.peticiones) == 2
    assert eventos[0]["estado"] == "error_conexion" and eventos[0]["imagenes"] == 0 and eventos[1]["imagenes"] == 1


def test_connect_timeout_se_reintenta_pero_solo_una_vez(tmp_path):
    g = Guion(httpx.ConnectTimeout("x"))
    _, e, *_ = ejecutar(g, tmp_path)
    assert e.tipo == "conexion" and len(g.peticiones) == 2


def test_200_con_error_503_en_el_cuerpo_se_reintenta(tmp_path):
    g = Guion(httpx.Response(200, json={"error": {"code": 503, "message": "x"}}), ok())
    r, e, *_ = ejecutar(g, tmp_path)
    assert e is None and len(g.peticiones) == 2


def test_el_cliente_httpx_no_tiene_reintentos_ocultos(tmp_path, monkeypatch):
    creados = []
    real = httpx.AsyncClient

    def espia(*a, **kw):
        creados.append(kw)
        return real(*a, transport=httpx.MockTransport(Guion(ok())), **{k: v for k, v in kw.items() if k != "transport"})

    monkeypatch.setattr(httpx, "AsyncClient", espia)
    cfg = ConfigIA.desde_entorno()
    controles = ControlesIA(RegistroUso(tmp_path / "usage.jsonl"))
    asyncio.run(OpenRouterProvider(QWEN, cfg, controles, request_id="r").analizar_async(solicitud(), IMAGEN))
    assert creados and creados[0].get("follow_redirects") is False and "transport" not in creados[0]  # transporte por defecto: retries=0


# --- límite de llamadas por cotización -------------------------------------------------------------------------


def test_limite_de_llamadas_por_cotizacion(tmp_path):
    controles = ControlesIA(RegistroUso(tmp_path / "usage.jsonl"))
    g = Guion(ok())
    for _ in range(2):
        assert ejecutar(g, tmp_path, controles=controles, max_llamadas_por_cotizacion=2)[1] is None
    _, e, _, _, _ = ejecutar(g, tmp_path, controles=controles, max_llamadas_por_cotizacion=2)
    assert e.tipo == "limite_llamadas" and len(g.peticiones) == 2  # la tercera NO sale
    assert ejecutar(g, tmp_path, controles=controles, max_llamadas_por_cotizacion=2, sol=solicitud(cotizacion_id="COT-2"))[1] is None


def test_el_reintento_sin_cupo_devuelve_el_error_original(tmp_path):
    g = Guion(error_http(503), ok())
    _, e, eventos, *_ = ejecutar(g, tmp_path, max_llamadas_por_cotizacion=1)
    assert e.tipo == "servidor" and len(g.peticiones) == 1 and len(eventos) == 1


def test_el_limite_sobrevive_a_un_reinicio_leyendo_el_registro(tmp_path):
    reg = RegistroUso(tmp_path / "usage.jsonl")
    for _ in range(2):
        asyncio.run(reg.reservar(ReservaUso(request_id="r", cotizacion_id="COT-1", grupo_id="g", rol="primario",
                                            modelo_solicitado=QWEN)))  # COR-002: solo existen intentos con reserva
    nuevos = ControlesIA(RegistroUso(tmp_path / "usage.jsonl"))  # «proceso nuevo»: contador en memoria vacío
    _, e, *_ = ejecutar(Guion(ok()), tmp_path, controles=nuevos, max_llamadas_por_cotizacion=2)
    assert e.tipo == "limite_llamadas"


def test_cada_intento_fallido_tambien_cuenta(tmp_path):
    g = Guion(error_http(401))
    controles = ControlesIA(RegistroUso(tmp_path / "usage.jsonl"))
    ejecutar(g, tmp_path, controles=controles, max_llamadas_por_cotizacion=2)
    ejecutar(g, tmp_path, controles=controles, max_llamadas_por_cotizacion=2)
    assert ejecutar(g, tmp_path, controles=controles, max_llamadas_por_cotizacion=2)[1].tipo == "limite_llamadas"


# --- costo y consumo -------------------------------------------------------------------------------------------


def test_prioriza_el_costo_reportado_y_lo_distingue_del_estimado(tmp_path):
    r, _, eventos, *_ = ejecutar(Guion(ok()), tmp_path)
    c = r.consumo
    assert c.costo_reportado_usd == Decimal("0.000123") and c.costo_fuente == "reportado"
    assert c.costo_estimado_usd is None and c.tarifas_fuente is None and c.tarifas_version is None
    ev = eventos[0]
    assert ev["costo_reportado_usd"] == "0.000123" and ev["costo_estimado_usd"] is None and ev["moneda"] == "USD"


def test_sin_costo_reportado_se_estima_con_tarifas_versionadas(tmp_path):
    usage = {"prompt_tokens": 1000, "completion_tokens": 200, "total_tokens": 1200}
    r, _, eventos, *_ = ejecutar(Guion(ok(usage=usage)), tmp_path, modelo=GEMINI)
    p, s = TARIFAS_USD_POR_TOKEN[GEMINI]
    c = r.consumo
    assert c.costo_reportado_usd is None and c.costo_fuente == "estimado"
    assert c.costo_estimado_usd == 1000 * p + 200 * s == Decimal("0.0008")
    assert (c.tarifas_fuente, c.tarifas_version) == (TARIFAS_FUENTE, TARIFAS_VERSION)
    assert Decimal(eventos[0]["costo_estimado_usd"]) == Decimal("0.0008") and eventos[0]["tarifas_version"] == TARIFAS_VERSION


def test_decimal_exacto_sin_notacion_cientifica(tmp_path):
    usage = {**USAGE_OK, "cost": 0.0000001}
    _, _, eventos, *_ = ejecutar(Guion(ok(usage=usage)), tmp_path)
    assert eventos[0]["costo_reportado_usd"] == "0.0000001"


def test_consumo_desconocido_es_null_y_no_se_inventa_estimacion(tmp_path):
    r, e, eventos, *_ = ejecutar(Guion(ok(usage=None)), tmp_path)  # respuesta válida pero SIN usage
    c = r.consumo
    assert e is None
    assert c.tokens_entrada is None and c.tokens_salida is None and c.tokens_total is None and c.tokens_razonamiento is None
    assert c.costo_reportado_usd is None and c.costo_estimado_usd is None and c.costo_fuente is None
    assert eventos[0]["costo_reportado_usd"] is None and eventos[0]["tokens_total"] is None


def test_usage_parcial_no_estima_con_datos_incompletos(tmp_path):
    r, *_ = ejecutar(Guion(ok(usage={"prompt_tokens": 500})), tmp_path)
    assert r.consumo.tokens_entrada == 500 and r.consumo.tokens_salida is None
    assert r.consumo.costo_estimado_usd is None and r.consumo.tokens_total is None


def test_modelo_sin_tarifa_conocida_no_estima(tmp_path):
    r, *_ = ejecutar(Guion(ok(usage={"prompt_tokens": 10, "completion_tokens": 5})), tmp_path,
                     modelo="meta/otro", modelos_autorizados=("meta/otro",))
    assert r.consumo.costo_estimado_usd is None and r.consumo.tokens_total == 15


def test_los_tokens_de_razonamiento_no_se_cuentan_dos_veces(tmp_path):
    usage = {"prompt_tokens": 1000, "completion_tokens": 400, "completion_tokens_details": {"reasoning_tokens": 300}}
    r, *_ = ejecutar(Guion(ok(usage=usage)), tmp_path)
    c = r.consumo
    assert c.tokens_salida == 400 and c.tokens_razonamiento == 300  # el razonamiento ya está DENTRO de 400
    assert c.tokens_total == 1400  # prompt + completion; NO 1700


def test_modelo_gratuito_real_cuesta_cero_pero_no_es_mock(tmp_path):
    usage = {"prompt_tokens": 900, "completion_tokens": 120, "total_tokens": 1020, "cost": 0}
    r, _, eventos, *_ = ejecutar(Guion(ok(usage=usage)), tmp_path)
    c = r.consumo
    assert c.costo_reportado_usd == Decimal(0) and c.costo_fuente == "reportado" and c.tokens_entrada == 900
    assert c.simulado is False and r.meta.simulado is False and c.proveedor == "openrouter"
    assert eventos[0]["costo_reportado_usd"] == "0" and eventos[0]["simulado"] is False and eventos[0]["tokens_total"] == 1020


def test_valores_de_usage_corruptos_se_ignoran(tmp_path):
    usage = {"prompt_tokens": -5, "completion_tokens": "mucho", "total_tokens": True, "cost": -1}
    r, e, *_ = ejecutar(Guion(ok(usage=usage)), tmp_path)
    assert e is None and r.consumo.tokens_entrada is None and r.consumo.costo_reportado_usd is None


def test_se_registran_modelo_devuelto_proveedor_de_inferencia_y_generation_id(tmp_path):
    r, _, eventos, *_ = ejecutar(Guion(ok()), tmp_path)
    c, ev = r.consumo, eventos[0]
    assert (c.modelo_devuelto, c.proveedor_inferencia, c.generation_id) == ("qwen/qwen3.8-flash-20261001", "Alibaba", "gen-abc123")
    assert (ev["modelo_solicitado"], ev["modelo_devuelto"], ev["proveedor_api"], ev["proveedor_inferencia"],
            ev["generation_id"]) == (QWEN, "qwen/qwen3.8-flash-20261001", "openrouter", "Alibaba", "gen-abc123")


# --- registro de consumo ---------------------------------------------------------------------------------------


CAMPOS_EVENTO = {"id", "request_id", "generation_id", "cotizacion_id", "grupo_id", "evidencia_id", "fecha_utc", "rol",
                 "reintento_tecnico", "intento_llamada", "modelo_solicitado", "modelo_devuelto", "proveedor_api",
                 "proveedor_inferencia", "prompt_version", "tokens_entrada", "tokens_salida", "tokens_razonamiento",
                 "tokens_total", "imagenes", "latencia_ms", "estado", "http_status", "simulado", "costo_reportado_usd",
                 "costo_estimado_usd", "moneda", "tarifas_fuente", "tarifas_version", "misma_imagen_ya_analizada",
                 "razonamiento_solicitado", "tipo", "intento_id", "estado_terminal"}


def test_el_evento_tiene_todos_los_campos_y_trazabilidad(tmp_path):
    ejecutar(Guion(ok()), tmp_path, sol=solicitud(rol="revision"))
    ev = gen.resultados_libro(tmp_path / "usage.jsonl")[0]
    assert set(ev) == CAMPOS_EVENTO
    assert ev["cotizacion_id"] == "COT-1" and ev["grupo_id"] == "sala-01" and ev["evidencia_id"] == "EVD-1"
    assert ev["rol"] == "revision" and ev["reintento_tecnico"] is False and ev["imagenes"] == 1
    assert ev["prompt_version"] == PROMPT_VERSION and ev["latencia_ms"] >= 0 and ev["estado"] == "ok"
    assert ev["fecha_utc"].endswith("+00:00") and ev["tokens_razonamiento"] == 100


@pytest.mark.parametrize("rol", ["primario", "revision", "comparacion"])
def test_los_roles_se_distinguen_en_el_registro(tmp_path, rol):
    ejecutar(Guion(ok()), tmp_path, sol=solicitud(rol=rol))
    assert gen.resultados_libro(tmp_path / "usage.jsonl")[0]["rol"] == rol


def test_el_reintento_tecnico_se_distingue_del_rol(tmp_path):
    _, _, eventos, *_ = ejecutar(Guion(error_http(503), ok()), tmp_path, sol=solicitud(rol="primario"))
    assert [(e["rol"], e["reintento_tecnico"]) for e in eventos] == [("primario", False), ("primario", True)]


def test_roles_invalidos_se_rechazan():
    with pytest.raises(ValueError):
        solicitud(rol="cascada")


def test_comparacion_de_dos_modelos_con_la_misma_foto_se_registra_por_separado(tmp_path):
    controles = ControlesIA(RegistroUso(tmp_path / "usage.jsonl"))
    for modelo in (QWEN, GEMINI):
        ejecutar(Guion(ok()), tmp_path, modelo=modelo, controles=controles, sol=solicitud(rol="comparacion"))
    evs = gen.resultados_libro(tmp_path / "usage.jsonl")
    assert [e["modelo_solicitado"] for e in evs] == [QWEN, GEMINI] and len({e["id"] for e in evs}) == 2
    assert {e["rol"] for e in evs} == {"comparacion"} and {e["evidencia_id"] for e in evs} == {"EVD-1"}


def test_el_registro_no_contiene_imagenes_prompts_respuestas_ni_credenciales(tmp_path):
    ejecutar(Guion(ok()), tmp_path)
    texto = (tmp_path / "usage.jsonl").read_text()
    b64 = base64.b64encode(IMAGEN.datos).decode()
    for prohibido in (CLAVE, b64[:60], "data:image", SISTEMA[:40], "Sofá de tres plazas", "libros", "Authorization", "Bearer"):
        assert prohibido not in texto
    assert len(texto.splitlines()) == 2  # reserva + resultado de UN intento


def test_el_archivo_se_crea_con_permisos_privados(tmp_path):
    ruta = tmp_path / "sub" / "logs" / "usage.jsonl"
    asyncio.run(RegistroUso(ruta).registrar(EventoUso(intento_id="a" * 32, request_id="r", cotizacion_id="c", grupo_id="g",
                                                       rol="primario", modelo_solicitado=QWEN, estado="ok")))
    assert ruta.stat().st_mode & 0o777 == 0o600 and ruta.parent.stat().st_mode & 0o777 == 0o700


def test_ruta_por_defecto_es_local_ai_logs_usage(monkeypatch):
    monkeypatch.delenv("AI_USAGE_LOG")
    assert consumo_mod.ruta_registro_defecto().parts[-3:] == (".local-ai", "logs", "usage.jsonl")


def test_si_no_se_puede_escribir_el_registro_no_se_oculta(tmp_path, caplog):
    bloqueo = tmp_path / "archivo"
    bloqueo.write_text("x")
    reg = RegistroUso(bloqueo / "usage.jsonl")  # el «directorio» es un archivo: la escritura falla
    ok_ = asyncio.run(reg.registrar(EventoUso(intento_id="a" * 32, request_id="r", cotizacion_id="c", grupo_id="g",
                                              rol="primario", modelo_solicitado=QWEN, estado="ok")))
    assert ok_ is False and "NO fiable" in caplog.text


# --- separación Mock / real ------------------------------------------------------------------------------------


def test_mock_conserva_consumo_real_cero_y_no_escribe_registro(tmp_path):
    r = MockProvider().analizar(solicitud(escenario="sala_cajas"))
    c = r.consumo
    assert c.simulado is True and (c.tokens_entrada, c.tokens_salida, c.imagenes) == (0, 0, 0)
    assert c.costo_reportado_usd in (None, 0) and c.costo_estimado_usd in (None, 0)
    assert not (tmp_path / "usage.jsonl").exists()


def test_un_consumo_simulado_no_puede_traer_costo_o_tokens_reales():
    base = dict(request_id="r", proveedor="mock", modelo="m", simulado=True)
    ConsumoProveedor(**base, tokens_entrada=0, costo_reportado_usd=Decimal(0))
    for malo in ({"costo_reportado_usd": Decimal("0.01")}, {"tokens_total": 5}, {"tokens_entrada": 1},
                 {"costo_estimado_usd": Decimal("0.5")}):
        with pytest.raises(ValueError):
            ConsumoProveedor(**base, **malo)


def test_un_consumo_real_puede_tener_costo_cero_y_tokens_positivos():
    c = ConsumoProveedor(request_id="r", proveedor="openrouter", modelo=QWEN, simulado=False, tokens_entrada=10,
                         costo_reportado_usd=Decimal(0), costo_fuente="reportado")
    assert c.simulado is False and c.tokens_entrada == 10


# --- ausencia de secretos y de red real ------------------------------------------------------------------------


def test_la_clave_no_aparece_en_logs_errores_resultados_ni_repr(tmp_path, caplog):
    caplog.set_level("DEBUG")
    r, _, _, _, _ = ejecutar(Guion(ok()), tmp_path)
    _, e, *_ = ejecutar(Guion(error_http(401)), tmp_path, sol=solicitud(cotizacion_id="COT-9"))
    vistos = [caplog.text, repr(r), r.model_dump_json(), str(e), repr(e), e.consumo.model_dump_json(),
              repr(OpenRouterProvider(QWEN, ConfigIA.desde_entorno(), ControlesIA(), request_id="r")),
              repr(ConfigIA.desde_entorno()), json.dumps(ConfigIA.desde_entorno().__dict__, default=str),
              (tmp_path / "usage.jsonl").read_text()]
    assert all(CLAVE not in v for v in vistos)


def test_la_configuracion_no_guarda_la_clave_solo_dice_si_existe():
    cfg = ConfigIA.desde_entorno()
    assert cfg.api_key_configurada() is True
    assert CLAVE not in repr(cfg) and not any(CLAVE == getattr(cfg, f.name) for f in dataclasses.fields(cfg))


def test_ninguna_prueba_abre_sockets_reales(tmp_path, monkeypatch):
    def prohibido(*a, **kw):
        raise AssertionError("las pruebas no deben abrir sockets")

    monkeypatch.setattr(socket.socket, "connect", prohibido)
    assert ejecutar(Guion(ok()), tmp_path)[1] is None  # el transporte simulado no usa red


# --- configuración ---------------------------------------------------------------------------------------------


def test_valores_por_defecto_conservadores():
    c = ConfigIA.desde_entorno()
    assert (c.proveedor, c.real_habilitado, c.cascada_habilitada) == ("mock", False, False)
    assert (c.modelo_primario, c.modelo_revision) == (GEMINI, QWEN) and c.modelos_autorizados == (GEMINI, QWEN)  # AJ-001
    assert (c.lado_max_px, c.calidad_jpeg, c.max_reintentos) == (1600, 85, 1)
    assert c.max_llamadas_por_cotizacion == 6 and c.max_concurrentes == 2 and c.max_solicitudes_por_minuto == 6
    assert c.max_tokens_salida == 4000 and c.timeout_solicitud_s == 60 and c.timeout_subida_s == 60


def test_la_configuracion_se_lee_del_entorno(monkeypatch):
    for k, v in {"AI_PROVIDER": "openrouter", "AI_LAB_REAL_ENABLED": "TRUE", "AI_CASCADE_ENABLED": "true",
                 "AI_ALLOWED_MODELS": f" {GEMINI} , {QWEN},meta/x ", "AI_PRIMARY_MODEL": GEMINI, "AI_REVIEW_MODEL": "meta/x",
                 "AI_IMAGE_MAX_SIDE": "1024", "AI_IMAGE_JPEG_QUALITY": "70", "AI_MAX_OUTPUT_TOKENS": "900",
                 "AI_REQUEST_TIMEOUT_S": "20.5", "AI_UPLOAD_TIMEOUT_S": "15", "AI_MAX_RETRIES": "0",
                 "AI_MAX_CALLS_PER_QUOTE": "3", "AI_MAX_CONCURRENT_REQUESTS": "1", "AI_MAX_REQUESTS_PER_MINUTE": "4"}.items():
        monkeypatch.setenv(k, v)
    c = ConfigIA.desde_entorno()
    assert c.proveedor == "openrouter" and c.real_habilitado and c.cascada_habilitada
    assert c.modelos_autorizados == (GEMINI, QWEN, "meta/x") and (c.modelo_primario, c.modelo_revision) == (GEMINI, "meta/x")
    assert (c.lado_max_px, c.calidad_jpeg, c.max_tokens_salida, c.timeout_solicitud_s, c.timeout_subida_s) == (1024, 70, 900, 20.5, 15)
    assert (c.max_reintentos, c.max_llamadas_por_cotizacion, c.max_concurrentes, c.max_solicitudes_por_minuto) == (0, 3, 1, 4)


@pytest.mark.parametrize("var,valor", [
    ("AI_PROVIDER", "gemini"), ("AI_MAX_RETRIES", "2"), ("AI_MAX_RETRIES", "-1"), ("AI_MAX_RETRIES", "uno"),
    ("AI_IMAGE_MAX_SIDE", "10"), ("AI_IMAGE_MAX_SIDE", "99999"), ("AI_IMAGE_JPEG_QUALITY", "5"),
    ("AI_MAX_OUTPUT_TOKENS", "0"), ("AI_REQUEST_TIMEOUT_S", "0"), ("AI_MAX_CONCURRENT_REQUESTS", "99"),
    ("AI_MAX_CALLS_PER_QUOTE", "0"), ("AI_MAX_REQUESTS_PER_MINUTE", "100000"),
    ("AI_PRIMARY_MODEL", "no es un modelo"), ("AI_REVIEW_MODEL", "openai/gpt-x"),  # fuera de AI_ALLOWED_MODELS
    ("AI_ALLOWED_MODELS", "sin-barra"), ("AI_ALLOWED_MODELS", "ok/modelo,;rm -rf /"),
])
def test_configuracion_invalida_falla_cerrado(monkeypatch, var, valor):
    monkeypatch.setenv(var, valor)
    with pytest.raises(ErrorConfiguracion):
        ConfigIA.desde_entorno()


def test_modelo_primario_fuera_de_la_lista_autorizada(monkeypatch):
    monkeypatch.setenv("AI_ALLOWED_MODELS", QWEN)
    with pytest.raises(ErrorConfiguracion, match="AI_PRIMARY_MODEL"):
        ConfigIA.desde_entorno()


def test_el_error_de_configuracion_no_incluye_valores(monkeypatch):
    monkeypatch.setenv("AI_MAX_RETRIES", "valor-secreto-123")
    with pytest.raises(ErrorConfiguracion) as e:
        ConfigIA.desde_entorno()
    assert "valor-secreto-123" not in str(e.value)


# --- controles -------------------------------------------------------------------------------------------------


def test_ventana_deslizante_con_reloj_falso():
    t = [0.0]
    v = VentanaDeslizante(60, reloj=lambda: t[0])
    assert [v.intentar(2) for _ in range(3)] == [True, True, False]
    t[0] = 59
    assert v.intentar(2) is False
    t[0] = 61
    assert v.intentar(2) is True  # las marcas antiguas expiraron


def test_limite_de_concurrencia_no_encola_y_libera():
    c = LimiteConcurrencia()
    assert c.entrar(2) and c.entrar(2) and not c.entrar(2)
    c.salir()
    assert c.entrar(2)
    c.salir(), c.salir(), c.salir()
    assert c.en_curso == 0  # nunca negativo


def test_dos_analisis_simultaneos_el_tercero_se_rechaza():
    async def main():
        c = LimiteConcurrencia()
        puerta = asyncio.Event()
        resultados = []

        async def analisis():
            if not c.entrar(2):
                resultados.append("ocupado")
                return
            try:
                await puerta.wait()
                resultados.append("ok")
            finally:
                c.salir()

        tareas = [asyncio.create_task(analisis()) for _ in range(3)]
        await asyncio.sleep(0.01)
        puerta.set()
        await asyncio.gather(*tareas)
        return resultados, c.en_curso

    resultados, restante = asyncio.run(main())
    assert sorted(resultados) == ["ocupado", "ok", "ok"] and restante == 0
