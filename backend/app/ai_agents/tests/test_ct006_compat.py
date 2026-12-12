"""Compatibilidad del adaptador CT-006 con el contrato definitivo de P2 (`origin/feature/backend` @ 664b6a2).

El esquema de referencia es `app/ai_agents/schemas/consumo_p2.py` (réplica contrastada en `test_ct006_validacion.py`) y se simulan las dos reglas de `registrar_consumo_ia` que condicionan al adaptador: redondeo de costos a 8
decimales y reemplazo reserva → resultado. Todo con registros temporales y datos ficticios.
"""

import json
import re
import uuid
from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal

import pytest

from app.ai_agents import ct006
from app.ai_agents.consumo import EventoUso, RegistroUso, ReservaUso
from app.ai_agents.schemas.consumo_p2 import EventoConsumoIA

GEM = "google/gemini-3.5-flash-lite"
COT = "COT-" + "B" * 26
EventoP2 = EventoConsumoIA  # esquema de referencia único (el real de P2 si está integrado; si no, la réplica de 664b6a2)


IDENTIDAD = ("cotizacion_id", "empresa_id", "grupo_id", "simulado", "proveedor", "modelo")


def normalizar(e: EventoP2) -> EventoP2:  # _normalizar de P2
    cambios = {c: getattr(e, c).quantize(Decimal("0.00000001"), ROUND_HALF_UP) for c in ("costo_estimado_usd", "costo_reportado_usd") if getattr(e, c) is not None}
    return e.model_copy(update=cambios)


class P2Simulado:
    """Simula `registrar_consumo_ia`: idempotencia por request_id, 409 con otros datos y reemplazo reserva → resultado."""

    def __init__(self):
        self.filas: dict[str, EventoP2] = {}

    def registrar(self, kwargs: dict) -> EventoP2:
        e = normalizar(EventoP2(**kwargs))
        g = self.filas.get(e.request_id)
        if g is None:
            self.filas[e.request_id] = e
            return e
        if g == e:
            return g
        es_reserva = g.estado == "resultado_desconocido" and g.costo_estimado_usd is None and g.costo_reportado_usd is None
        if es_reserva and e.estado != "resultado_desconocido" and all(getattr(g, c) == getattr(e, c) for c in IDENTIDAD):
            self.filas[e.request_id] = e  # los metadatos del resultado REEMPLAZAN a los de la reserva
            return e
        raise RuntimeError("409 consumo_duplicado")


@pytest.fixture
def reg(tmp_path):
    return RegistroUso(tmp_path / "usage.jsonl")


def escribir(ruta, *objs):
    with open(ruta, "a", encoding="utf-8") as f:
        for o in objs:
            f.write(json.dumps(o if isinstance(o, dict) else o.model_dump(mode="json"), ensure_ascii=False) + "\n")


def ciclo(ruta, *, cot=COT, estado="exitoso", pendiente=False, llamada=1, **kw):
    i = uuid.uuid4().hex
    t0 = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)
    r = ReservaUso(intento_id=i, request_id="sol-1", cotizacion_id=cot, grupo_id="sala-01", evidencia_id="ev-aaa", modelo_solicitado=GEM,
                   rol="primario", fecha_utc=t0.isoformat(), prompt_version="vision-v2",
                   intento_llamada=llamada, reintento_tecnico=llamada == 2)
    escribir(ruta, r)
    if not pendiente:
        estado_p1 = {"exitoso": "ok", "fallido": "error_http", "cancelado": "error_cancelado", "desconocido": "error_timeout"}[estado]
        base = dict(intento_id=i, estado_terminal=estado, request_id="sol-1", cotizacion_id=cot, grupo_id="sala-01", evidencia_id="ev-aaa",
                    fecha_utc=(t0 + timedelta(seconds=3)).isoformat(), rol="primario", modelo_solicitado=GEM, estado=estado_p1,
                    prompt_version="vision-v2", intento_llamada=llamada, reintento_tecnico=llamada == 2, imagenes=1, latencia_ms=900, tokens_entrada=100, tokens_salida=40, tokens_razonamiento=10,
                    tokens_total=140, modelo_devuelto="google/gemini-3.5-flash-lite-2026", proveedor_inferencia="Google AI Studio",
                    generation_id="gen-xyz", http_status=200, razonamiento_solicitado="minimal",
                    costo_reportado_usd=Decimal("0.000123456789"), costo_estimado_usd=Decimal("0.0002"), tarifas_fuente="tabla", tarifas_version="2026-12")
        escribir(ruta, EventoUso(**{**base, **kw}))
    return i


def t(reg):
    return ct006.transformar_libro(reg.leer_libro())


def test_el_evento_exportado_cumple_el_contrato_de_p2(reg):
    i = ciclo(reg.ruta)
    [x] = t(reg)
    e = EventoP2(**x.evento)  # sin campos de más, límites y patrones
    assert x.estado == "exportable" and e.request_id == i and set(x.evento) == ct006.CAMPOS_CT006
    assert (e.proveedor, e.modelo, e.grupo_id, e.estado, e.simulado, e.empresa_id) == ("openrouter", GEM, "sala-01", "ok", False, "demo")
    assert (e.tokens_entrada, e.tokens_salida, e.tokens_razonamiento, e.imagenes, e.latencia_ms) == (100, 40, 10, 1, 900)


