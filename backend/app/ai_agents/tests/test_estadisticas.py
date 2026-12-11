"""AI-005: estadísticas de consumo (solo lectura), proyección, CSV y adaptador CT-006. Solo registros temporales y datos ficticios."""

import csv
import io
import json
import re
import threading
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.ai_agents import ct006, estadisticas as est
from app.ai_agents.consumo import ErrorRegistro, EventoUso, RegistroUso, ReservaUso

GEM, QWEN = "google/gemini-3.5-flash-lite", "qwen/qwen3.8-flash"
COT_P2 = "COT-" + "A" * 26
T0 = datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc)  # lunes


def iid():
    return uuid.uuid4().hex


def escribir(ruta, *objs):
    with open(ruta, "a", encoding="utf-8") as f:
        for o in objs:
            d = o if isinstance(o, dict) else o.model_dump(mode="json")
            f.write(json.dumps(d, ensure_ascii=False, separators=(",", ":")) + "\n")


def intento(ruta, *, modelo=GEM, cot="COT-001", ev="ev-1", fecha=T0, estado="exitoso", costo="0.0001", lat=1000, rol="primario",
            retry=False, tin=10, tout=5, trazo=None, ttotal=None, estimado=None, resultado=True, misma=False, razon="minimal"):
    i = iid()
    res = ReservaUso(intento_id=i, request_id="r-" + i[:6], cotizacion_id=cot, grupo_id="g", evidencia_id=ev, modelo_solicitado=modelo,
                     rol=rol, fecha_utc=fecha.isoformat(), reintento_tecnico=retry,
                     intento_llamada=2 if retry else 1)
    escribir(ruta, res)
    if resultado:
        terminal = {"exitoso": "ok", "fallido": "error_http", "cancelado": "error_cancelado", "desconocido": "error_timeout"}[estado]
        ev_ = EventoUso(intento_id=i, estado_terminal=estado, request_id=res.request_id, cotizacion_id=cot, grupo_id="g", evidencia_id=ev,
                        fecha_utc=(fecha + timedelta(seconds=2)).isoformat(), rol=rol, modelo_solicitado=modelo, estado=terminal,
                        reintento_tecnico=retry, intento_llamada=2 if retry else 1, tokens_entrada=tin, tokens_salida=tout, tokens_razonamiento=trazo, tokens_total=ttotal,
                        latencia_ms=lat, costo_reportado_usd=Decimal(costo) if costo is not None else None,
                        costo_estimado_usd=Decimal(estimado) if estimado is not None else None,
                        razonamiento_solicitado=razon, misma_imagen_ya_analizada=misma)
        escribir(ruta, ev_)
    return i


@pytest.fixture
def reg(tmp_path):
    return RegistroUso(tmp_path / "usage.jsonl")


def stats(reg, **kw):
    return est.estadisticas(reg, **kw)


def test_registro_vacio_o_inexistente(reg):
    d = stats(reg)
    r = d["resumen"]
    assert r["intentos_reservados"] == 0 and r["costo"]["conocido_usd"] == "0" and r["costo"]["costo_completo"] is True
    assert r["latencia_ms"]["promedio"] is None and r["costo_medio_por_analisis_usd"] is None and d["por_modelo"] == {}
    assert d["tipo"] == "historico" and "clientes_unicos" in d["no_disponible"]


def test_reserva_y_resultado_cuentan_un_solo_intento(reg):
    intento(reg.ruta)
    r = stats(reg)["resumen"]
    assert r["intentos_reservados"] == 1 and r["analisis_exitosos"] == 1 and r["tokens"]["entrada"] == 10


def test_reserva_pendiente_no_es_llamada_confirmada(reg):
    intento(reg.ruta, resultado=False)
    r = stats(reg)["resumen"]
    assert r["reservas_pendientes"] == 1 and r["analisis_exitosos"] == 0 and r["costo"]["intentos_con_costo_desconocido"] == 1
    assert r["costo"]["costo_completo"] is False and r["latencia_ms"]["muestra"] == 0


def test_estados_terminales_y_reintentos(reg):
    intento(reg.ruta)
    intento(reg.ruta, estado="fallido", costo=None)
    intento(reg.ruta, estado="cancelado", costo=None)
    intento(reg.ruta, estado="desconocido", costo=None, retry=True)
    r = stats(reg)["resumen"]
    assert (r["analisis_exitosos"], r["intentos_fallidos"], r["cancelaciones"], r["resultados_desconocidos"]) == (1, 1, 1, 1)
    assert r["reintentos_tecnicos"] == 1 and r["intentos_reservados"] == 4


