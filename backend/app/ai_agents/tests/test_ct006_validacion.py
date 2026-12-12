"""COR-007: todo evento declarado exportable debe ser aceptado por el esquema de P2; lo que P2 rechazaría es `incompatible`
(con campo y causa, sin exponer el valor), nunca se limpia/recorta en silencio y nunca llega al destino.

Registros temporales y datos ficticios. Las líneas «históricas» (sin `tipo`) se usan como entrada flexible porque no pasan por los
modelos internos de P1 y permiten valores extremos.
"""

import copy
import hashlib
import json
import re
import subprocess
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from app.ai_agents import ct006
from app.ai_agents.consumo import EventoUso, RegistroUso, ReservaUso
from app.ai_agents.schemas import consumo_p2
from app.ai_agents.schemas.consumo_p2 import EventoConsumoIA

COT = "COT-" + "C" * 26
GEM = "google/gemini-3.5-flash-lite"
INT_MAX = 2_147_483_647
BASE_HIST = {"cotizacion_id": COT, "fecha_utc": "2026-12-01T10:00:00+00:00", "modelo_solicitado": GEM, "rol": "primario", "estado": "ok",
             "tokens_entrada": 4, "tokens_salida": 2, "tokens_razonamiento": 1, "latencia_ms": 500, "imagenes": 1,
             "costo_reportado_usd": "0.00001", "evidencia_id": "ev-x", "grupo_id": "g1"}


@pytest.fixture
def reg(tmp_path):
    return RegistroUso(tmp_path / "usage.jsonl")


def hist(reg, **cambios):
    linea = {**BASE_HIST, **cambios}
    with open(reg.ruta, "a", encoding="utf-8") as f:
        f.write(json.dumps({k: v for k, v in linea.items() if v is not ...}, ensure_ascii=False) + "\n")  # NaN/Infinity: JSON de Python
    return linea


def uno(reg):
    [x] = ct006.transformar_libro(reg.leer_libro())
    return x


def campo_de(x):
    return {m.split(":")[0] for m in x.motivos}


# --- todo exportable es aceptado por el esquema de referencia ---------------------------------------------------------------

LIMITES_VALIDOS = [
    ("tokens_entrada", 0), ("tokens_entrada", INT_MAX), ("tokens_salida", INT_MAX), ("tokens_razonamiento", INT_MAX),
    ("latencia_ms", 0), ("latencia_ms", INT_MAX), ("imagenes", 0), ("imagenes", 10_000),
    ("costo_reportado_usd", "0"), ("costo_reportado_usd", "999999"), ("costo_reportado_usd", "0.000000005"),
    ("grupo_id", "g"), ("grupo_id", "g" * 60), ("modelo_solicitado", "m"), ("modelo_solicitado", "m" * 120),
    ("tarifas_version", "v" * 60), ("evidencia_id", "e" * 300), ("generation_id", "g" * 300),
]
LIMITES_INVALIDOS = [
    ("tokens_entrada", INT_MAX + 1, "tokens_entrada"), ("tokens_salida", INT_MAX + 1, "tokens_salida"),
    ("tokens_razonamiento", INT_MAX + 1, "tokens_razonamiento"), ("tokens_entrada", -1, "tokens_entrada"),
    ("latencia_ms", INT_MAX + 1, "latencia_ms"), ("latencia_ms", -1, "latencia_ms"),
    ("imagenes", 10_001, "imagenes"), ("imagenes", -1, "imagenes"),
    ("costo_reportado_usd", "999999.000000005", "costo_reportado_usd"), ("costo_reportado_usd", "1000000", "costo_reportado_usd"),
    ("costo_reportado_usd", "-0.1", "costo_reportado_usd"), ("costo_estimado_usd", "NaN", "costo_estimado_usd"),
    ("costo_estimado_usd", "Infinity", "costo_estimado_usd"), ("costo_estimado_usd", "no-es-numero", "costo_estimado_usd"),
    ("costo_reportado_usd", "1e-100000", "costo_reportado_usd"),
    ("grupo_id", "g" * 61, "grupo_id"), ("grupo_id", "", "grupo_id"), ("grupo_id", "a\x00b", "grupo_id"),
    ("modelo_solicitado", "m" * 121, "modelo"), ("modelo_solicitado", "", "modelo"), ("modelo_solicitado", "a\x00", "modelo"),
    ("tarifas_version", "v" * 61, "version_tarifa"), ("evidencia_id", "e" * 301, "metadatos"), ("generation_id", "g\x00", "metadatos"),
    ("http_status", float("nan"), "metadatos"), ("http_status", float("inf"), "metadatos"), ("http_status", 10**15 + 1, "metadatos"),
    ("http_status", -(10**15) - 1, "metadatos"), ("prompt_version", ["lista"], "metadatos"), ("prompt_version", {"a": 1}, "metadatos"),
    ("tokens_entrada", "12", "tokens_entrada"), ("tokens_entrada", 1.5, "tokens_entrada"), ("tokens_entrada", True, "tokens_entrada"),
    ("latencia_ms", "100", "latencia_ms"), ("imagenes", "1", "imagenes"),
    ("fecha_utc", "no-es-fecha", "fecha"), ("fecha_utc", "2026-12-01T10:00:00", "fecha"), ("fecha_utc", 12345, "fecha"),
]