def test_dos_costos_conservan_origen_y_redondeo_half_up_a_ocho_decimales(reg):
    ciclo(reg.ruta)
    [x] = t(reg)
    assert x.evento["costo_reportado_usd"] == Decimal("0.00012346") and x.evento["costo_estimado_usd"] == Decimal("0.0002")
    assert "costo_redondeado_a_8_decimales_half_up" in x.avisos
    m = x.evento["metadatos"]
    assert m["costo_reportado_original_usd"] == "0.000123456789" and "costo_estimado_original_usd" not in m and m["origen_costo"] == "reportado"
    assert x.evento["version_tarifa"] == "2026-12" and m["tarifas_fuente"] == "tabla"
    # el JSONL conserva la precisión original
    assert "0.000123456789" in reg.ruta.read_text()


@pytest.mark.parametrize("valor,esperado", [("0.000000005", "0.00000001"), ("0.000000004", "0"), ("0.123456785", "0.12345679")])
def test_redondeo_half_up_exacto(reg, valor, esperado):
    ciclo(reg.ruta, costo_reportado_usd=Decimal(valor), costo_estimado_usd=None)
    [x] = t(reg)
    assert x.evento["costo_reportado_usd"] == Decimal(esperado)


def test_costos_desconocidos_son_null_y_no_se_inventan_tokens_ni_imagenes(reg):
    ciclo(reg.ruta, estado="desconocido", costo_reportado_usd=None, costo_estimado_usd=None, tokens_entrada=None, tokens_salida=None,
          tokens_razonamiento=None, tokens_total=None, imagenes=0, latencia_ms=None, tarifas_fuente=None, tarifas_version=None)
    [x] = t(reg)
    e = x.evento
    assert e["costo_reportado_usd"] is None and e["costo_estimado_usd"] is None and e["tokens_entrada"] is None and e["imagenes"] == 0
    assert e["estado"] == "error_timeout" and e["version_tarifa"] is None and x.evento["metadatos"]["origen_costo"] == "desconocido"
    assert "tokens_total" not in e["metadatos"] and x.estado == "exportable"
    EventoP2(**e)


def test_reserva_pendiente_se_exporta_como_resultado_desconocido_sin_inventar_nada(reg):
    i = ciclo(reg.ruta, pendiente=True)
    [x] = t(reg)
    e, m = x.evento, x.evento["metadatos"]
    assert x.estado == "exportable" and e["request_id"] == i and e["estado"] == "resultado_desconocido"
    assert e["costo_reportado_usd"] is None and e["costo_estimado_usd"] is None and e["tokens_entrada"] is None and e["latencia_ms"] is None and e["imagenes"] == 0
    # P2 la contará como fallida; aquí queda su naturaleza real
    assert m["estado_local"] == "reserva_pendiente" and m["peticion_http_confirmada"] is False and "estado_terminal" not in m
    EventoP2(**e)


def test_reserva_y_resultado_comparten_identidad_y_p2_reemplaza_metadatos(reg):
    ciclo_id = ciclo(reg.ruta, pendiente=True)
    [pend] = t(reg)
    p2 = P2Simulado()
    p2.registrar(pend.evento)
    assert p2.registrar(pend.evento).estado == "resultado_desconocido"  # idempotente
    # llega el resultado del MISMO intento
    t0 = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)
    escribir(reg.ruta, EventoUso(intento_id=ciclo_id, estado_terminal="exitoso", request_id="sol-1", cotizacion_id=COT, grupo_id="sala-01",
                                 evidencia_id="ev-aaa", fecha_utc=(t0 + timedelta(seconds=3)).isoformat(), rol="primario",
                                 modelo_solicitado=GEM, estado="ok", prompt_version="vision-v2", modelo_devuelto="otro/efectivo",
                                 proveedor_inferencia="Prov", imagenes=1, tokens_entrada=5, tokens_salida=2, costo_reportado_usd=Decimal("0.001")))
    [res] = t(reg)
    assert res.evento["request_id"] == pend.evento["request_id"]
    assert all(res.evento[c] == pend.evento[c] for c in IDENTIDAD)  # identidad estable: proveedor/modelo solicitados
    assert res.evento["modelo"] == GEM and res.evento["metadatos"]["modelo_devuelto"] == "otro/efectivo" and res.evento["metadatos"]["proveedor_inferencia"] == "Prov"
    guardado = p2.registrar(res.evento)
    assert guardado.estado == "ok" and guardado.metadatos["peticion_http_confirmada"] is True and "estado_local" in guardado.metadatos
    assert guardado.metadatos["estado_local"] == "exitoso"  # los metadatos del resultado reemplazan a los de la reserva
    assert p2.registrar(res.evento) == guardado  # reintento idéntico: idempotente
    with pytest.raises(RuntimeError, match="409"):
        p2.registrar({**res.evento, "tokens_entrada": 999})


