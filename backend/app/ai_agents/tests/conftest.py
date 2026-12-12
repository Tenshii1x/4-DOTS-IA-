"""Aislamiento común de las pruebas de IA (COR-003). La lógica vive en `aislamiento_ai.py`, en esta misma carpeta (dentro de
`backend/`, sin depender de `experiments/`); aquí solo se registra el fixture autouse. Con el modo de importación por defecto
de pytest (Docker) esta carpeta entra sola al `sys.path`; con `experiments/ai/pytest.ini` se añade por `pythonpath`."""

from aislamiento_ai import aislar_entorno  # noqa: F401  (fixture autouse)