def test_costo_desconocido_no_es_cero(reg):
    intento(reg.ruta, costo="0.0002")
    intento(reg.ruta, costo=None)
    c = stats(reg)["resumen"]["costo"]
    assert c["conocido_usd"] == "0.0002" and c["intentos_con_costo_desconocido"] == 1 and c["costo_completo"] is False


def test_costo_reportado_y_estimado_no_se_suman_en_el_mismo_intento(reg):
    intento(reg.ruta, costo="0.0003", estimado="0.0009")
    intento(reg.ruta, costo=None, estimado="0.0005")
    c = stats(reg)["resumen"]["costo"]
    assert c["reportado_usd"] == "0.0003" and c["estimado_usd"] == "0.0005" and c["conocido_usd"] == "0.0008"


def test_precision_decimal_exacta(reg):
    for _ in range(3):
        intento(reg.ruta, costo="0.0000000123456789")
    assert stats(reg)["resumen"]["costo"]["reportado_usd"] == "0.0000000370370367"


def test_tokens_razonamiento_no_se_suman_otra_vez(reg):
    intento(reg.ruta, tin=100, tout=50, trazo=30)  # sin total: entrada + salida
    intento(reg.ruta, tin=10, tout=5, trazo=2, ttotal=99)  # total informado manda
    t = stats(reg)["resumen"]["tokens"]
    assert t["total"] == 150 + 99 and t["salida"] == 55 and t["razonamiento_incluido_en_salida"] == 32


def test_tokens_desconocidos_no_son_cero(reg):
    intento(reg.ruta, tin=None, tout=None)
    t = stats(reg)["resumen"]["tokens"]
    assert t["total"] == 0 and t["intentos_sin_tokens"] == 1


def test_latencia_promedio_min_max_y_p95(reg):
    for ms in range(100, 2100, 100):  # 20 valores 100..2000
        intento(reg.ruta, lat=ms)
    intento(reg.ruta, estado="fallido", lat=99999, costo=None)  # no cuenta
    l = stats(reg)["resumen"]["latencia_ms"]
    assert (l["muestra"], l["minima"], l["maxima"], l["promedio"], l["p95"]) == (20, 100, 2000, 1050, 1900)
    assert est.p95([7]) == 7 and est.p95([]) is None


def test_fotografias_repetidas_cotizaciones_y_revisiones(reg):
    intento(reg.ruta, cot="COT-001", ev="ev-a")
    intento(reg.ruta, cot="COT-001", ev="ev-a", modelo=QWEN, rol="revision", misma=True)
    intento(reg.ruta, cot="COT-001", ev="ev-b", retry=True, misma=True)  # reintento técnico no es revisión
    intento(reg.ruta, cot="COT-LAB-9", ev=None)
    r = stats(reg)["resumen"]
    assert r["fotografias_identificables"] == 2 and r["intentos_sin_evidencia_id"] == 1 and r["revisiones_de_fotografia"] == 1
    assert r["cotizaciones_analizadas"] == 2 and r["cotizaciones_de_laboratorio"] == 1


def test_agrupacion_por_modelo_rol_y_razonamiento(reg):
    intento(reg.ruta, modelo=GEM)
    intento(reg.ruta, modelo=QWEN, rol="revision", razon="none", costo="0.001")
    d = stats(reg)
    assert set(d["por_modelo"]) == {GEM, QWEN} and set(d["por_rol"]) == {"primario", "revision"}
    assert set(d["por_razonamiento"]) == {"minimal", "none"}
    assert stats(reg, modelo=QWEN)["resumen"]["intentos_reservados"] == 1


