"""COR-014: (1) recepción acotada del cuerpo de `/analizar` y (2) una sola llamada real por operación, contra PostgreSQL REAL y SIN red.

Comando (en el contenedor del backend):  python -m pytest app/ai_agents/tests_postgres/test_cor014.py -q -rs -p no:cacheprovider

La recepción se prueba llamando a la aplicación ASGI DIRECTAMENTE (mensajes `http.request` fragmentados, sin `Content-Length`, con valores falsos,
lentos o con desconexión), porque `TestClient` no puede reproducirlo. Las llamadas reales usan el `OpenRouterProvider` verdadero con un transporte
HTTPX simulado (`httpx.MockTransport`): nunca hay red ni claves reales, y el libro local de consumo va a un directorio temporal.
"""

import asyncio
import json
import tempfile
import uuid

import httpx
import pytest

pytest.importorskip("sqlalchemy", reason="SQLAlchemy no está instalado: ejecuta estas pruebas en el contenedor del backend")

from sqlalchemy import select  # noqa: E402

from app.ai_agents import recepcion, servicio  # noqa: E402
from app.ai_agents.persistencia.modelos import AIOperacion  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import ConsumoIA, Grupo  # noqa: E402

# Reutiliza fixtures y ayudantes de las pruebas de AI-009.A (mismo directorio).
from test_endpoint_analizar import (  # noqa: E402,F401
    cliente,
    contador_proveedor,
    contar,
    cotizaciones_propias,
    enviar,
    entorno,
    estado_p2,
    eventos,
    id_interno,
    jpeg,
)

# ======================================================================================================================================
# COR-014.1 — recepción
# ======================================================================================================================================

LIMITE_BODY_MB = "0.3"  # 300 KB de cuerpo; la imagen sigue limitada aparte


def multipart(campos: dict[str, str], archivo: bytes | None = None, *, nombre="imagen", relleno: int = 0) -> tuple[bytes, str]:
    borde = "----cor014" + uuid.uuid4().hex
    partes = [f'--{borde}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in campos.items()]
    if archivo is not None:
        partes.append(f'--{borde}\r\nContent-Disposition: form-data; name="{nombre}"; filename="f.jpg"\r\nContent-Type: image/jpeg\r\n\r\n'.encode() + archivo + b"\r\n")
    if relleno:
        partes.append(f'--{borde}\r\nContent-Disposition: form-data; name="relleno"; filename="r.bin"\r\n\r\n'.encode() + b"a" * relleno + b"\r\n")
    partes.append(f"--{borde}--\r\n".encode())
    return b"".join(partes), f"multipart/form-data; boundary={borde}"


class Resultado:
    def __init__(self):
        self.status, self.cuerpo, self.cabeceras = None, b"", {}
        self.mensajes_leidos = 0
        self.bytes_leidos = 0

    def json(self):
        return json.loads(self.cuerpo)


async def llamar(cot: str, trozos, tipo: str, *, content_length="auto", pausa: float = 0.0, desconectar_tras: int | None = None,
                 cabeceras_extra=()) -> Resultado:
    """Invoca `app` por ASGI, entregando el cuerpo en `trozos` (lista de bytes). `content_length`: 'auto' | None (ausente) | str (valor tal cual)."""
    total = sum(len(t) for t in trozos)
    cab = [(b"content-type", tipo.encode()), (b"host", b"test"), *cabeceras_extra]
    if content_length == "auto":
        cab.append((b"content-length", str(total).encode()))
    elif content_length is not None:
        cab.append((b"content-length", content_length.encode()))
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "http", "path": f"/api/ai/cotizaciones/{cot}/analizar",
             "raw_path": f"/api/ai/cotizaciones/{cot}/analizar".encode(), "query_string": b"", "headers": cab, "client": ("127.0.0.1", 1), "server": ("test", 80)}
    res = Resultado()
    cola = list(trozos)

    async def receive():
        res.mensajes_leidos += 1
        if desconectar_tras is not None and res.mensajes_leidos > desconectar_tras:
            return {"type": "http.disconnect"}
        if pausa:
            await asyncio.sleep(pausa)
        if not cola:
            await asyncio.sleep(3600)  # el cliente ya no manda nada
        trozo = cola.pop(0)
        res.bytes_leidos += len(trozo)
        return {"type": "http.request", "body": trozo, "more_body": bool(cola)}

    async def send(m):
        if m["type"] == "http.response.start":
            res.status, res.cabeceras = m["status"], {k.decode().lower(): v.decode() for k, v in m["headers"]}
        elif m["type"] == "http.response.body":
            res.cuerpo += m.get("body", b"")

    await asyncio.wait_for(app(scope, receive, send), 30)
    return res


