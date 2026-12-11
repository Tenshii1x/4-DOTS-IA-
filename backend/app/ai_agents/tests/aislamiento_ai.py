"""Aislamiento común de TODAS las pruebas de IA (COR-003): `backend/app/ai_agents/tests` y `experiments/ai/lab/tests`.
Vive dentro de `backend/` (no depende de `experiments/`, que no existe en la imagen de Docker): las pruebas del laboratorio lo
reutilizan porque `experiments/ai/pytest.ini` añade esta carpeta al `pythonpath`.

Por qué: las pruebas leen la configuración del entorno (`AI_*`, `OPENROUTER_*`). Variables heredadas de la terminal usada
para las pruebas reales (modo real, esfuerzo de razonamiento, límites…) cambiaban los valores predeterminados y hacían
fallar pruebas correctas. Dos capas:
  1. AL IMPORTAR este módulo (lo hace cada `conftest.py`, antes de importar los módulos de prueba y `server`) se borran
     del proceso todas las variables `AI_*` y `OPENROUTER_*`: así nada capturado en tiempo de importación las hereda.
  2. Antes de CADA prueba (fixture autouse con `monkeypatch`, que restaura al terminar) se vuelve a limpiar, el registro de
     consumo apunta a un directorio temporal (jamás `.local-ai/`) y se prohíben las conexiones de red reales.
Cada prueba fija explícitamente lo que necesita, con credenciales ficticias. Ningún módulo de IA carga archivos `.env`
(hay una prueba que lo vigila); no se modifica ninguna configuración de producción.
"""

import os
import socket

import pytest

PREFIJOS = ("AI_", "OPENROUTER_")


def variables_de_ia(entorno=None) -> list[str]:
    return [k for k in (os.environ if entorno is None else entorno) if k.startswith(PREFIJOS)]


def limpiar_proceso() -> None:
    for k in variables_de_ia():
        del os.environ[k]


limpiar_proceso()  # capa 1: al importar


def _sin_red(*_a, **_k):
    raise AssertionError("las pruebas de IA no pueden abrir conexiones de red reales")


@pytest.fixture(autouse=True)
def aislar_entorno(monkeypatch, tmp_path):
    for k in variables_de_ia():  # capa 2
        monkeypatch.delenv(k)
    monkeypatch.setenv("AI_USAGE_LOG", str(tmp_path / "usage.jsonl"))  # jamás el registro real
    monkeypatch.setattr(socket.socket, "connect", _sin_red)
    monkeypatch.setattr(socket.socket, "connect_ex", _sin_red)
    yield