def test_periodos_dia_semana_mes_y_intervalo_utc(reg):
    intento(reg.ruta, fecha=datetime(2026, 12, 7, 23, 59, tzinfo=timezone.utc))
    intento(reg.ruta, fecha=datetime(2026, 12, 9, 0, 0, tzinfo=timezone.utc))
    intento(reg.ruta, fecha=datetime(2026, 12, 14, 8, 0, tzinfo=timezone.utc))
    intento(reg.ruta, fecha=datetime(2027, 1, 2, 8, 0, tzinfo=timezone.utc))
    assert list(stats(reg, periodo="dia")["por_periodo"]) == ["2026-12-07", "2026-12-09", "2026-12-14", "2027-01-02"]
    assert list(stats(reg, periodo="semana")["por_periodo"]) == ["2026-12-07", "2026-12-14", "2026-12-28"]
    assert list(stats(reg, periodo="mes")["por_periodo"]) == ["2026-12", "2027-01"]
    assert list(stats(reg, periodo="todo")["por_periodo"]) == ["todo"]
    assert stats(reg, desde=date(2026, 12, 8), hasta=date(2026, 12, 9))["resumen"]["intentos_reservados"] == 1  # hasta inclusivo
    assert stats(reg, desde=date(2026, 12, 7), hasta=date(2026, 12, 7))["resumen"]["intentos_reservados"] == 1
    with pytest.raises(est.ParametroInvalido):
        stats(reg, periodo="anio")
    with pytest.raises(est.ParametroInvalido):
        stats(reg, desde=date(2026, 12, 9), hasta=date(2026, 12, 1))
    with pytest.raises(est.ParametroInvalido):
        est.parsear_fecha("12/12/2026", "desde")


def test_el_filtro_usa_la_fecha_de_la_reserva(reg):
    intento(reg.ruta, fecha=datetime(2026, 12, 7, 23, 59, 59, tzinfo=timezone.utc))  # el resultado cae el día 8
    assert stats(reg, desde=date(2026, 12, 7), hasta=date(2026, 12, 7))["resumen"]["analisis_exitosos"] == 1


HIST = {"cotizacion_id": "COT-OLD", "fecha_utc": "2026-12-01T10:00:00+00:00", "modelo_solicitado": "m", "rol": "primario",
        "estado": "ok", "tokens_entrada": 4, "tokens_salida": 2, "latencia_ms": 500, "costo_reportado_usd": "0.00001", "evidencia_id": "ev-x"}


def test_registros_historicos_siguen_siendo_compatibles(reg):
    escribir(reg.ruta, HIST, {**HIST, "estado": "error_timeout", "costo_reportado_usd": None, "evidencia_id": None})
    d = stats(reg)
    r = d["resumen"]
    assert r["intentos_reservados"] == 2 and r["analisis_exitosos"] == 1 and r["resultados_desconocidos"] == 1
    assert r["fotografias_identificables"] == 1 and r["intentos_sin_evidencia_id"] == 1  # sin evidencia: no se asumen fotos únicas
    assert (reg.ruta.read_text().count("\n")) == 2  # no se modificó nada


def test_libro_inconsistente_da_error_sin_bloquear_el_registro(reg):
    intento(reg.ruta)
    with open(reg.ruta, "a") as f:
        f.write("esto no es json\n")
    with pytest.raises(ErrorRegistro):
        stats(reg)
    assert reg.confiable is True  # leer estadísticas nunca bloquea las llamadas reales
    antes = reg.ruta.read_bytes()
    with pytest.raises(ErrorRegistro):
        stats(reg)
    assert reg.ruta.read_bytes() == antes


def test_resultado_sin_reserva_es_inconsistente(reg):
    i = intento(reg.ruta)
    lineas = reg.ruta.read_text().splitlines()
    reg.ruta.write_text(lineas[1] + "\n")  # solo el resultado
    with pytest.raises(ErrorRegistro):
        stats(reg)
    assert i


def test_lecturas_concurrentes_con_escrituras_no_detectan_corrupcion(reg):
    import asyncio

    errores, parar = [], threading.Event()

    def leer():
        while not parar.is_set():
            try:
                est.estadisticas(reg)
            except Exception as exc:  # noqa: BLE001
                errores.append(repr(exc))
                return

    hilos = [threading.Thread(target=leer) for _ in range(3)]
    for h in hilos:
        h.start()

    async def escribir_muchos():
        for n in range(60):
            r = ReservaUso(cotizacion_id="COT-C", request_id=f"r{n}", grupo_id="g", evidencia_id=f"e{n}", modelo_solicitado=GEM, rol="primario")
            await reg.reservar(r)
            await reg.registrar_resultado(EventoUso(intento_id=r.intento_id, estado_terminal="exitoso", request_id=r.request_id,
                                                    cotizacion_id="COT-C", grupo_id="g", evidencia_id=f"e{n}", fecha_utc=r.fecha_utc,
                                                    rol="primario", modelo_solicitado=GEM, estado="ok", costo_reportado_usd=Decimal("0.0001")))

    asyncio.run(escribir_muchos())
    parar.set()
    for h in hilos:
        h.join(5)
    assert errores == [] and est.estadisticas(reg)["resumen"]["analisis_exitosos"] == 60