def trocear(datos: bytes, n: int = 16 * 1024) -> list[bytes]:
    return [datos[i:i + n] for i in range(0, len(datos), n)] or [b""]


def ruido(n: int) -> bytes:
    import os

    return os.urandom(n)


@pytest.fixture
def limites(monkeypatch):
    monkeypatch.setenv("AI_MAX_IMAGE_MB", "0.1")  # ~102 KB
    monkeypatch.setenv("AI_MAX_BODY_MB", LIMITE_BODY_MB)


def sin_efectos(cot: str, antes: dict, contador) -> None:
    interno = id_interno(cot)
    assert contar(AIOperacion, cotizacion_id=interno) == antes["ops"] and contar(ConsumoIA, cotizacion_id=interno) == antes["consumo"]
    assert contar(Grupo, cotizacion_id=interno) == antes["grupos"] and contador == []  # ni operaciones, ni fotografías, ni consumo, ni proveedor


def foto(n=1) -> bytes:
    return jpeg(n)


def foto_para(cot):
    return {"ops": contar(AIOperacion, cotizacion_id=id_interno(cot)), "consumo": contar(ConsumoIA, cotizacion_id=id_interno(cot)),
            "grupos": contar(Grupo, cotizacion_id=id_interno(cot))}


def test_un_multipart_valido_fragmentado_se_acepta(cliente, cotizaciones_propias, limites, contador_proveedor):
    cot = cotizaciones_propias()
    cuerpo, tipo = multipart({"grupo_id": "sala"}, foto(500))
    r = asyncio.run(llamar(cot, trocear(cuerpo, 100), tipo))
    assert r.status == 200, r.cuerpo and r.cuerpo[:300]
    assert r.cabeceras["x-fotos-usadas"] == "1"


def test_content_length_declarado_mayor_que_el_limite_se_rechaza_sin_leer_ni_un_byte(cliente, cotizaciones_propias, limites, contador_proveedor):
    cot = cotizaciones_propias()
    antes = foto_para(cot)
    cuerpo, tipo = multipart({"grupo_id": "sala"}, None, relleno=400 * 1024)
    r = asyncio.run(llamar(cot, trocear(cuerpo), tipo))
    assert r.status == 413 and r.json()["error"]["codigo"] == "cuerpo_demasiado_grande" and r.mensajes_leidos == 0
    sin_efectos(cot, antes, contador_proveedor)


@pytest.mark.parametrize("content_length", [None, "abc", "-5", "10", "1e9", ""])
def test_sin_content_length_o_con_uno_falso_se_cuentan_los_bytes_reales_y_se_corta_a_tiempo(cliente, cotizaciones_propias, limites, contador_proveedor, content_length):
    cot = cotizaciones_propias()
    antes = foto_para(cot)
    cuerpo, tipo = multipart({"grupo_id": "sala"}, None, relleno=2 * 1024 * 1024)  # 2 MB frente a un límite de 300 KB
    r = asyncio.run(llamar(cot, trocear(cuerpo), tipo, content_length=content_length))
    assert r.status == 413 and r.json()["error"]["codigo"] == "cuerpo_demasiado_grande"
    assert r.bytes_leidos <= int(0.3 * 1024 * 1024) + 16 * 1024  # se dejó de leer en cuanto se superó el límite (no se consumió todo el cuerpo)
    sin_efectos(cot, antes, contador_proveedor)


