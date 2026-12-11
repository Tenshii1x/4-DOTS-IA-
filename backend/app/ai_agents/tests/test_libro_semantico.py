"""COR-002: validación semántica del libro de consumo (reservas ↔ resultados) antes de contar o llamar.

Un libro contradictorio podía producir un contador inferior al real. Ahora cualquier inconsistencia bloquea las
llamadas reales (`registro_no_confiable`, 503) sin tocar el archivo. Solo transporte simulado.
"""

import asyncio
import json

import httpx
import imagenes_prueba as gen
import pytest

from app.ai_agents.config import ConfigIA
from app.ai_agents.consumo import ErrorRegistro, EventoUso, RegistroUso, ReservaUso
from app.ai_agents.controles import ControlesIA
from app.ai_agents.imagenes import procesar_imagen
from app.ai_agents.providers.base import ErrorProveedor
from app.ai_agents.providers.openrouter import OpenRouterProvider
from app.ai_agents.schemas.analisis import SolicitudAnalisis

QWEN, GEMINI = "qwen/qwen3.8-flash", "google/gemini-3.5-flash-lite"
IMAGEN = procesar_imagen(gen.jpeg())
SALIDA = {"objetos": [], "calidad": "repetir", "motivo": "x", "incertidumbres": []}
A, B, C = "a" * 32, "b" * 32, "c" * 32