def test_reintentos_tecnicos_son_eventos_independientes(reg):
    a = ciclo(reg.ruta, estado="fallido", costo_reportado_usd=None, costo_estimado_usd=None)
    b = ciclo(reg.ruta, llamada=2)
    xs = t(reg)
    assert sorted(x.evento["request_id"] for x in xs) == sorted([a, b])
    assert {x.evento["request_id"]: x.evento["metadatos"].get("reintento_tecnico") for x in xs}[b] is True


def test_estado_no_compatible_con_el_patron_de_p2_se_normaliza_y_se_conserva(reg):
    i = ciclo(reg.ruta, estado="fallido", estado_terminal="fallido")
    # un estado local con dígitos no pasa el patrón ^[a-z_]+$ de P2
    lineas = [json.loads(l) for l in reg.ruta.read_text().splitlines()]
    lineas[1]["estado"] = "error_http_429"
    reg.ruta.write_text("\n".join(json.dumps(l) for l in lineas) + "\n")
    [x] = t(reg)
    assert x.evento["estado"] == "error" and x.evento["metadatos"]["estado_original"] == "error_http_429" and x.evento["request_id"] == i
    EventoP2(**x.evento)


def test_lista_explicita_de_metadatos_sin_datos_sensibles(reg):
    ciclo(reg.ruta)
    [x] = t(reg)
    m = x.evento["metadatos"]
    assert set(m) <= set(ct006.METADATOS_PERMITIDOS) and len(m) <= 30
    assert all(isinstance(v, (str, int, float, bool)) for v in m.values()) and all(len(v) <= 300 for v in m.values() if isinstance(v, str))
    texto = json.dumps(x.evento, default=str).lower()
    for prohibido in ("sk-or", "bearer", "authorization", "base64", "data:image", "prompt\":", "content"):
        assert prohibido not in texto


def test_experimentos_de_laboratorio_y_cotizaciones_no_vinculables_no_se_exportan(reg):
    ciclo(reg.ruta, cot="COT-LAB-001")
    ciclo(reg.ruta, cot="COT-001")
    xs = t(reg)
    assert [x.estado for x in xs] == ["omitido", "omitido"] and all(x.evento is None for x in xs)
    d = []
    r = ct006.exportar(reg.leer_libro(), type("D", (), {"registrar": lambda self, e: d.append(e)})())
    assert d == [] and r.omitidos == 2


def test_costo_fuera_de_rango_es_incompatible_con_motivo(reg):
    ciclo(reg.ruta, costo_reportado_usd=Decimal("1000000"), costo_estimado_usd=None)
    [x] = t(reg)
    assert x.estado == "incompatible" and x.motivos == ["costo_reportado_usd:fuera_de_rango"] and x.evento is None


def test_historicos_siguen_con_ids_deterministas_y_cumplen_el_contrato(reg):
    linea = {"cotizacion_id": COT, "fecha_utc": "2026-12-01T10:00:00+00:00", "modelo_solicitado": GEM, "rol": "primario", "estado": "ok",
             "tokens_entrada": 4, "tokens_salida": 2, "latencia_ms": 500, "costo_reportado_usd": "0.00001", "evidencia_id": "ev-x", "imagenes": 1,
             "grupo_id": "g1"}
    escribir(reg.ruta, linea, linea)
    xs = t(reg)
    ids = [x.evento["request_id"] for x in xs]
    assert len(set(ids)) == 2 and all(re.fullmatch(r"legado-[0-9a-f]{32}-[12]", i) for i in ids)
    assert ids == [x.evento["request_id"] for x in t(reg)]
    for x in xs:
        EventoP2(**x.evento)
        assert x.evento["metadatos"]["formato_registro"] == "historico"


def test_la_transformacion_es_deterministica_e_idempotente_en_p2(reg):
    ciclo(reg.ruta)
    ciclo(reg.ruta, pendiente=True)
    p2 = P2Simulado()
    for _ in range(3):
        for x in t(reg):
            p2.registrar(x.evento)
    assert len(p2.filas) == 2


def test_las_pruebas_del_agente_no_dependen_de_experiments():
    """Las pruebas de `backend/` solo importan módulos de `backend/` (Docker no incluye `experiments/`)."""
    from pathlib import Path

    carpeta = Path(__file__).parent
    assert (carpeta / "aislamiento_ai.py").exists() and (carpeta / "imagenes_prueba.py").exists()
    for f in carpeta.glob("*.py"):
        fuente = f.read_text(encoding="utf-8")
        assert not re.search(r"^\s*(from|import)\s+(server|asgi_client)\b", fuente, re.M), f.name
        assert not re.search(r"""(["'])[^"'\n]*experiments/ai/lab[^"'\n]*\1""", fuente) or f.name in {"test_ct006_compat.py"}, f.name
