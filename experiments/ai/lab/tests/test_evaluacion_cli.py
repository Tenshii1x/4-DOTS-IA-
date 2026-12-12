"""AI-006: scripts de `experiments/ai/evaluacion/` (sin red; todo en directorios temporales)."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[4]
EVAL = RAIZ / "experiments/ai/evaluacion/evaluar.py"


def ejecutar(tmp_path, ref, res, origen=None):
    (tmp_path / "ref.json").write_text(json.dumps(ref), encoding="utf-8")
    (tmp_path / "res.json").write_text(json.dumps(res), encoding="utf-8")
    return subprocess.run([sys.executable, str(EVAL), "--referencia", str(tmp_path / "ref.json"), "--resultado", str(tmp_path / "res.json"),
                           *(["--origen", origen] if origen else [])], capture_output=True, text=True, cwd=tmp_path)


REF = {"nivel": "ilustrativa", "objetos": [{"nombre": "Sofá", "cantidad": 1}]}
VERIFICADA = {"nivel": "verificada", "verificada_por": "revisor", "fecha_verificacion": "2026-01-01", "objetos": REF["objetos"]}
OBJ = [{"nombre": "Sofá", "cantidad": 1}]
META_REAL = {"simulado": False, "proveedor": "openrouter", "modelo": "m", "request_id": "r"}
META_MOCK = {"simulado": True, "proveedor": "mock", "modelo": "mock-v1", "escenario": "sala_cajas", "request_id": "r"}
RES_REAL = {"resultado": {"objetos": OBJ}, "objetos": OBJ, "meta": META_REAL}
RES_MOCK = {"resultado": {"objetos": OBJ}, "objetos": OBJ, "meta": META_MOCK}


def test_cli_compara_sin_metricas_con_referencia_ilustrativa(tmp_path):
    p = ejecutar(tmp_path, REF, RES_REAL, "real")
    salida = json.loads(p.stdout)
    assert p.returncode == 0 and salida["metricas"] is None and "ILUSTRATIVA" in salida["razon_sin_metricas"] and salida["origen"] == "real"


def test_cli_defecto_de_codex_mock_con_origen_real_se_rechaza(tmp_path):
    p = ejecutar(tmp_path, VERIFICADA, RES_MOCK, "real")
    assert p.returncode == 2 and "Error" in p.stderr and "simulado" in p.stderr and p.stdout == ""


def test_cli_resultado_real_con_origen_simulado_se_rechaza(tmp_path):
    assert ejecutar(tmp_path, VERIFICADA, RES_REAL, "simulado").returncode == 2


def test_cli_origen_es_opcional_y_la_procedencia_sale_de_meta(tmp_path):
    real = json.loads(ejecutar(tmp_path, VERIFICADA, RES_REAL).stdout)
    assert real["origen"] == "real" and real["metricas"]["recall_unidades"] == 1.0 and real["origen_declarado"] is None
    mock = json.loads(ejecutar(tmp_path, VERIFICADA, RES_MOCK).stdout)
    assert mock["origen"] == "simulado" and mock["metricas"] is None


@pytest.mark.parametrize("res", [{"objetos": OBJ}, {"objetos": OBJ, "meta": {}}, {"objetos": OBJ, "meta": {"simulado": "no"}}])
def test_cli_sin_metadatos_validos_es_desconocido_aunque_se_declare_real(tmp_path, res):
    salida = json.loads(ejecutar(tmp_path, VERIFICADA, res, "real").stdout)
    assert salida["origen"] == "desconocido" and salida["metricas"] is None and "no basta" in salida["razon_sin_metricas"]
    assert "certificación independiente" in salida["aviso"]


def test_cli_referencia_invalida_da_error_claro(tmp_path):
    p = ejecutar(tmp_path, {"nivel": "x"}, RES_REAL, "real")
    assert p.returncode == 2 and "Error" in p.stderr


def test_las_fotos_y_referencias_de_p4_no_se_versionan():
    ignorados = subprocess.run(["git", "check-ignore", ".local-ai/images/p4/c1/x.jpg", ".local-ai/evaluacion/p4/x.json"], cwd=RAIZ, capture_output=True, text=True)
    assert ignorados.returncode == 0 and len(ignorados.stdout.split()) == 2