@pytest.mark.parametrize("campo,valor", LIMITES_VALIDOS)
def test_limites_validos_se_exportan_y_p2_los_acepta(reg, campo, valor):
    hist(reg, **{campo: valor})
    x = uno(reg)
    assert x.estado == "exportable", x.motivos
    EventoConsumoIA.model_validate(x.evento, strict=True)  # el esquema de referencia lo acepta
    assert ct006.validar_evento(x.evento) == []


@pytest.mark.parametrize("campo,valor,afectado", LIMITES_INVALIDOS)
def test_valores_fuera_de_contrato_son_incompatibles_con_campo_y_causa_sin_exponer_el_valor(reg, campo, valor, afectado):
    hist(reg, **{campo: valor})
    x = uno(reg)
    assert x.estado == "incompatible" and x.evento is None, x.motivos
    assert afectado in campo_de(x) or any(m.startswith(afectado) for m in x.motivos), x.motivos
    assert all(re.fullmatch(r"[a-z0-9_.]+:[a-z0-9_.]+", m) for m in x.motivos), x.motivos  # «campo:causa», nunca el valor
    if isinstance(valor, str) and len(valor) > 8:
        assert not any(valor[:8] in m for m in x.motivos)


def test_nul_en_campo_textual_y_en_metadatos_no_se_limpia_se_reporta_el_campo(reg):
    hist(reg, grupo_id="a\x00b")
    hist(reg, evidencia_id="ev\x00")
    a, b = ct006.transformar_libro(reg.leer_libro())
    assert "grupo_id:caracter_nulo" in a.motivos and "metadatos.evidencia_id:caracter_nulo" in b.motivos
    assert a.evento is None and b.evento is None
    assert "\x00" in reg.ruta.read_text().replace("\\u0000", "\x00")  # el JSONL original no se tocó


def test_metadatos_largos_o_identificadores_largos_no_se_recortan(reg):
    hist(reg, evidencia_id="e" * 400)
    x = uno(reg)
    assert x.estado == "incompatible" and "metadatos.evidencia_id:string_too_long" in x.motivos


def test_costo_original_que_no_cabe_en_metadatos_es_incompatible(reg):
    # redondea (cambia el valor) y su texto exacto supera 300 caracteres
    hist(reg, costo_reportado_usd="0." + "0" * 20 + "1" + "7" * 290)
    x = uno(reg)
    assert x.estado == "incompatible" and any("costo_reportado_original_usd" in m for m in x.motivos)


@pytest.mark.parametrize("exp", ["1e-5000", "1E+5000", "9" * 60])
def test_costos_no_representables_o_con_exponentes_absurdos_no_revientan(reg, exp):
    hist(reg, costo_reportado_usd=exp)
    assert uno(reg).estado == "incompatible"


def test_valor_invalido_nunca_se_sustituye_por_cero_ni_por_desconocido(reg):
    hist(reg, costo_reportado_usd="abc", tokens_entrada="x")
    x = uno(reg)
    assert x.estado == "incompatible" and {"costo_reportado_usd", "tokens_entrada"} <= campo_de(x)


def test_fechas_invalidas_y_sin_zona(reg):
    hist(reg, fecha_utc="2026-13-45")
    hist(reg, fecha_utc="2026-12-01T10:00:00")
    a, b = ct006.transformar_libro(reg.leer_libro())
    assert a.motivos == ["fecha:invalida"] and b.motivos == ["fecha:sin_zona_horaria"]


@pytest.mark.parametrize("estado_local", ["error_http_429", "ERROR", "error-http", "e" * 41, "Error_http", "", "resultado_desconocido"])
def test_estados_con_patron_invalido_se_normalizan_y_conservan_el_original(reg, estado_local):
    hist(reg, estado=estado_local)
    x = uno(reg)
    assert x.estado == "exportable" and re.fullmatch(r"[a-z_]+", x.evento["estado"]) and x.evento["estado"] != "resultado_desconocido"
    if estado_local:
        assert x.evento["metadatos"]["estado_original"] == estado_local
    EventoConsumoIA.model_validate(x.evento, strict=True)