# --- proyección ------------------------------------------------------------------------------------------------------


def llenar(reg, n, modelo, costo):
    for k in range(n):
        intento(reg.ruta, modelo=modelo, costo=costo, ev=f"{modelo[:3]}{k}")


def proy(reg, **kw):
    base = dict(cotizaciones=100, fotos_por_cotizacion=Decimal(3), modelo=GEM, revision_pct=Decimal(0), modelo_revision=None)
    return est.proyectar(reg, **{**base, **kw})


def test_proyeccion_sin_datos_suficientes_no_proyecta(reg):
    llenar(reg, 4, GEM, "0.001")
    p = proy(reg)
    assert p["disponible"] is False and "proyeccion" not in p and p["tipo"] == "proyeccion_hipotetica" and p["muestras"][GEM] == 4
    assert proy(RegistroUso(reg.ruta.parent / "otro.jsonl"))["disponible"] is False


def test_proyeccion_formulas_con_revision(reg):
    llenar(reg, 40, GEM, "0.001")
    llenar(reg, 40, QWEN, "0.004")
    p = proy(reg, revision_pct=Decimal(25), modelo_revision=QWEN)
    q = p["proyeccion"]
    assert p["disponible"] and p["avisos"] == [] and p["muestras"] == {GEM: 40, QWEN: 40}
    assert Decimal(q["costo_principal_por_fotografia_usd"]) == Decimal("0.001")
    assert Decimal(q["costo_revision_por_fotografia_usd"]) == Decimal("0.001")  # 0,004 × 25 %
    assert Decimal(q["costo_por_fotografia_usd"]) == Decimal("0.002")
    assert Decimal(q["costo_por_cotizacion_usd"]) == Decimal("0.006")
    assert Decimal(q["costo_total_usd"]) == Decimal("0.6") and Decimal(q["costo_adicional_revisiones_usd"]) == Decimal("0.3")


def test_proyeccion_advierte_muestra_pequena_y_ignora_fallidos(reg):
    llenar(reg, 6, GEM, "0.002")
    intento(reg.ruta, estado="fallido", costo="9", ev="x")
    p = proy(reg)
    assert p["disponible"] and any("pequeña" in a for a in p["avisos"]) and any("no exitosas" in a for a in p["avisos"])
    assert p["costo_medio_por_analisis_usd"][GEM] == "0.002000000000"


def test_proyeccion_valida_entradas(reg):
    for kw in ({"cotizaciones": 0}, {"fotos_por_cotizacion": Decimal(0)}, {"revision_pct": Decimal(101)}, {"revision_pct": Decimal(10)}):
        with pytest.raises(est.ParametroInvalido):
            proy(reg, **kw)


def test_proyeccion_no_toca_el_registro(reg):
    llenar(reg, 6, GEM, "0.002")
    antes = reg.ruta.read_bytes()
    proy(reg)
    assert reg.ruta.read_bytes() == antes


# --- CSV -------------------------------------------------------------------------------------------------------------


def test_csv_agregado_sin_datos_sensibles(reg):
    intento(reg.ruta, ev="ev-secreta", cot="COT-PRIVADA", lat=100)
    intento(reg.ruta, ev="ev-2", costo=None, estado="fallido")
    intento(reg.ruta, modelo=QWEN, costo="0.002", lat=300)
    texto = est.csv_agregado(reg, periodo="mes")
    filas = list(csv.DictReader(io.StringIO(texto)))
    assert tuple(filas[0]) == est.CAMPOS_CSV and len(filas) == 2
    g = next(f for f in filas if f["modelo"] == GEM)
    assert (g["periodo"], g["intentos"], g["analisis_exitosos"], g["intentos_costo_desconocido"], g["latencia_p95_ms"]) == ("2026-12", "2", "1", "1", "100")
    for prohibido in ("ev-secreta", "COT-PRIVADA", "intento_id", "request_id"):
        assert prohibido not in texto


