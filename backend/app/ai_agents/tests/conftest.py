"""Aislamiento común de las pruebas de IA (COR-003). La lógica vive en `aislamiento_ai.py` (en `lab/tests`, que
`experiments/ai/pytest.ini` añade al `pythonpath`); aquí solo se registra el fixture autouse."""

from aislamiento_ai import aislar_entorno  # noqa: F401  (fixture autouse)
