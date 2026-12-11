"""COR-001: reserva persistente antes de llamar al proveedor, ciclo de vida del intento y recuperación del límite.

Todo con transporte simulado (`httpx.MockTransport`): ninguna prueba hace llamadas reales ni toca el registro real.
"""

import asyncio
import dataclasses
import json
import os
import stat
import threading

import httpx
import imagenes_prueba as gen
import pytest

from app.ai_agents.config import ConfigIA
from app.ai_agents.consumo import ErrorRegistro, EventoUso, RegistroUso, ReservaUso
from app.ai_agents.controles import ControlesIA
from app.ai_agents.imagenes import procesar_imagen
from app.ai_agents.providers.base import ErrorProveedor
from app.ai_agents.providers.mock import MockProvider
from app.ai_agents.providers.openrouter import OpenRouterProvider
from app.ai_agents.schemas.analisis import SolicitudAnalisis

QWEN, GEMINI = "qwen/qwen3.8-flash", "google/gemini-3.5-flash-lite"
IMAGEN = procesar_imagen(gen.jpeg())
SALIDA = {"objetos": [{"nombre": "Sofá", "categoria": "sala", "cantidad": 1, "caja_cerrada": False,
                       "contenido_visible": "", "incertidumbre": ""}], "calidad": "ok", "motivo": "", "incertidumbres": []}