def test_estado_original_demasiado_largo_para_conservarse_es_incompatible(reg):
    hist(reg, estado="E" * 301)
    x = uno(reg)
    assert x.estado == "incompatible" and "metadatos.estado_original:string_too_long" in x.motivos


@pytest.mark.parametrize("rotulo", [" ev-x", "ev-x "])
def test_no_se_aceptan_eventos_que_p2_alteraria_al_normalizar(reg, rotulo):
    hist(reg, evidencia_id=rotulo)
    x = uno(reg)
    assert x.estado == "incompatible" and "metadatos.evidencia_id:se_alteraria_al_normalizar" in x.motivos


def test_demasiados_metadatos_no_se_eliminan_para_que_quepan():
    base = {"request_id": "a", "cotizacion_id": COT, "proveedor": "openrouter", "modelo": GEM, "fecha": datetime(2026, 1, 1, tzinfo=timezone.utc),
            "metadatos": {f"k{n}": n for n in range(31)}}
    assert ct006.validar_evento(base) == ["metadatos:too_long"]
    base["metadatos"] = {f"k{n}": n for n in range(30)}
    assert ct006.validar_evento(base) == []


@pytest.mark.parametrize("clave", ["", "A", "con-guion", "ñ", "k" * 61, "con espacio"])
def test_claves_de_metadatos_fuera_de_patron(clave):
    base = {"request_id": "a", "cotizacion_id": COT, "proveedor": "openrouter", "modelo": GEM, "fecha": datetime(2026, 1, 1, tzinfo=timezone.utc),
            "metadatos": {clave: 1}}
    assert ct006.validar_evento(base) != []


@pytest.mark.parametrize("campo,valor", [("request_id", ""), ("request_id", "r" * 101), ("cotizacion_id", "C" * 41), ("empresa_id", "e" * 41),
                                          ("proveedor", ""), ("proveedor", "p" * 61), ("estado", "Mal"), ("estado", "a" * 41), ("estado", "a1"),
                                          ("simulado", "no"), ("fecha", "2026-01-01")])
def test_validacion_directa_de_los_campos_del_nivel_superior(campo, valor):
    ok = {"request_id": "a", "cotizacion_id": COT, "proveedor": "openrouter", "modelo": GEM, "fecha": datetime(2026, 1, 1, tzinfo=timezone.utc)}
    assert ct006.validar_evento(ok) == []
    assert ct006.validar_evento({**ok, campo: valor}) != []


@pytest.mark.parametrize("campo,valor", [("request_id", "r" * 100), ("cotizacion_id", "C" * 40), ("empresa_id", "e" * 40), ("proveedor", "p" * 60),
                                          ("estado", "a" * 40), ("simulado", True)])
def test_limites_exactos_aceptados_en_el_nivel_superior(campo, valor):
    ok = {"request_id": "a", "cotizacion_id": COT, "proveedor": "openrouter", "modelo": GEM, "fecha": datetime(2026, 1, 1, tzinfo=timezone.utc)}
    assert ct006.validar_evento({**ok, campo: valor}) == []


# --- exportación: validar antes de entregar ------------------------------------------------------------------------------------


class Destino:
    def __init__(self, falla_en=None):
        self.eventos = []

    def registrar(self, e):
        self.eventos.append(e)


def test_un_evento_incompatible_nunca_llega_al_destino_y_los_validos_siguen_igual(reg):
    hist(reg, grupo_id="a\x00b")
    hist(reg, tokens_entrada=INT_MAX + 1)
    hist(reg)  # válido
    antes = reg.ruta.read_bytes()
    d = Destino()
    r = ct006.exportar(reg.leer_libro(), d)
    assert (r.enviados, r.incompatibles, r.omitidos) == (1, 2, 0) and len(d.eventos) == 1
    assert d.eventos[0]["grupo_id"] == "g1" and reg.ruta.read_bytes() == antes
    assert sorted(m for t in r.detalle if t.estado == "incompatible" for m in t.motivos) == ["grupo_id:caracter_nulo", "tokens_entrada:less_than_equal"]