def test_csv_neutraliza_formulas_y_vacio_solo_tiene_cabecera(reg):
    assert est.csv_agregado(reg).strip() == ",".join(est.CAMPOS_CSV)
    intento(reg.ruta, modelo="=cmd|' /C calc'!A0")
    assert "'=cmd" in est.csv_agregado(reg)  # (ampliado en COR-006)


# --- adaptador CT-006 ------------------------------------------------------------------------------------------------


def libro_de(reg):
    return reg.leer_libro()


def test_ct006_usa_intento_id_como_request_id_y_no_duplica_reserva_y_resultado(reg):
    a = intento(reg.ruta, cot=COT_P2)
    ts = ct006.transformar_libro(libro_de(reg))
    assert len(ts) == 1 and ts[0].estado == "exportable_con_perdidas" and ts[0].evento["request_id"] == a
    assert ct006.transformar_libro(libro_de(reg))[0].evento == ts[0].evento  # estable
    assert set(ts[0].evento) == ct006.CAMPOS_CT006 and ts[0].evento["simulado"] is False


def test_ct006_reintentos_tienen_ids_independientes(reg):
    a = intento(reg.ruta, cot=COT_P2)
    b = intento(reg.ruta, cot=COT_P2, retry=True)
    ids = [t.evento["request_id"] for t in ct006.transformar_libro(libro_de(reg))]
    assert sorted(ids) == sorted([a, b]) and len(set(ids)) == 2


def test_ct006_costo_origen_y_desconocido_no_es_cero(reg):
    intento(reg.ruta, cot=COT_P2, costo="0.0002")
    intento(reg.ruta, cot=COT_P2, costo=None, estimado="0.0004")
    intento(reg.ruta, cot=COT_P2, costo=None)
    por_costo = {t.evento["costo_estimado_usd"]: t.evento["version_tarifa"] for t in ct006.transformar_libro(libro_de(reg))}
    assert por_costo[Decimal("0.0002")] == "reportado:openrouter"
    assert por_costo[Decimal("0.0004")] == "estimado@sin_version"
    assert None in por_costo and Decimal(0) not in por_costo
    assert "costo_reportado_en_costo_estimado_usd_con_origen_en_version_tarifa" in next(
        t for t in ct006.transformar_libro(libro_de(reg)) if t.evento and t.evento["costo_estimado_usd"] == Decimal("0.0002")).motivos


def test_ct006_omite_reservas_pendientes_laboratorio_y_cotizaciones_no_vinculables(reg):
    intento(reg.ruta, cot=COT_P2, resultado=False)
    intento(reg.ruta, cot="COT-LAB-001")
    intento(reg.ruta, cot="COT-001")
    ts = ct006.transformar_libro(libro_de(reg))
    assert {t.estado for t in ts} == {"omitido"}
    assert sorted(m for t in ts for m in t.motivos) == ["cotizacion_no_vinculable_en_p2", "experimento_de_laboratorio", "reserva_pendiente_sin_resultado"]
    assert all(t.evento is None for t in ts)


def test_ct006_incompatibilidad_por_precision_decimal(reg):
    intento(reg.ruta, cot=COT_P2, costo="0.000000012345")  # 12 decimales; Numeric(14,8) de P2 redondearía
    intento(reg.ruta, cot=COT_P2, costo="0.00000001")
    ts = ct006.transformar_libro(libro_de(reg))
    assert sorted(t.estado for t in ts) == ["exportable_con_perdidas", "incompatible"]
    assert next(t for t in ts if t.estado == "incompatible").motivos == ["precision_decimal_mayor_a_8_decimales"]


def test_ct006_perdidas_explicitas_y_estado_terminal(reg):
    intento(reg.ruta, cot=COT_P2, estado="desconocido", costo=None)
    t = ct006.transformar_libro(libro_de(reg))[0]
    assert t.estado == "exportable_con_perdidas"
    assert "rol" in t.perdidas and "evidencia_id" in t.perdidas
    assert t.evento["estado"] == "error_timeout" and "estado_terminal_solo_distinguible_por_el_texto_de_estado" in t.motivos