def test_muchos_fragmentos_pequenos_cuyo_total_supera_el_limite(cliente, cotizaciones_propias, limites, contador_proveedor):
    cot = cotizaciones_propias()
    antes = foto_para(cot)
    cuerpo, tipo = multipart({"grupo_id": "sala"}, None, relleno=1024 * 1024)
    r = asyncio.run(llamar(cot, trocear(cuerpo, 512), tipo, content_length=None))
    assert r.status == 413 and r.bytes_leidos <= int(0.3 * 1024 * 1024) + 512
    sin_efectos(cot, antes, contador_proveedor)


def test_un_archivo_mayor_que_ai_max_image_mb_pero_dentro_del_cuerpo_se_rechaza_como_imagen(cliente, cotizaciones_propias, limites, contador_proveedor):
    cot = cotizaciones_propias()
    antes = foto_para(cot)
    cuerpo, tipo = multipart({"grupo_id": "sala"}, b"\xff\xd8\xff" + ruido(200 * 1024))  # 200 KB > 102 KB de imagen, < 300 KB de cuerpo
    r = asyncio.run(llamar(cot, trocear(cuerpo), tipo))
    assert r.status == 413 and r.json()["error"]["codigo"] == "imagen_demasiado_grande"
    sin_efectos(cot, antes, contador_proveedor)


def test_varios_campos_pequenos_cuyo_total_supera_ai_max_body_mb(cliente, cotizaciones_propias, monkeypatch, contador_proveedor):
    monkeypatch.setenv("AI_MAX_IMAGE_MB", "0.001")
    monkeypatch.setenv("AI_MAX_BODY_MB", "0.01")  # 10 KB
    cot = cotizaciones_propias()
    antes = foto_para(cot)
    campos = {f"c{i}": "x" * 2000 for i in range(8)}  # 8 campos válidos de 2 KB = 16 KB > 10 KB
    cuerpo, tipo = multipart({"grupo_id": "sala", **campos}, None)
    r = asyncio.run(llamar(cot, trocear(cuerpo, 1000), tipo, content_length=None))
    assert r.status == 413 and r.json()["error"]["codigo"] == "cuerpo_demasiado_grande"
    sin_efectos(cot, antes, contador_proveedor)


def test_recepcion_lenta_supera_el_plazo_total_y_responde_408(cliente, cotizaciones_propias, limites, contador_proveedor, monkeypatch):
    monkeypatch.setattr(recepcion, "plazo_recepcion_s", lambda: 0.3)
    cot = cotizaciones_propias()
    antes = foto_para(cot)
    cuerpo, tipo = multipart({"grupo_id": "sala"}, foto(501))
    r = asyncio.run(llamar(cot, trocear(cuerpo, 50), tipo, pausa=0.1, content_length=None))  # cada trozo es «rápido», el total no lo es
    assert r.status == 408 and r.json()["error"]["codigo"] == "tiempo_de_recepcion_agotado"
    sin_efectos(cot, antes, contador_proveedor)