def test_exportar_revalida_antes_de_entregar_aunque_la_transformacion_se_manipule(reg, monkeypatch):
    hist(reg)
    original = ct006.transformar_libro

    def manipulada(libro):
        ts = original(libro)
        ts[0].evento = {**ts[0].evento, "tokens_entrada": INT_MAX + 1}
        return ts

    monkeypatch.setattr(ct006, "transformar_libro", manipulada)
    d = Destino()
    r = ct006.exportar(reg.leer_libro(), d)
    assert d.eventos == [] and r.incompatibles == 1 and r.enviados == 0
    assert not hasattr(ct006.exportar, "permitir_perdidas")
    import inspect
    assert "permitir_perdidas" not in inspect.signature(ct006.exportar).parameters


def test_nada_se_entrega_hasta_validar_todo_el_libro(reg):
    hist(reg)
    hist(reg, tokens_salida=INT_MAX + 1)
    visto = []

    class D(Destino):
        def registrar(self, e):
            visto.append(1)
            super().registrar(e)

    ct006.exportar(reg.leer_libro(), D())
    assert visto == [1]


def test_todo_evento_declarado_exportable_es_aceptado_por_el_esquema_de_referencia(reg):
    """Barrido: mezcla de líneas válidas e inválidas, formato nuevo e histórico; ningún «exportable» puede ser rechazado."""
    t0 = datetime(2026, 12, 11, 12, tzinfo=timezone.utc)
    for n in range(6):
        i = uuid.uuid4().hex
        reserva = ReservaUso(intento_id=i, request_id=f"s{n}", cotizacion_id=COT, grupo_id="g", evidencia_id=f"e{n}", modelo_solicitado=GEM,
                             rol="primario", fecha_utc=t0.isoformat())
        with open(reg.ruta, "a") as f:
            f.write(json.dumps(reserva.model_dump(mode="json")) + "\n")
            if n % 2 == 0:
                f.write(json.dumps(EventoUso(intento_id=i, estado_terminal="exitoso", request_id=f"s{n}", cotizacion_id=COT, grupo_id="g", evidencia_id=f"e{n}",
                                             fecha_utc=(t0 + timedelta(seconds=1)).isoformat(), rol="primario", modelo_solicitado=GEM, estado="ok",
                                             imagenes=1, tokens_entrada=n, costo_reportado_usd=Decimal("0.123456789")).model_dump(mode="json")) + "\n")
    for campo, valor, _ in LIMITES_INVALIDOS:
        hist(reg, **{campo: valor})
    for campo, valor in LIMITES_VALIDOS:
        hist(reg, **{campo: valor})
    ts = ct006.transformar_libro(reg.leer_libro())
    exportables = [t for t in ts if t.estado == "exportable"]
    assert len(exportables) >= 6 + len(LIMITES_VALIDOS) and any(t.estado == "incompatible" for t in ts)
    for t in exportables:
        EventoConsumoIA.model_validate(t.evento, strict=True)
        assert ct006.validar_evento(t.evento) == []
    assert len({t.evento["request_id"] for t in exportables}) == len(exportables)


def test_identidad_reserva_resultado_se_conserva_tras_la_validacion(reg):
    i = uuid.uuid4().hex
    t0 = datetime(2026, 12, 11, 12, tzinfo=timezone.utc)
    r = ReservaUso(intento_id=i, request_id="s", cotizacion_id=COT, grupo_id="sala", evidencia_id="e", modelo_solicitado=GEM, rol="primario",
                   fecha_utc=t0.isoformat())
    with open(reg.ruta, "a") as f:
        f.write(json.dumps(r.model_dump(mode="json")) + "\n")
    [pend] = ct006.transformar_libro(reg.leer_libro())
    with open(reg.ruta, "a") as f:
        f.write(json.dumps(EventoUso(intento_id=i, estado_terminal="exitoso", request_id="s", cotizacion_id=COT, grupo_id="sala", evidencia_id="e",
                                     fecha_utc=(t0 + timedelta(seconds=2)).isoformat(), rol="primario", modelo_solicitado=GEM, estado="ok",
                                     modelo_devuelto="otro/modelo", imagenes=1).model_dump(mode="json")) + "\n")
    [res] = ct006.transformar_libro(reg.leer_libro())
    assert pend.estado == res.estado == "exportable"
    assert all(pend.evento[c] == res.evento[c] for c in ("request_id", "cotizacion_id", "empresa_id", "grupo_id", "simulado", "proveedor", "modelo"))


# --- el esquema de referencia frente al contrato REAL de P2 (@ 664b6a2) -------------------------------------------------------

REPO = Path(__file__).resolve().parents[4]
HUELLA_BLOQUE_CT006 = "a8b16c469d55cb2dd2ebf87e2d928337e2444906cd4baa21ce6f344f2dbeee4b"


