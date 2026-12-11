"""Aislamiento de las pruebas del laboratorio: entorno limpio (ver `aislamiento_ai.py`) + estado global del servidor."""

import pytest
from aislamiento_ai import aislar_entorno  # noqa: F401  (fixture autouse: entorno, registro temporal, sin red)

import server


@pytest.fixture(autouse=True)
def aislar_laboratorio(aislar_entorno):
    server._fallos.clear()
    server._solicitudes.reiniciar()
    server.CONTROLES.reiniciar()
    yield