@pytest.fixture(autouse=True)
def _clave(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-v1-CLAVE-DE-PRUEBA-NO-REAL-0123456789abcdef")


def reserva(iid=A, **kw):
    base = dict(intento_id=iid, request_id="r1", cotizacion_id="COT-1", grupo_id="g1", evidencia_id="ev-1",
                modelo_solicitado=QWEN, rol="primario")
    return ReservaUso(**{**base, **kw}).model_dump(mode="json")


def resultado(iid=A, terminal="exitoso", estado="ok", **kw):
    base = dict(intento_id=iid, request_id="r1", cotizacion_id="COT-1", grupo_id="g1", evidencia_id="ev-1",
                modelo_solicitado=QWEN, rol="primario", estado=estado, prompt_version=None)
    linea = EventoUso(**{**base, **kw}).model_dump(mode="json")
    linea["estado_terminal"] = terminal  # se asigna aparte para poder fabricar valores inválidos
    return linea


def historico(cot="COT-1", **extra):
    return {"id": "x", "request_id": "r", "cotizacion_id": cot, "grupo_id": "g", "evidencia_id": None,
            "fecha_utc": "2026-12-10T00:00:00+00:00", "rol": "comparacion", "modelo_solicitado": QWEN,
            "prompt_version": "vision-v1", "tokens_entrada": 1, "estado": "ok", "simulado": False, **extra}


def libro(tmp_path, *lineas):
    r = tmp_path / "usage.jsonl"
    r.write_text("".join(json.dumps(x) + "\n" for x in lineas))
    return r


def contar(tmp_path, cot="COT-1"):
    return RegistroUso(tmp_path / "usage.jsonl").contar_llamadas(cot)


def intentar_llamada(tmp_path, cot="COT-1"):
    """Intenta una llamada real con MockTransport. Devuelve (error|None, peticiones_al_proveedor)."""
    peticiones = []

    def guion(req):
        peticiones.append(req)
        return httpx.Response(200, json={"id": "g", "model": QWEN, "choices": [
            {"finish_reason": "stop", "message": {"content": json.dumps(SALIDA)}}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "cost": 0.0}})

    async def main():
        async with httpx.AsyncClient(transport=httpx.MockTransport(guion)) as c:
            return await OpenRouterProvider(QWEN, ConfigIA.desde_entorno(), ControlesIA(RegistroUso(tmp_path / "usage.jsonl")),
                                            request_id="lab-n", cliente=c) \
                .analizar_async(SolicitudAnalisis(cotizacion_id=cot, grupo_id="g1", evidencia_id="ev-9"), IMAGEN)
    try:
        asyncio.run(main())
        return None, peticiones
    except ErrorProveedor as e:
        return e, peticiones


def bloquea(tmp_path, *lineas, cot="COT-1"):
    """El libro contradictorio bloquea: error 503, ni una petición HTTP, y el archivo queda intacto."""
    r = libro(tmp_path, *lineas)
    antes = r.read_bytes()
    e, peticiones = intentar_llamada(tmp_path, cot)
    assert e is not None and e.tipo == "registro_no_confiable" and e.simulado is False
    assert peticiones == []
    assert r.read_bytes() == antes  # ni se repara ni se modifica
    assert str(tmp_path) not in e.mensaje and A not in e.mensaje
    with pytest.raises(ErrorRegistro):
        RegistroUso(r).contar_llamadas(cot)


# --- lo que debe aceptarse (conservando el límite) -----------------------------------------------------------------


def test_acepta_reserva_pendiente_legitima_y_cuenta(tmp_path):  # 11
    libro(tmp_path, reserva(A))
    assert contar(tmp_path) == 1
    e, p = intentar_llamada(tmp_path)
    assert e is None and len(p) == 1 and contar(tmp_path) == 2  # la pendiente no se reenvía: solo sale la nueva


def test_acepta_reserva_con_un_unico_resultado(tmp_path):
    libro(tmp_path, reserva(A), resultado(A))
    assert contar(tmp_path) == 1


@pytest.mark.parametrize("terminal,estado", [("exitoso", "ok"), ("fallido", "error_autenticacion"),
                                             ("desconocido", "error_timeout"), ("cancelado", "error_cancelado")])
def test_acepta_todos_los_estados_terminales_coherentes(tmp_path, terminal, estado):
    libro(tmp_path, reserva(A), resultado(A, terminal, estado))
    assert contar(tmp_path) == 1


def test_acepta_diferencias_legitimas_de_ejecucion(tmp_path):
    libro(tmp_path, reserva(A), resultado(A, modelo_devuelto="qwen/qwen3.8-flash-2026", tokens_entrada=9, tokens_salida=3,
                                          costo_reportado_usd="0.001", generation_id="gen-1", http_status=200,
                                          proveedor_inferencia="Alibaba", latencia_ms=5, misma_imagen_ya_analizada=True))
    assert contar(tmp_path) == 1


def test_acepta_multiples_intentos_independientes_y_reintentos(tmp_path):
    libro(tmp_path, reserva(A), resultado(A, "fallido", "error_servidor"),
          reserva(B, intento_llamada=2, reintento_tecnico=True), resultado(B, intento_llamada=2, reintento_tecnico=True),
          reserva(C, cotizacion_id="COT-2", request_id="r2"))
    assert (contar(tmp_path), contar(tmp_path, "COT-2"), contar(tmp_path, "COT-3")) == (2, 1, 0)


def test_acepta_eventos_concurrentes_intercalados(tmp_path):  # 12
    ra, rb = reserva(A, request_id="r1"), reserva(B, request_id="r2", cotizacion_id="COT-2", rol="revision")
    libro(tmp_path, ra, rb, resultado(B, request_id="r2", cotizacion_id="COT-2", rol="revision"), resultado(A, request_id="r1"))
    assert contar(tmp_path) == 1 and contar(tmp_path, "COT-2") == 1


def test_acepta_historico_y_mezcla_con_el_formato_nuevo(tmp_path):  # 10
    libro(tmp_path, historico(), historico(prompt_version="vision-v2"), reserva(A), resultado(A), historico("COT-2"))
    assert contar(tmp_path) == 3 and contar(tmp_path, "COT-2") == 1


def test_el_historico_tambien_cuenta_la_evidencia_vista(tmp_path):
    libro(tmp_path, historico(evidencia_id="ev-7"))
    assert RegistroUso(tmp_path / "usage.jsonl").evidencia_vista("COT-1", "ev-7") is True


# --- lo que debe rechazarse ----------------------------------------------------------------------------------------


def test_rechaza_reserva_duplicada(tmp_path):  # 1
    bloquea(tmp_path, reserva(A), reserva(A))


def test_rechaza_resultado_duplicado_identico(tmp_path):  # 2
    bloquea(tmp_path, reserva(A), resultado(A), resultado(A))


def test_rechaza_resultados_terminales_contradictorios(tmp_path):  # 3
    bloquea(tmp_path, reserva(A), resultado(A, "exitoso", "ok"), resultado(A, "fallido", "error_servidor"))


def test_rechaza_resultado_huerfano(tmp_path):  # 4
    bloquea(tmp_path, resultado(A))
    bloquea(tmp_path, reserva(A), resultado(B))


def test_rechaza_resultado_anterior_a_su_reserva(tmp_path):  # 5
    bloquea(tmp_path, resultado(A), reserva(A))


def test_rechaza_resultado_con_fecha_anterior_a_la_reserva(tmp_path):
    bloquea(tmp_path, reserva(A, fecha_utc="2026-12-11T10:00:00+00:00"), resultado(A, fecha_utc="2026-12-11T09:00:00+00:00"))


def test_rechaza_cotizacion_distinta_entre_reserva_y_resultado(tmp_path):  # 6
    bloquea(tmp_path, reserva(A), resultado(A, cotizacion_id="COT-OTRA"))


@pytest.mark.parametrize("campo,valor", [("request_id", "otra"), ("grupo_id", "g2"), ("evidencia_id", "ev-2"),
                                         ("evidencia_id", None), ("modelo_solicitado", GEMINI), ("rol", "revision"),
                                         ("prompt_version", "vision-v9")])
def test_rechaza_metadatos_inmutables_contradictorios(tmp_path, campo, valor):  # 7
    bloquea(tmp_path, reserva(A, prompt_version="vision-v2") if campo != "prompt_version" else reserva(A, prompt_version="vision-v2"),
            resultado(A, **{campo: valor, **({"prompt_version": "vision-v2"} if campo != "prompt_version" else {})}))


def test_rechaza_intento_o_reintento_incoherente(tmp_path):
    bloquea(tmp_path, reserva(A), resultado(A, intento_llamada=2, reintento_tecnico=True))
    bloquea(tmp_path, reserva(A, intento_llamada=2, reintento_tecnico=False))
    bloquea(tmp_path, reserva(A, intento_llamada=3))


@pytest.mark.parametrize("tipo", ["otro", "RESERVA", "", 7, None.__class__.__name__])
def test_rechaza_tipo_desconocido(tmp_path, tipo):  # 8
    linea = reserva(A)
    linea["tipo"] = tipo
    bloquea(tmp_path, linea)


@pytest.mark.parametrize("quitar", ["intento_id", "estado", "request_id", "grupo_id", "modelo_solicitado", "rol",
                                    "fecha_utc", "intento_llamada", "reintento_tecnico", "simulado"])
def test_rechaza_reserva_parcialmente_formada(tmp_path, quitar):  # 9
    linea = reserva(A)
    del linea[quitar]
    bloquea(tmp_path, linea)


@pytest.mark.parametrize("cambio", [{"intento_id": "no-valido"}, {"intento_id": ""}, {"intento_id": 5}, {"intento_id": "A" * 32},
                                    {"intento_id": "a" * 31}, {"estado": "ok"}, {"simulado": True}, {"rol": "cascada"},
                                    {"estado_terminal": "exitoso"}, {"fecha_utc": "ayer"}, {"fecha_utc": "2026-12-11T10:00:00"}])
def test_rechaza_reserva_con_valores_invalidos(tmp_path, cambio):
    bloquea(tmp_path, {**reserva(A), **cambio})


def test_rechaza_registro_nuevo_sin_marca_de_tipo_no_se_toma_por_historico(tmp_path):  # 9
    linea = reserva(A)
    del linea["tipo"]  # conserva intento_id/estado pendiente...: es un registro nuevo mal formado, no un histórico
    bloquea(tmp_path, linea)
    linea2 = historico()
    linea2["estado_terminal"] = "exitoso"
    bloquea(tmp_path, linea2)


@pytest.mark.parametrize("terminal,estado", [("exitoso", "error_timeout"), ("fallido", "ok"), ("cancelado", "ok"),
                                             ("cancelado", "error_timeout"), ("desconocido", "ok"), ("fallido", "error_cancelado"),
                                             ("raro", "error_x"), ("exitoso", "pendiente"), ("fallido", "pendiente")])
def test_rechaza_contradiccion_entre_estado_inicial_y_terminal(tmp_path, terminal, estado):
    bloquea(tmp_path, reserva(A), resultado(A, terminal, estado))


def test_rechaza_resultado_con_intento_id_ausente_o_invalido(tmp_path):
    linea = resultado(A)
    del linea["intento_id"]
    bloquea(tmp_path, reserva(A), linea)
    bloquea(tmp_path, reserva(A), {**resultado(A), "intento_id": None})


def test_el_evento_de_resultado_exige_intento_id():
    with pytest.raises(ValueError):
        EventoUso(request_id="r", cotizacion_id="c", grupo_id="g", rol="primario", modelo_solicitado=QWEN, estado="ok")


# --- el libro se valida completo, no solo la cotización consultada -------------------------------------------------


def test_inconsistencia_de_otra_cotizacion_tambien_bloquea(tmp_path):  # 13
    bloquea(tmp_path, reserva(A, cotizacion_id="COT-1"), reserva(B, cotizacion_id="COT-2"),
            resultado(B, cotizacion_id="COT-2", modelo_solicitado=GEMINI), cot="COT-1")


def test_se_revalida_en_cada_reserva_si_el_archivo_se_altera_despues(tmp_path):
    ctl = ControlesIA(RegistroUso(tmp_path / "usage.jsonl"))
    r1 = ReservaUso(request_id="r", cotizacion_id="COT-1", grupo_id="g", modelo_solicitado=QWEN, rol="primario")

    async def main():
        await ctl.llamadas.reservar(r1, 5)  # el libro era válido
        with (tmp_path / "usage.jsonl").open("a") as f:  # alguien añade una línea contradictoria de otra cotización
            f.write(json.dumps(resultado(B, cotizacion_id="COT-2")) + "\n")
        with pytest.raises(ErrorProveedor) as e:
            await ctl.llamadas.reservar(ReservaUso(request_id="r", cotizacion_id="COT-1", grupo_id="g", modelo_solicitado=QWEN,
                                                   rol="primario"), 5)
        assert e.value.tipo == "registro_no_confiable"
    asyncio.run(main())


# --- identificadores duplicados al crear reservas --------------------------------------------------------------------


def test_no_se_crea_una_reserva_con_id_duplicado(tmp_path):  # 15
    reg = RegistroUso(tmp_path / "usage.jsonl")
    nueva = ReservaUso(intento_id=A, request_id="r", cotizacion_id="COT-1", grupo_id="g", modelo_solicitado=QWEN, rol="primario")
    asyncio.run(reg.reservar(nueva))
    antes = (tmp_path / "usage.jsonl").read_bytes()
    with pytest.raises(ErrorRegistro):
        asyncio.run(reg.reservar(nueva))
    assert (tmp_path / "usage.jsonl").read_bytes() == antes and reg.confiable is False  # nada se escribió


def test_id_duplicado_a_traves_del_contador_no_llama_al_proveedor(tmp_path):
    ctl = ControlesIA(RegistroUso(tmp_path / "usage.jsonl"))
    nueva = ReservaUso(intento_id=A, request_id="r", cotizacion_id="COT-1", grupo_id="g", modelo_solicitado=QWEN, rol="primario")

    async def main():
        await ctl.llamadas.reservar(nueva, 5)
        with pytest.raises(ErrorProveedor) as e:
            await ctl.llamadas.reservar(nueva, 5)
        assert e.value.tipo == "registro_no_confiable"
    asyncio.run(main())
    assert contar_lineas(tmp_path) == 1


def contar_lineas(tmp_path):
    return len((tmp_path / "usage.jsonl").read_text().splitlines())


def test_un_tipo_desconocido_no_se_interpreta_como_resultado_de_una_reserva_valida(tmp_path):
    bloquea(tmp_path, reserva(A), {**resultado(A), "tipo": "anulacion"})