def contrato_remoto():
    try:
        return subprocess.run(["git", "show", "664b6a2:backend/app/schemas/contrato.py"], cwd=REPO, capture_output=True, text=True,
                              timeout=20, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        return None


def test_la_replica_coincide_con_el_contrato_remoto_exacto():
    texto = contrato_remoto()
    if texto is None:
        pytest.skip("el repositorio no tiene el commit 664b6a2 de P2 (git fetch) o git no está disponible")
    a = texto.index("NUMERO_METADATO_MAX = 10**15")
    b = texto.index("return self", texto.index("_sin_caracter_nulo")) + len("return self")
    assert hashlib.sha256(texto[a:b].encode()).hexdigest() == HUELLA_BLOQUE_CT006, "el contrato CT-006 de P2 cambió: revisar consumo_p2.py"
    for linea in ('Dinero = Annotated[Decimal, PlainSerializer(float, return_type=float, when_used="json")]',
                  'Codigo = Annotated[str, Field(pattern=r"^[a-z_]+$")]', "ENTERO_MAX = 2_147_483_647"):
        assert linea in texto
    assert 'model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")' in texto


def test_la_replica_se_comporta_igual_que_el_contrato_real_en_todos_los_limites():
    texto = contrato_remoto()
    if texto is None:
        pytest.skip("el repositorio no tiene el commit 664b6a2 de P2")
    espacio: dict = {}
    exec(compile(texto, "contrato_p2_664b6a2.py", "exec"), espacio)  # solo importa pydantic y la biblioteca estándar
    real = espacio["EventoConsumoIA"]
    if consumo_p2.FUENTE_CT006 == "p2":
        pytest.skip("ya se usa el contrato real de P2: no hay réplica que contrastar")
    ok = {"request_id": "a", "cotizacion_id": COT, "proveedor": "openrouter", "modelo": GEM, "fecha": datetime(2026, 1, 1, tzinfo=timezone.utc)}
    casos = [ok]
    for campo, valores in {
        "request_id": ["", "r" * 100, "r" * 101, "a\x00"], "cotizacion_id": [None, "C" * 40, "C" * 41, "\x00"], "empresa_id": ["e" * 40, "e" * 41],
        "proveedor": ["", "p" * 60, "p" * 61], "modelo": ["", "m" * 120, "m" * 121], "tokens_entrada": [-1, 0, INT_MAX, INT_MAX + 1, "1", 1.5, True],
        "tokens_salida": [INT_MAX + 1], "tokens_razonamiento": [INT_MAX], "imagenes": [-1, 0, 10_000, 10_001], "latencia_ms": [-1, INT_MAX, INT_MAX + 1],
        "costo_reportado_usd": [Decimal(0), Decimal(999_999), Decimal("999999.01"), Decimal(-1), Decimal("NaN"), Decimal("Infinity")],
        "costo_estimado_usd": [Decimal("0.5"), Decimal(1_000_000)], "version_tarifa": ["v" * 60, "v" * 61, "a\x00"],
        "estado": ["ok", "Mal", "a1", "a" * 40, "a" * 41, ""], "simulado": [True, "si", 1], "grupo_id": ["", "g", "g" * 60, "g" * 61, "g\x00"],
        "metadatos": [{}, {"a": "x" * 300}, {"a": "x" * 301}, {"a": 10**15}, {"a": 10**15 + 1}, {"a": float("nan")}, {"a": float("inf")}, {"a": None},
                      {"a": True}, {"A": 1}, {"": 1}, {"k" * 60: 1}, {"k" * 61: 1}, {f"k{n}": 1 for n in range(30)}, {f"k{n}": 1 for n in range(31)},
                      {"a": "\x00"}, {"a": [1]}, {"a": {"b": 1}}, {"con-guion": 1}],
    }.items():
        casos += [{**ok, campo: v} for v in valores]
    casos += [{**ok, "extra": 1}, {k: v for k, v in ok.items() if k != "fecha"}, {**ok, "fecha": "2026-01-01T00:00:00Z"}, {**ok, "fecha": 5}]
    def acepta(modelo, d):
        try:
            modelo.model_validate(copy.deepcopy(d), strict=True)
            return True
        except Exception:  # noqa: BLE001
            return False
    diferencias = [d for d in casos if acepta(real, d) != acepta(EventoConsumoIA, d)]
    assert diferencias == []
    assert any(acepta(real, d) for d in casos) and any(not acepta(real, d) for d in casos)