def test_un_cliente_que_deja_de_enviar_no_bloquea_el_endpoint(cliente, cotizaciones_propias, limites, contador_proveedor, monkeypatch):
    monkeypatch.setattr(recepcion, "plazo_recepcion_s", lambda: 0.3)
    cot = cotizaciones_propias()
    antes = foto_para(cot)
    cuerpo, tipo = multipart({"grupo_id": "sala"}, foto(502))
    parcial = trocear(cuerpo[: len(cuerpo) // 2], 1024)
    parcial[-1] = parcial[-1]  # el último mensaje afirma «more_body»: el resto nunca llega
    r = asyncio.run(_con_cuerpo_incompleto(cot, parcial, tipo))
    assert r.status == 408
    sin_efectos(cot, antes, contador_proveedor)


async def _con_cuerpo_incompleto(cot, trozos, tipo) -> Resultado:
    cab = [(b"content-type", tipo.encode()), (b"host", b"test")]
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "http", "path": f"/api/ai/cotizaciones/{cot}/analizar",
             "raw_path": b"", "query_string": b"", "headers": cab, "client": ("127.0.0.1", 1), "server": ("test", 80)}
    res, cola = Resultado(), list(trozos)

    async def receive():
        if cola:
            return {"type": "http.request", "body": cola.pop(0), "more_body": True}  # siempre promete más
        await asyncio.sleep(3600)

    async def send(m):
        if m["type"] == "http.response.start":
            res.status = m["status"]
        elif m["type"] == "http.response.body":
            res.cuerpo += m.get("body", b"")

    await asyncio.wait_for(app(scope, receive, send), 30)
    return res


def test_desconexion_durante_la_recepcion_no_reserva_nada(cliente, cotizaciones_propias, limites, contador_proveedor):
    cot = cotizaciones_propias()
    antes = foto_para(cot)
    cuerpo, tipo = multipart({"grupo_id": "sala"}, foto(503))
    r = asyncio.run(llamar(cot, trocear(cuerpo, 200), tipo, desconectar_tras=2))
    assert r.status == 400 and r.json()["error"]["codigo"] == "cliente_desconectado"
    sin_efectos(cot, antes, contador_proveedor)


def test_los_archivos_temporales_se_cierran_al_rechazar_a_mitad_de_un_archivo(cliente, cotizaciones_propias, limites, contador_proveedor, monkeypatch):
    import starlette.formparsers as fp

    abiertos: list = []
    original = fp.SpooledTemporaryFile

    class Registrado(original):  # type: ignore[misc, valid-type]
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            abiertos.append(self)

    monkeypatch.setattr(fp, "SpooledTemporaryFile", Registrado)
    cot = cotizaciones_propias()
    cuerpo, tipo = multipart({"grupo_id": "sala"}, b"\xff\xd8\xff" + ruido(900 * 1024))  # el límite se supera DENTRO del archivo
    r = asyncio.run(llamar(cot, trocear(cuerpo), tipo, content_length=None))
    assert r.status == 413 and abiertos and all(f.closed for f in abiertos)


def test_tambien_se_cierran_al_desconectarse_a_mitad_de_un_archivo(cliente, cotizaciones_propias, limites, monkeypatch):
    import starlette.formparsers as fp

    abiertos: list = []
    original = fp.SpooledTemporaryFile

    class Registrado(original):  # type: ignore[misc, valid-type]
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            abiertos.append(self)

    monkeypatch.setattr(fp, "SpooledTemporaryFile", Registrado)
    cot = cotizaciones_propias()
    cuerpo, tipo = multipart({"grupo_id": "sala"}, b"\xff\xd8\xff" + ruido(90 * 1024))
    r = asyncio.run(llamar(cot, trocear(cuerpo, 4096), tipo, desconectar_tras=5))
    assert r.status == 400 and abiertos and all(f.closed for f in abiertos)


def test_las_demas_rutas_no_cambian_de_comportamiento(cliente, limites):
    assert cliente.get("/health").status_code == 200
    assert cliente.post("/api/cotizaciones", json={"tipo_servicio": "mudanza", "traslado": {"origen": "A" * 5, "destino": "B" * 5}}).status_code in (201, 422)


# ======================================================================================================================================
# COR-014.2 — una llamada real por operación (OpenRouterProvider verdadero + transporte simulado)
# ======================================================================================================================================

SALIDA_OK = {"objetos": [{"nombre": "Sofá de tres plazas", "categoria": "sala", "cantidad": 1, "caja_cerrada": False, "contenido_visible": "", "incertidumbre": ""},
                         {"nombre": "Televisor", "categoria": "sala", "cantidad": 1, "caja_cerrada": False, "contenido_visible": "", "incertidumbre": ""}],
             "calidad": "ok", "motivo": "", "incertidumbres": []}


def respuesta_ok(request: httpx.Request) -> httpx.Response:
    modelo = json.loads(request.content)["model"]
    return httpx.Response(200, json={"id": "gen-t1", "model": modelo, "provider": "Prueba", "choices": [{"finish_reason": "stop", "message": {
        "role": "assistant", "content": json.dumps(SALIDA_OK)}}], "usage": {"prompt_tokens": 1000, "completion_tokens": 200, "total_tokens": 1200, "cost": 0.0005}})


class Transporte:
    """Guion de respuestas para el transporte HTTPX simulado; registra cada petición y lo que PostgreSQL contenía EN ESE MOMENTO."""

    def __init__(self):
        self.pasos: list = []
        self.peticiones: list[httpx.Request] = []
        self.reservas_vistas: list[list[tuple[str, str]]] = []
        self.cot: str | None = None

    def guion(self, *pasos):
        self.pasos = list(pasos)

    async def __call__(self, request: httpx.Request):
        self.peticiones.append(request)
        if self.cot:  # ¿había ya una reserva CT-006 persistente ANTES de salir?
            with SessionLocal() as db:
                self.reservas_vistas.append([(e.request_id, e.estado) for e in db.scalars(select(ConsumoIA).where(ConsumoIA.cotizacion_id == id_interno(self.cot)))])
        paso = self.pasos.pop(0) if len(self.pasos) > 1 else self.pasos[0]
        if isinstance(paso, Exception):
            raise paso
        return paso(request) if callable(paso) else paso


@pytest.fixture
def transporte(monkeypatch):
    t = Transporte()
    t.guion(respuesta_ok)
    monkeypatch.setattr(servicio, "crear_cliente_http", lambda: httpx.AsyncClient(transport=httpx.MockTransport(t)))
    monkeypatch.setenv("AI_PROVIDER", "openrouter")
    monkeypatch.setenv("AI_LAB_REAL_ENABLED", "true")
    monkeypatch.setenv("OPENROUTER_API_KEY", "clave-falsa-de-prueba")
    monkeypatch.setenv("AI_USAGE_LOG", tempfile.mkdtemp(prefix="cor014-") + "/usage.jsonl")  # jamás el libro real
    monkeypatch.setenv("AI_MAX_CONCURRENT_REQUESTS", "10")
    monkeypatch.setenv("AI_MAX_REQUESTS_PER_MINUTE", "60")
    servicio.CONTROLES.reiniciar()
    return t


def op_de(cot) -> list[AIOperacion]:
    with SessionLocal() as db:
        return list(db.scalars(select(AIOperacion).where(AIOperacion.cotizacion_id == id_interno(cot)).order_by(AIOperacion.id)))


@pytest.mark.parametrize("reintentos", ["0", "1"])
def test_exito_con_una_sola_llamada_reserva_previa_y_evento_terminal_con_el_mismo_request_id(cliente, cotizaciones_propias, transporte, monkeypatch, reintentos):
    monkeypatch.setenv("AI_MAX_RETRIES", reintentos)
    cot = cotizaciones_propias()
    transporte.cot = cot
    r = enviar(cliente, cot, "sala", jpeg(600), clave="clave-ok-0001")
    assert r.status_code == 200 and len(transporte.peticiones) == 1
    (o,) = op_de(cot)
    assert (o.llamadas_reservadas, o.llamadas_realizadas) == (1, 1) and o.estado == "completada"
    # antes de salir ya existía EXACTAMENTE una reserva CT-006 «resultado_desconocido» con el request_id de la llamada...
    assert transporte.reservas_vistas == [[(f"{o.request_id}-1", "resultado_desconocido")]]
    # ... y después queda completada con el MISMO request_id (un solo evento).
    (e,) = eventos(cot)
    assert e.request_id == f"{o.request_id}-1" and e.estado == "ok" and not e.simulado and e.tokens_entrada == 1000


@pytest.mark.parametrize("reintentos", ["0", "1"])
@pytest.mark.parametrize("estado_http", [502, 503])
def test_http_502_y_503_no_se_reintentan_y_no_consumen_fotografia(cliente, cotizaciones_propias, transporte, monkeypatch, reintentos, estado_http):
    monkeypatch.setenv("AI_MAX_RETRIES", reintentos)
    transporte.guion(httpx.Response(estado_http, json={"error": {"code": estado_http, "message": "no disponible"}}), respuesta_ok)
    cot = cotizaciones_propias()
    transporte.cot = cot
    r = enviar(cliente, cot, "sala", jpeg(610), clave="clave-http-0001")
    assert r.status_code >= 500 and len(transporte.peticiones) == 1  # una sola petición: el «segundo paso» (respuesta_ok) jamás se usó
    g = estado_p2(cliente, cot)["grupos"][0]
    assert g["intentos_usuario"] == 0 and g["reintentos_tecnicos"] == 1  # la foto no se consumió
    (o,) = op_de(cot)
    assert o.llamadas_reservadas == 1 and o.estado in ("fallida", "resultado_desconocido")
    (e,) = eventos(cot)
    assert e.request_id == f"{o.request_id}-1" and (e.estado.startswith("error") or e.estado == "resultado_desconocido")
    assert not e.simulado


@pytest.mark.parametrize("valor", ["2", "5", "99", "-1", "x"])
def test_ai_max_retries_fuera_de_rango_no_reactiva_reintentos_falla_cerrado_sin_llamar(cliente, cotizaciones_propias, transporte, monkeypatch, valor):
    monkeypatch.setenv("AI_MAX_RETRIES", valor)
    transporte.guion(httpx.Response(503, json={"error": {"code": 503, "message": "x"}}), respuesta_ok)
    cot = cotizaciones_propias()
    r = enviar(cliente, cot, "sala", jpeg(615), clave="clave-rango-0001")
    assert r.status_code == 503 and r.json()["error"]["codigo"] == "configuracion_invalida" and transporte.peticiones == [] and op_de(cot) == []


def test_error_de_conexion_antes_del_envio_una_sola_peticion_y_sin_reenvio_automatico(cliente, cotizaciones_propias, transporte, monkeypatch):
    monkeypatch.setenv("AI_MAX_RETRIES", "1")
    transporte.guion(httpx.ConnectError("sin ruta"), respuesta_ok)
    cot = cotizaciones_propias()
    r = enviar(cliente, cot, "sala", jpeg(620), clave="clave-con-0001")
    assert r.status_code == 503 and len(transporte.peticiones) == 1
    assert estado_p2(cliente, cot)["grupos"][0]["intentos_usuario"] == 0 and len(eventos(cot)) == 1


def test_peticion_http_confirmada_distingue_el_fallo_previo_al_envio_del_http_recibido(cliente, cotizaciones_propias, transporte):
    cot = cotizaciones_propias()
    transporte.guion(httpx.ConnectError("sin ruta"))
    enviar(cliente, cot, "a", jpeg(660), clave="clave-http-conf-1")  # nada salió: ConnectError antes de enviar
    transporte.guion(httpx.Response(502, json={"error": {"code": 502, "message": "x"}}))
    enviar(cliente, cot, "a", jpeg(660), clave="clave-http-conf-2")  # la petición salió y el proveedor respondió 502
    transporte.guion(respuesta_ok)
    enviar(cliente, cot, "a", jpeg(660), clave="clave-http-conf-3")
    conexion, http_502, ok = [e.metadatos["peticion_http_confirmada"] for e in eventos(cot)]
    assert (conexion, http_502, ok) == (False, True, True)


def test_timeout_con_resultado_desconocido_nunca_se_reenvia_solo(cliente, cotizaciones_propias, transporte, monkeypatch):
    monkeypatch.setenv("AI_MAX_RETRIES", "1")
    transporte.guion(httpx.ReadTimeout("sin respuesta"), respuesta_ok)
    cot = cotizaciones_propias()
    r = enviar(cliente, cot, "sala", jpeg(630), clave="clave-to-0001")
    assert r.status_code == 504 and len(transporte.peticiones) == 1
    (o,) = op_de(cot)
    assert o.estado == "resultado_desconocido" and o.llamadas_realizadas is None  # se desconoce: se cuenta como gastada
    (e,) = eventos(cot)
    assert e.request_id == f"{o.request_id}-1" and e.estado in ("error_timeout", "resultado_desconocido")
    # repetir la MISMA clave devuelve lo guardado: ni una petición más
    r2 = enviar(cliente, cot, "sala", jpeg(630), clave="clave-to-0001")
    assert r2.status_code == 409 and r2.json()["error"]["codigo"] == "resultado_desconocido" and len(transporte.peticiones) == 1 and len(eventos(cot)) == 1
    # el reintento deliberado de la persona usa una clave NUEVA y sí sale
    transporte.guion(respuesta_ok)
    r3 = enviar(cliente, cot, "sala", jpeg(630), clave="clave-to-0002")
    assert r3.status_code == 200 and len(transporte.peticiones) == 2
    assert [o.llamadas_reservadas for o in op_de(cot)] == [1, 1] and len(eventos(cot)) == 2


def test_repeticion_idempotente_tras_exito_no_llama_otra_vez_ni_reiniciando_el_backend(cliente, cotizaciones_propias, transporte):
    cot = cotizaciones_propias()
    r1 = enviar(cliente, cot, "sala", jpeg(640), clave="clave-idem-0001")
    assert r1.status_code == 200 and len(transporte.peticiones) == 1
    from app.db import engine
    from fastapi.testclient import TestClient

    engine.dispose()
    servicio.CONTROLES.reiniciar()  # un proceso nuevo no recuerda nada en memoria
    with TestClient(app) as nuevo:
        r2 = enviar(nuevo, cot, "sala", jpeg(640), clave="clave-idem-0001")
    assert r2.json() == r1.json() and r2.headers["idempotent-replayed"] == "true"
    assert len(transporte.peticiones) == 1 and len(eventos(cot)) == 1


def test_el_tope_de_llamadas_reales_se_mantiene_tras_reiniciar_y_cuenta_los_fallos(cliente, cotizaciones_propias, transporte, monkeypatch):
    monkeypatch.setenv("AI_MAX_CALLS_PER_QUOTE", "3")
    monkeypatch.setenv("AI_MAX_RETRIES", "1")
    transporte.guion(httpx.Response(503, json={"error": {"code": 503, "message": "x"}}), respuesta_ok)
    cot = cotizaciones_propias()
    assert enviar(cliente, cot, "a", jpeg(650), clave="clave-tope-0001").status_code >= 500  # llamada 1: falló
    assert enviar(cliente, cot, "a", jpeg(650), clave="clave-tope-0002").status_code == 200  # llamada 2: la persona reintenta con otra clave
    assert enviar(cliente, cot, "b", jpeg(651), clave="clave-tope-0003").status_code == 200  # llamada 3
    from app.db import engine
    from fastapi.testclient import TestClient

    engine.dispose()
    servicio.CONTROLES.reiniciar()
    antes = len(transporte.peticiones)
    with TestClient(app) as nuevo:
        r = enviar(nuevo, cot, "c", jpeg(652), clave="clave-tope-0004")
    assert antes == 3 and r.status_code == 429 and r.json()["error"]["codigo"] == "limite_llamadas_cotizacion"
    assert len(transporte.peticiones) == 3  # el rechazo ocurre antes de contactar al proveedor, también después de reiniciar


def test_el_laboratorio_conserva_su_propia_configuracion_de_reintentos(monkeypatch):
    from app.ai_agents.config import ConfigIA

    monkeypatch.setenv("AI_MAX_RETRIES", "1")
    assert ConfigIA.desde_entorno().max_reintentos == 1  # solo la configuración efectiva del endpoint la fuerza a 0