def test_ct006_historicos_reciben_id_determinista(reg):
    escribir(reg.ruta, {**HIST, "cotizacion_id": COT_P2}, {**HIST, "cotizacion_id": COT_P2, "latencia_ms": 600})
    a = [t.evento["request_id"] for t in ct006.transformar_libro(libro_de(reg))]
    b = [t.evento["request_id"] for t in ct006.transformar_libro(libro_de(reg))]
    assert a == b and len(set(a)) == 2 and all(x.startswith("legado-") and len(x) <= 100 for x in a)


class Destino:
    def __init__(self):
        self.eventos = []

    def registrar(self, evento):
        self.eventos.append(evento)


def test_exportar_solo_envia_lo_exportable_y_no_hace_nada_por_si_solo(reg):
    intento(reg.ruta, cot=COT_P2)
    intento(reg.ruta, cot="COT-LAB-1")
    d = Destino()
    r = ct006.exportar(libro_de(reg), d)  # por defecto no se envían eventos con pérdidas
    assert d.eventos == [] and r.omitidos == 1 and r.con_perdidas == 1 and r.enviados == 0
    r = ct006.exportar(libro_de(reg), d, permitir_perdidas=True)
    assert r.enviados == 1 and len(d.eventos) == 1 and d.eventos[0]["cotizacion_id"] == COT_P2


def test_el_adaptador_no_depende_de_sqlalchemy_ni_modifica_el_contrato_de_p2():
    import app.ai_agents.ct006 as m
    import app.ai_agents.estadisticas as e
    for mod in (m, e):
        fuente = open(mod.__file__, encoding="utf-8").read()
        assert not re.search(r"^\s*(import|from)\s+(sqlalchemy|psycopg|app\.services|app\.models)", fuente, re.M)


# --- COR-004: identificadores históricos ---------------------------------------------------------------------------


def ids(reg, **_):
    return [t.evento["request_id"] for t in ct006.transformar_libro(libro_de(reg)) if t.evento]


def test_cor004_lineas_historicas_identicas_tienen_ids_distintos(reg):
    linea = {**HIST, "cotizacion_id": COT_P2}
    escribir(reg.ruta, linea, linea, linea)
    a = ids(reg)
    assert len(a) == 3 and len(set(a)) == 3
    assert a == ids(reg)  # determinista entre lecturas
    assert all(re.fullmatch(r"legado-[0-9a-f]{32}-[123]", x) and len(x) <= 100 for x in a)
    assert a[0].split("-")[1] == a[1].split("-")[1]  # mismo contenido, distinta ocurrencia
    assert reg.ruta.read_text().count("\n") == 3  # no se modifica el libro


def test_cor004_ids_estables_al_anadir_registros_y_ante_filtros(reg):
    linea = {**HIST, "cotizacion_id": COT_P2}
    otra = {**HIST, "cotizacion_id": COT_P2, "latencia_ms": 7}
    escribir(reg.ruta, linea, otra, linea)
    antes = {t.intento_id: t.evento["request_id"] for t in ct006.transformar_libro(libro_de(reg))}
    nuevo = intento(reg.ruta, cot=COT_P2)  # formato nuevo al final
    escribir(reg.ruta, linea)  # y otra línea histórica idéntica al final
    despues = ct006.transformar_libro(libro_de(reg))
    por_id = [t.evento["request_id"] for t in despues if t.evento]
    assert set(antes.values()) <= set(por_id) and len(set(por_id)) == len(por_id) == 5
    assert nuevo in por_id  # el formato nuevo conserva su intento_id
    # los filtros de estadísticas no alteran los ids: se calculan siempre sobre el libro completo
    est.estadisticas(reg, modelo=GEM, desde=date(2026, 12, 1), hasta=date(2026, 12, 1))
    assert [t.evento["request_id"] for t in ct006.transformar_libro(libro_de(reg)) if t.evento] == por_id


def test_cor004_distinto_contenido_distinto_id_y_formato_nuevo_intacto(reg):
    a = intento(reg.ruta, cot=COT_P2)
    escribir(reg.ruta, {**HIST, "cotizacion_id": COT_P2}, {**HIST, "cotizacion_id": COT_P2, "estado": "error_http"})
    r = ids(reg)
    assert a in r and len(set(r)) == 3


# --- COR-005: proyección ---------------------------------------------------------------------------------------------


