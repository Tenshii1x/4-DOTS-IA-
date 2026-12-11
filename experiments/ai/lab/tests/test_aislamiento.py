"""COR-003: las pruebas de IA no dependen de variables heredadas de la terminal ni tocan red, `.env` ni el registro real."""

import os
import re
import socket
import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[4]
INI = Path(__file__).resolve().parents[2] / "pytest.ini"
HOSTIL = {
    "AI_LAB_REAL_ENABLED": "true", "AI_MAX_CALLS_PER_QUOTE": "2", "AI_MAX_RETRIES": "0",
    "AI_REASONING_EFFORTS": "google/gemini-3.5-flash-lite=minimal,qwen/qwen3.8-flash=none",
    "AI_PRIMARY_MODEL": "qwen/qwen3.8-flash", "AI_PROVIDER": "openrouter", "AI_CASCADE_ENABLED": "true",
    "OPENROUTER_API_KEY": "sk-or-v1-FICTICIA-solo-para-pruebas-0000000000",
}


def test_el_entorno_de_cada_prueba_esta_limpio_y_el_registro_es_temporal(tmp_path):
    visibles = {k for k in os.environ if k.startswith(("AI_", "OPENROUTER_"))}
    assert visibles == {"AI_USAGE_LOG"} and Path(os.environ["AI_USAGE_LOG"]).parent == tmp_path


def test_las_conexiones_de_red_reales_estan_bloqueadas():
    with pytest.raises(AssertionError, match="red"):
        socket.socket().connect(("203.0.113.1", 9))


def test_ningun_modulo_de_ia_carga_archivos_dotenv():
    fuentes = list((RAIZ / "backend/app/ai_agents").rglob("*.py")) + [RAIZ / "experiments/ai/lab/server.py"]
    for f in fuentes:
        if "tests" in f.parts:
            continue
        assert not re.search(r"dotenv|load_dotenv|\.env['\"]|env_file", f.read_text()), f.name


@pytest.mark.skipif(os.environ.get("COR003_ANIDADA") == "1", reason="evita la recursión")
def test_la_suite_pasa_con_variables_externas_que_contradicen_los_valores_predeterminados():
    """Ejecuta, en un subproceso con el entorno hostil de la terminal de pruebas reales, las pruebas que fallaban."""
    entorno = {**os.environ, **HOSTIL, "COR003_ANIDADA": "1"}
    seleccion = ("valores_por_defecto_conservadores or razonamiento_minimo or solicitud_multimodal_completa or "
                 "reintento_tiene_reserva or segunda_llamada_a_la_misma_imagen or gemini_es_el_primario or "
                 "el_modo_mock_no_depende or modo_real_deshabilitado")
    r = subprocess.run([sys.executable, "-m", "pytest", "-c", str(INI), "-q", "-p", "no:cacheprovider", "-k", seleccion],
                       cwd=RAIZ, env=entorno, capture_output=True, text=True, timeout=110)
    assert r.returncode == 0, r.stdout[-1500:] + r.stderr[-500:]
    assert re.search(r"\b([6-9]|\d\d+) passed", r.stdout), r.stdout[-300:]