@pytest.fixture(autouse=True)
def _clave(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-v1-CLAVE-DE-PRUEBA-NO-REAL-0123456789abcdef")


def respuesta_ok(usage=None):
    u = {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15, "cost": 0.0001} if usage is None else usage
    cuerpo = {"id": "gen-1", "model": QWEN, "provider": "P",
              "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(SALIDA)}}]}
    if u:
        cuerpo["usage"] = u
    return httpx.Response(200, json=cuerpo)


class Guion:
    def __init__(self, *pasos):
        self.pasos, self.peticiones = list(pasos), []

    def __call__(self, req):
        self.peticiones.append(req)
        paso = self.pasos[min(len(self.peticiones), len(self.pasos)) - 1]
        return paso(req) if callable(paso) else paso


def sol(**kw):
    return SolicitudAnalisis(**{"cotizacion_id": "COT-1", "grupo_id": "g1", "evidencia_id": "ev-1", **kw})


def ruta(tmp_path):
    return tmp_path / "logs" / "usage.jsonl"


def controles(tmp_path):
    return ControlesIA(RegistroUso(ruta(tmp_path)))


def cfg(**kw):
    return dataclasses.replace(ConfigIA.desde_entorno(), **kw)


def llamar(guion, ctl, *, s=None, modelo=QWEN, **cambios):
    """(resultado|None, error|None). El guion/MockTransport registra cuántas peticiones llegaron al «proveedor»."""
    async def main():
        async with httpx.AsyncClient(transport=httpx.MockTransport(guion)) as c:
            return await OpenRouterProvider(modelo, cfg(**cambios), ctl, request_id="lab-r1", cliente=c) \
                .analizar_async(s or sol(), IMAGEN)
    try:
        return asyncio.run(main()), None
    except ErrorProveedor as e:
        return None, e


def lineas(tmp_path):
    return gen.lineas_libro(ruta(tmp_path))


# 1. Si falla la escritura inicial, el proveedor no recibe ninguna llamada ---------------------------------------


def test_1_si_falla_la_escritura_inicial_no_se_llama_al_proveedor(tmp_path, monkeypatch):
    def falla(self, linea):
        raise OSError("disco lleno /ruta/secreta")
    monkeypatch.setattr(RegistroUso, "_agregar", falla)
    g = Guion(respuesta_ok())
    r, e = llamar(g, controles(tmp_path))
    assert r is None and e.tipo == "registro_no_confiable" and e.simulado is False
    assert g.peticiones == []
    assert "/ruta/secreta" not in e.mensaje and str(tmp_path) not in e.mensaje and "disco" not in e.mensaje


# 2. Si falla la sincronización persistente (fsync), no se llama al proveedor ------------------------------------


def test_2_si_falla_fsync_no_se_llama_al_proveedor(tmp_path, monkeypatch):
    def fsync_falla(fd):
        raise OSError("fsync")
    monkeypatch.setattr(os, "fsync", fsync_falla)
    g = Guion(respuesta_ok())
    r, e = llamar(g, controles(tmp_path))
    assert e.tipo == "registro_no_confiable" and g.peticiones == []


def test_2b_se_hace_flush_y_fsync_incluida_la_creacion_del_archivo(tmp_path, monkeypatch):
    llamadas = []
    real = os.fsync
    monkeypatch.setattr(os, "fsync", lambda fd: (llamadas.append(stat.S_ISDIR(os.fstat(fd).st_mode)), real(fd))[1])
    llamar(Guion(respuesta_ok()), controles(tmp_path))
    assert True in llamadas and False in llamadas  # fsync del directorio (archivo nuevo) y del archivo


# 3. Una llamada exitosa genera reserva y resultado asociados ---------------------------------------------------


def test_3_llamada_exitosa_genera_reserva_y_resultado_asociados(tmp_path):
    r, e = llamar(Guion(respuesta_ok()), controles(tmp_path), s=sol(rol="primario"))
    assert e is None and r.consumo.estado == "ok"
    reserva, resultado = lineas(tmp_path)
    assert reserva["tipo"] == "reserva" and reserva["estado"] == "pendiente"
    assert resultado["tipo"] == "resultado" and resultado["estado_terminal"] == "exitoso"
    assert reserva["intento_id"] == resultado["intento_id"]
    for campo in ("request_id", "cotizacion_id", "grupo_id", "evidencia_id", "modelo_solicitado", "rol", "intento_llamada",
                  "reintento_tecnico"):
        assert reserva[campo] == resultado[campo], campo
    assert reserva["fecha_utc"] and reserva["rol"] == "primario" and reserva["intento_llamada"] == 1
    assert resultado["generation_id"] == "gen-1" and resultado["costo_reportado_usd"] == "0.0001" and resultado["http_status"] == 200
    assert "tokens_entrada" not in reserva and "costo_reportado_usd" not in reserva  # la reserva no lleva consumo


def test_3b_la_reserva_se_escribe_antes_de_enviar(tmp_path):
    vistas = []

    def paso(req):  # en el momento de «enviar», la reserva ya está en disco
        vistas.append([x["tipo"] for x in lineas(tmp_path)])
        return respuesta_ok()
    llamar(Guion(paso), controles(tmp_path))
    assert vistas == [["reserva"]]


# 4. Reserva y resultado no cuentan como dos llamadas -----------------------------------------------------------


def test_4_reserva_y_resultado_cuentan_una_sola_vez(tmp_path):
    ctl = controles(tmp_path)
    llamar(Guion(respuesta_ok()), ctl)
    assert len(lineas(tmp_path)) == 2
    assert ctl.registro.contar_llamadas("COT-1") == 1
    assert controles(tmp_path).registro.contar_llamadas("COT-1") == 1  # también tras reiniciar
    # con un máximo de 2 caben exactamente 2 llamadas (no 1)
    ctl2 = controles(tmp_path)
    g = Guion(respuesta_ok())
    assert llamar(g, ctl2, max_llamadas_por_cotizacion=2)[1] is None
    assert llamar(g, ctl2, max_llamadas_por_cotizacion=2)[1].tipo == "limite_llamadas"


# 5. Cancelación durante el envío conserva la reserva -----------------------------------------------------------


def test_5_cancelacion_durante_el_envio_conserva_la_reserva_y_registra_cancelado(tmp_path):
    ctl = controles(tmp_path)

    async def main():
        enviada = asyncio.Event()

        async def lento(req):
            enviada.set()
            await asyncio.sleep(30)
        async with httpx.AsyncClient(transport=httpx.MockTransport(lento)) as c:
            t = asyncio.create_task(OpenRouterProvider(QWEN, cfg(), ctl, request_id="lab-r1", cliente=c)
                                    .analizar_async(sol(), IMAGEN))
            await enviada.wait()
            t.cancel()
            with pytest.raises(asyncio.CancelledError):  # la cancelación NO se suprime
                await t
    asyncio.run(main())
    ls = lineas(tmp_path)
    assert [x["tipo"] for x in ls] == ["reserva", "resultado"] and ls[1]["estado_terminal"] == "cancelado"
    assert ls[0]["intento_id"] == ls[1]["intento_id"] and ls[1]["estado"] == "error_cancelado"
    assert ls[1]["tokens_entrada"] is None and ls[1]["costo_reportado_usd"] is None and ls[1]["costo_estimado_usd"] is None
    assert controles(tmp_path).registro.contar_llamadas("COT-1") == 1


def test_5b_si_tampoco_se_puede_registrar_la_cancelacion_la_reserva_sigue_contando(tmp_path, monkeypatch):
    ctl = controles(tmp_path)
    original = RegistroUso._agregar

    def solo_reservas(self, linea):
        if '"tipo":"resultado"' in linea:
            raise OSError("x")
        return original(self, linea)
    monkeypatch.setattr(RegistroUso, "_agregar", solo_reservas)

    async def main():
        enviada = asyncio.Event()

        async def lento(req):
            enviada.set()
            await asyncio.sleep(30)
        async with httpx.AsyncClient(transport=httpx.MockTransport(lento)) as c:
            t = asyncio.create_task(OpenRouterProvider(QWEN, cfg(), ctl, request_id="r", cliente=c).analizar_async(sol(), IMAGEN))
            await enviada.wait()
            t.cancel()
            with pytest.raises(asyncio.CancelledError):
                await t
    asyncio.run(main())
    assert [x["tipo"] for x in lineas(tmp_path)] == ["reserva"]
    assert controles(tmp_path).registro.contar_llamadas("COT-1") == 1


# 6. Cancelación durante la persistencia: no se envía sin reserva confirmada ------------------------------------


def test_6_cancelacion_durante_la_persistencia_no_envia_nada(tmp_path, monkeypatch):
    original = RegistroUso._agregar
    empezo, soltar = threading.Event(), threading.Event()

    def lenta(self, linea):
        empezo.set()
        soltar.wait(5)
        return original(self, linea)
    monkeypatch.setattr(RegistroUso, "_agregar", lenta)
    ctl, g = controles(tmp_path), Guion(respuesta_ok())

    async def main():
        async with httpx.AsyncClient(transport=httpx.MockTransport(g)) as c:
            t = asyncio.create_task(OpenRouterProvider(QWEN, cfg(), ctl, request_id="r", cliente=c).analizar_async(sol(), IMAGEN))
            while not empezo.is_set():
                await asyncio.sleep(0.005)
            t.cancel()
            asyncio.get_running_loop().call_later(0.05, soltar.set)  # el hilo termina DESPUÉS de la cancelación
            with pytest.raises(asyncio.CancelledError):
                await t
    asyncio.run(main())
    assert g.peticiones == []  # nunca salió una petición
    assert [x["tipo"] for x in lineas(tmp_path)] == ["reserva"]  # la escritura terminó entera (sin línea a medias)
    assert controles(tmp_path).registro.contar_llamadas("COT-1") == 1  # y cuenta, conservadoramente


# 7. Una reserva pendiente sigue contando tras reconstruir los controles ----------------------------------------


def test_7_reserva_pendiente_cuenta_tras_reiniciar_y_no_se_reenvia(tmp_path):
    reg = RegistroUso(ruta(tmp_path))
    asyncio.run(reg.reservar(ReservaUso(request_id="r", cotizacion_id="COT-1", grupo_id="g", modelo_solicitado=QWEN, rol="primario")))
    g = Guion(respuesta_ok())
    nuevos = controles(tmp_path)
    assert llamar(g, nuevos, max_llamadas_por_cotizacion=1)[1].tipo == "limite_llamadas"
    assert g.peticiones == []  # la pendiente recuperada NO se reenvía ni se «completa» sola
    assert [x["tipo"] for x in lineas(tmp_path)] == ["reserva"]


# 8. Si falla el registro terminal, el límite sigue correcto tras reiniciar --------------------------------------


def test_8_fallo_del_registro_terminal_no_es_exito_no_reintenta_y_bloquea(tmp_path, monkeypatch):
    original = RegistroUso._agregar

    def sin_resultados(self, linea):
        if '"tipo":"resultado"' in linea:
            raise OSError("x")
        return original(self, linea)
    monkeypatch.setattr(RegistroUso, "_agregar", sin_resultados)
    ctl, g = controles(tmp_path), Guion(respuesta_ok())
    r, e = llamar(g, ctl, max_llamadas_por_cotizacion=3)
    assert r is None and e.tipo == "registro_no_confiable" and e.simulado is False and e.consumo is not None
    assert len(g.peticiones) == 1  # sin reintentos
    assert "registrarse" in e.mensaje
    # nuevas llamadas reales bloqueadas mientras el registro no sea fiable
    r2, e2 = llamar(g, ctl, s=sol(cotizacion_id="COT-OTRA"), max_llamadas_por_cotizacion=3)
    assert e2.tipo == "registro_no_confiable" and len(g.peticiones) == 1
    # tras reiniciar (con el disco bien): la reserva conservada sigue contando
    monkeypatch.setattr(RegistroUso, "_agregar", original)
    nuevos = controles(tmp_path)
    assert nuevos.registro.contar_llamadas("COT-1") == 1
    assert llamar(g, nuevos, max_llamadas_por_cotizacion=1)[1].tipo == "limite_llamadas"


# 9. Un reintento requiere su propia reserva --------------------------------------------------------------------


def test_9_el_reintento_tiene_reserva_propia(tmp_path):
    g = Guion(httpx.Response(503, json={"error": {"code": 503}}), respuesta_ok())
    r, e = llamar(g, controles(tmp_path))
    assert e is None and len(g.peticiones) == 2
    ls = lineas(tmp_path)
    assert [x["tipo"] for x in ls] == ["reserva", "resultado", "reserva", "resultado"]
    reservas = [x for x in ls if x["tipo"] == "reserva"]
    assert reservas[0]["intento_id"] != reservas[1]["intento_id"]
    assert (reservas[0]["intento_llamada"], reservas[1]["intento_llamada"]) == (1, 2) and reservas[1]["reintento_tecnico"] is True
    assert [x["estado_terminal"] for x in ls if x["tipo"] == "resultado"] == ["fallido", "exitoso"]
    assert controles(tmp_path).registro.contar_llamadas("COT-1") == 2


def test_9b_si_el_reintento_no_puede_reservarse_no_se_envia(tmp_path, monkeypatch):
    original = RegistroUso._agregar
    n = {"reservas": 0}

    def segunda_reserva_falla(self, linea):
        if '"tipo":"reserva"' in linea:
            n["reservas"] += 1
            if n["reservas"] == 2:
                raise OSError("x")
        return original(self, linea)
    monkeypatch.setattr(RegistroUso, "_agregar", segunda_reserva_falla)
    g = Guion(httpx.Response(503, json={"error": {"code": 503}}), respuesta_ok())
    r, e = llamar(g, controles(tmp_path))
    assert len(g.peticiones) == 1 and e is not None and e.tipo == "servidor"  # se devuelve el error original


# 10. Sin costo conocido se conserva null -----------------------------------------------------------------------


def test_10_sin_datos_de_consumo_todo_queda_null(tmp_path):
    g = Guion(httpx.Response(200, json={"id": "g", "model": QWEN, "choices": [
        {"finish_reason": "stop", "message": {"content": json.dumps(SALIDA)}}]}))  # sin `usage`
    r, e = llamar(g, controles(tmp_path))
    res = gen.resultados_libro(ruta(tmp_path))[0]
    assert res["tokens_entrada"] is None and res["tokens_salida"] is None and res["costo_reportado_usd"] is None
    assert res["costo_estimado_usd"] is None and res["tarifas_fuente"] is None


@pytest.mark.parametrize("paso,terminal", [
    (httpx.Response(401, json={"error": {}}), "fallido"),
    (lambda r: (_ for _ in ()).throw(httpx.ReadTimeout("t")), "desconocido"),
    (lambda r: (_ for _ in ()).throw(httpx.ConnectError("c")), "fallido"),
])
def test_10b_fallos_no_asumen_costo_cero(tmp_path, paso, terminal):
    llamar(Guion(paso), controles(tmp_path), max_reintentos=0)
    res = gen.resultados_libro(ruta(tmp_path))[0]
    assert res["estado_terminal"] == terminal
    assert res["costo_reportado_usd"] is None and res["costo_estimado_usd"] is None and res["tokens_entrada"] is None


# 11. Solicitudes concurrentes no exceden el máximo -------------------------------------------------------------


def test_11_concurrencia_no_excede_el_maximo(tmp_path):
    ctl = controles(tmp_path)

    async def main():
        async def una():
            try:
                await ctl.llamadas.reservar(ReservaUso(request_id="r", cotizacion_id="COT-1", grupo_id="g",
                                                       modelo_solicitado=QWEN, rol="primario"), 3)
                return True
            except ErrorProveedor as e:
                assert e.tipo == "limite_llamadas"
                return False
        return await asyncio.gather(*[una() for _ in range(25)])
    resultados = asyncio.run(main())
    assert sum(resultados) == 3
    assert sum(1 for x in lineas(tmp_path) if x["tipo"] == "reserva") == 3


def test_11b_concurrencia_extremo_a_extremo_con_el_proveedor(tmp_path):
    ctl, g = controles(tmp_path), Guion(respuesta_ok())

    async def main():
        async with httpx.AsyncClient(transport=httpx.MockTransport(g)) as c:
            async def una():
                try:
                    await OpenRouterProvider(QWEN, cfg(max_llamadas_por_cotizacion=2), ctl, request_id="r", cliente=c) \
                        .analizar_async(sol(), IMAGEN)
                    return True
                except ErrorProveedor:
                    return False
            return await asyncio.gather(*[una() for _ in range(10)])
    assert sum(asyncio.run(main())) == 2 and len(g.peticiones) == 2


# 12. Compatibilidad con eventos históricos ---------------------------------------------------------------------


def historico(cot, prompt="vision-v1", **extra):
    base = {"id": "x", "request_id": "r", "generation_id": None, "cotizacion_id": cot, "grupo_id": "g",
            "evidencia_id": None, "fecha_utc": "2026-12-10T00:00:00+00:00", "rol": "comparacion", "reintento_tecnico": False,
            "intento_llamada": 1, "modelo_solicitado": QWEN, "proveedor_api": "openrouter", "prompt_version": prompt,
            "tokens_entrada": 1, "tokens_salida": 1, "imagenes": 1, "estado": "ok", "simulado": False,
            "costo_reportado_usd": "0.001", "moneda": "USD"}
    return json.dumps({**base, **extra}) + "\n"


def test_12_eventos_historicos_vision_v1_y_v2_siguen_contando(tmp_path):
    ruta(tmp_path).parent.mkdir(parents=True)
    ruta(tmp_path).write_text(historico("COT-1") + historico("COT-1", "vision-v2") + historico("COT-2"))
    reg = RegistroUso(ruta(tmp_path))
    assert reg.contar_llamadas("COT-1") == 2 and reg.contar_llamadas("COT-2") == 1 and reg.contar_llamadas("COT-3") == 0
    g = Guion(respuesta_ok())
    assert llamar(g, ControlesIA(reg), max_llamadas_por_cotizacion=2)[1].tipo == "limite_llamadas" and g.peticiones == []
    # y se pueden mezclar con el formato nuevo sin recontar: 2 heredadas + 1 reserva/resultado = 3
    r, e = llamar(g, ControlesIA(RegistroUso(ruta(tmp_path))), s=sol(cotizacion_id="COT-2"), max_llamadas_por_cotizacion=5)
    assert e is None and RegistroUso(ruta(tmp_path)).contar_llamadas("COT-2") == 2
    assert not any("tipo" in json.loads(x) for x in ruta(tmp_path).read_text().splitlines()[:3])  # histórico intacto


# 13. Un registro corrupto no reduce el contador en silencio ----------------------------------------------------


@pytest.mark.parametrize("contenido", [
    "esto no es json\n",
    '{"cotizacion_id":"COT-1","intento_id":"a"',  # incompleta y sin salto de línea
    '{"cotizacion_id":"COT-1","intento_id":"a"}',  # válida pero sin salto final (escritura cortada)
    "[1,2,3]\n",
    '{"sin":"cotizacion"}\n',
])
def test_13_registro_corrupto_bloquea_las_llamadas_reales(tmp_path, contenido):
    ruta(tmp_path).parent.mkdir(parents=True)
    ruta(tmp_path).write_text(historico("COT-9") + contenido)
    g = Guion(respuesta_ok())
    ctl = controles(tmp_path)
    r, e = llamar(g, ctl)
    assert e.tipo == "registro_no_confiable" and g.peticiones == []
    assert ctl.registro.confiable is False
    assert str(tmp_path) not in e.mensaje


def test_13b_el_archivo_corrupto_no_se_modifica(tmp_path):
    ruta(tmp_path).parent.mkdir(parents=True)
    ruta(tmp_path).write_text("basura\n")
    llamar(Guion(respuesta_ok()), controles(tmp_path))
    assert ruta(tmp_path).read_text() == "basura\n"


def test_13c_una_linea_final_incompleta_no_se_pega_con_la_siguiente(tmp_path):
    ruta(tmp_path).parent.mkdir(parents=True)
    ruta(tmp_path).write_text(historico("COT-1") + '{"cotiz')
    reg = RegistroUso(ruta(tmp_path))
    with pytest.raises(ErrorRegistro):
        asyncio.run(reg.reservar(ReservaUso(request_id="r", cotizacion_id="COT-1", grupo_id="g", modelo_solicitado=QWEN, rol="primario")))
    assert ruta(tmp_path).read_text().endswith('{"cotiz')


# 14. Permisos --------------------------------------------------------------------------------------------------


def test_14_archivo_nuevo_0600_y_directorio_0700(tmp_path):
    llamar(Guion(respuesta_ok()), controles(tmp_path))
    assert stat.S_IMODE(ruta(tmp_path).stat().st_mode) == 0o600
    assert stat.S_IMODE(ruta(tmp_path).parent.stat().st_mode) == 0o700


def test_14b_archivo_preexistente_recibe_0600(tmp_path):
    ruta(tmp_path).parent.mkdir(parents=True)
    ruta(tmp_path).write_text("")
    os.chmod(ruta(tmp_path), 0o644)
    llamar(Guion(respuesta_ok()), controles(tmp_path))
    assert stat.S_IMODE(ruta(tmp_path).stat().st_mode) == 0o600


def test_14c_si_no_se_pueden_proteger_los_permisos_no_se_llama(tmp_path, monkeypatch):
    def falla(fd, modo):
        raise PermissionError("x")
    monkeypatch.setattr(os, "fchmod", falla)
    g = Guion(respuesta_ok())
    assert llamar(g, controles(tmp_path))[1].tipo == "registro_no_confiable" and g.peticiones == []


# 15. Rechazos locales anteriores a la llamada no cuentan como consumo ----------------------------------------


def test_15_rechazos_locales_no_se_contabilizan(tmp_path, monkeypatch):
    ctl, g = controles(tmp_path), Guion(respuesta_ok())
    assert llamar(g, ctl, modelo="meta/no-autorizado")[1].tipo == "modelo_no_autorizado"
    monkeypatch.delenv("OPENROUTER_API_KEY")
    assert llamar(g, ctl)[1].tipo == "credenciales_ausentes"
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-v1-CLAVE-DE-PRUEBA-NO-REAL-0123456789abcdef")
    assert llamar(g, ctl, max_llamadas_por_cotizacion=1)[1] is None
    assert llamar(g, ctl, max_llamadas_por_cotizacion=1)[1].tipo == "limite_llamadas"  # rechazo por límite: sin reserva
    assert len(g.peticiones) == 1
    assert [x["tipo"] for x in lineas(tmp_path)] == ["reserva", "resultado"]  # solo la llamada que salió
    assert ctl.registro.contar_llamadas("COT-1") == 1


# 16. Mock sigue sin consumo real -------------------------------------------------------------------------------


def test_16_mock_no_escribe_en_el_libro_ni_cuenta(tmp_path, monkeypatch):
    monkeypatch.setenv("AI_USAGE_LOG", str(ruta(tmp_path)))
    r = MockProvider().analizar(sol())
    assert r.consumo.simulado is True and r.consumo.costo_reportado_usd in (None, 0)
    assert not ruta(tmp_path).exists()