def test_cor005_cobertura_incompleta_y_costos_estimados(reg):
    llenar(reg, 6, GEM, "0.002")
    for k in range(2):
        intento(reg.ruta, costo=None, estimado="0.004", ev=f"est{k}")  # estimados
    for k in range(2):
        intento(reg.ruta, costo=None, ev=f"nc{k}")  # sin costo
    p = proy(reg)
    m = p["modelos"][GEM]
    assert (m["analisis_exitosos"], m["exitosos_con_costo_conocido"], m["exitosos_con_costo_desconocido"]) == (10, 8, 2)
    assert (m["costos_reportados"], m["costos_estimados"], m["cobertura_costos_pct"]) == (6, 2, 80.0)
    assert any("Cobertura de costos incompleta" in a and "80.0" in a for a in p["avisos"])
    assert any("estimados" in a for a in p["avisos"])
    assert not any("supera" in a or "mayor" in a.lower() for a in p["avisos"])  # no afirma un mínimo del costo real


def test_cor005_costo_por_llamada_vs_por_fotografia_y_supuesto(reg):
    llenar(reg, 40, GEM, "0.002")
    q = proy(reg, fotos_por_cotizacion=Decimal(4))
    assert "Una llamada principal por fotografía" in q["supuesto"] and "reintentos" in q["supuesto"]
    py = q["proyeccion"]
    assert Decimal(py["costo_promedio_por_llamada_exitosa_usd"]) == Decimal("0.002")
    assert Decimal(py["costo_por_fotografia_usd"]) == Decimal("0.002")  # sin revisiones: 1 llamada por foto
    assert Decimal(py["costo_por_cotizacion_usd"]) == Decimal("0.008") and Decimal(py["costo_revision_por_fotografia_usd"]) == 0
    assert Decimal(py["costo_adicional_revisiones_usd"]) == 0 and q["avisos"] == []


def test_cor005_advierte_reintentos_y_fallos_facturables_no_contemplados(reg):
    llenar(reg, 40, GEM, "0.002")
    intento(reg.ruta, retry=True, ev="r1")
    intento(reg.ruta, estado="fallido", costo="0.001", ev="f1")
    intento(reg.ruta, estado="cancelado", costo=None, ev="c1")
    p = proy(reg)
    aviso = next(a for a in p["avisos"] if "reintentos técnicos" in a)
    assert "1 reintentos técnicos y 2 llamadas no exitosas" in aviso and "no los incluye" in aviso
    assert p["modelos"][GEM]["llamadas_no_exitosas_en_historial"] == 2


def test_cor005_modelo_de_revision_igual_al_principal(reg):
    llenar(reg, 40, GEM, "0.004")
    p = proy(reg, revision_pct=Decimal(50), modelo_revision=GEM)
    assert p["disponible"] and list(p["modelos"]) == [GEM]
    assert Decimal(p["proyeccion"]["costo_por_fotografia_usd"]) == Decimal("0.006")
    assert Decimal(p["proyeccion"]["costo_adicional_revisiones_usd"]) == Decimal("0.004") * Decimal("0.5") * 300


def test_cor005_sin_revisiones_no_exige_ni_evalua_el_modelo_de_revision(reg):
    llenar(reg, 40, GEM, "0.002")
    p = proy(reg, revision_pct=Decimal(0), modelo_revision=QWEN)  # QWEN sin datos: irrelevante
    assert p["disponible"] and list(p["modelos"]) == [GEM] and p["entradas"]["modelo_revision"] is None


def test_cor005_cada_modelo_usado_exige_su_propia_muestra_minima(reg):
    llenar(reg, 40, GEM, "0.002")
    llenar(reg, 4, QWEN, "0.004")
    p = proy(reg, revision_pct=Decimal(10), modelo_revision=QWEN)
    assert p["disponible"] is False and "proyeccion" not in p and QWEN in p["avisos"][0] and "mínimo 5" in p["avisos"][0]


def test_cor005_cinco_con_costo_conocido_alcanzan_pero_los_sin_costo_no_cuentan(reg):
    llenar(reg, 4, GEM, "0.002")
    for k in range(3):
        intento(reg.ruta, costo=None, ev=f"s{k}")
    assert proy(reg)["disponible"] is False
    intento(reg.ruta, costo="0.002", ev="ok5")
    assert proy(reg)["disponible"] is True


# --- COR-006: CSV --------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("peligroso", ["=1+1", "+1", "-1+2", "@SUM(A1)", " =1+1", "\t=1+1", "\r=1", "  \t@x", "\x00=1", "\x0b-2", "\u00a0+3",
                                         "\ufeff=1", "\u200b@a"])
def test_cor006_neutraliza_formulas_incluso_con_espacios_y_controles(peligroso):
    r = est._seguro(peligroso)
    assert r == "'" + peligroso


@pytest.mark.parametrize("seguro", ["qwen/qwen3.8-flash", "google/gemini-3.5-flash-lite", "2026-12", "todo", "a=b", "x+y", "", " modelo"])
def test_cor006_no_altera_texto_legitimo(seguro):
    assert est._seguro(seguro) == seguro


def test_cor006_no_modifica_numeros_ni_valores_numericos_del_csv(reg):
    assert est._seguro(5) == 5 and est._seguro(None) is None and est._seguro(Decimal("-1")) == Decimal("-1")
    intento(reg.ruta, modelo="  =HYPERLINK(1)", costo="0.0001", lat=250)
    fila = next(csv.DictReader(io.StringIO(est.csv_agregado(reg))))
    assert fila["modelo"].startswith("'") and fila["modelo"].lstrip("' ") == "=HYPERLINK(1)"  # el modelo se normaliza al guardarse
    assert fila["costo_reportado_usd"] == "0.0001" and fila["latencia_promedio_ms"] == "250" and fila["intentos"] == "1"


# --- COR-006.1: prefijos Unicode ---------------------------------------------------------------------------------------

import sys
import unicodedata

_CATS = {"Zs", "Zl", "Zp", "Cc", "Cf"}
_PREFIJOS = [chr(c) for c in range(sys.maxunicode + 1) if unicodedata.category(chr(c)) in _CATS or chr(c).isspace()]


@pytest.mark.parametrize("c", ["\u2003", "\u3000", "\u202f", "\u2060"])  # los cuatro de Codex
def test_cor0061_los_cuatro_caracteres_reportados(c):
    for f in ("=1+1", "+1", "-1", "@A1"):
        assert est._seguro(c + f) == "'" + c + f


@pytest.mark.parametrize("c", ["\u2002", "\u2007", "\u2028", "\u2029", "\u200b", "\u200d", "\u00ad", "\u180e", "\u2066", "\u061c", "\x85", "\x1f", "\x7f"])
def test_cor0061_otras_categorias_relevantes(c):
    assert est._seguro(c + "=1") == "'" + c + "=1"


def test_cor0061_combinaciones_de_varios_prefijos_y_los_cuatro_indicadores():
    for ind in "=+-@":
        assert est._seguro(" \u2003\u3000\u2060\u202f\t\x00\ufeff" + ind + "cmd") == "'" + " \u2003\u3000\u2060\u202f\t\x00\ufeff" + ind + "cmd"
        assert est._seguro("\u2060\u2060" + ind) == "'" + "\u2060\u2060" + ind


@pytest.mark.parametrize("texto", ["\u2003modelo", "\u3000qwen/qwen3.8-flash", "\u2060google", "\u202f2026-12", "\u2003a=b", "\u3000x-y", "solo\u2060", "\u2003", "\u2060\u3000"])
def test_cor0061_texto_legitimo_con_espacios_unicode_no_se_modifica(texto):
    assert est._seguro(texto) == texto


def test_cor0061_numeros_y_campos_numericos_intactos(reg):
    for v in (0, 7, -3, 1.5, Decimal("-0.25"), None, True):
        assert est._seguro(v) == v
    intento(reg.ruta, modelo="\u2060=2+2", costo="0.0001", lat=300)
    fila = next(csv.DictReader(io.StringIO(est.csv_agregado(reg))))
    assert fila["modelo"].startswith("'") and fila["costo_reportado_usd"] == "0.0001" and fila["latencia_p95_ms"] == "300"


def test_cor0061_general_recorre_todo_unicode_de_las_categorias_consideradas():
    assert len(_PREFIJOS) > 100 and "\u2060" in _PREFIJOS and "\u3000" in _PREFIJOS
    fallos = [f"U+{ord(c):04X}" for c in _PREFIJOS for f in "=+-@" if est._seguro(c + f) != "'" + c + f]
    assert fallos == []
    # y el texto legítimo con cualquiera de esos prefijos (sin fórmula detrás) no se altera
    assert [c for c in _PREFIJOS if c not in "\t\r" and est._seguro(c + "a") != c + "a"] == []
