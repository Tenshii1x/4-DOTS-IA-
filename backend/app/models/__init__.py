"""Modelos SQLAlchemy. Importa aquí cada modelo nuevo para que Alembic lo detecte."""

from app.db import Base
from app.models.caso import Caso, CasoEvento
from app.models.catalogo import CatalogoItem, Tarifa, TipoServicio, Vehiculo
from app.models.consumo import ConsumoIA
from app.models.cotizacion import (
    Accion,
    Cotizacion,
    Grupo,
    InventarioItem,
    RevisionManual,
    SolicitudIdempotente,
)

# Tablas propias del agente de IA (P1, AI-009.A): se registran aquí solo para que Alembic las conozca.
from app.ai_agents.persistencia.modelos import AIEstadoGrupo, AIOperacion  # noqa: E402,F401

__all__ = [
    "AIEstadoGrupo",
    "AIOperacion",
    "Accion",
    "Base",
    "Caso",
    "CasoEvento",
    "CatalogoItem",
    "ConsumoIA",
    "Cotizacion",
    "Grupo",
    "InventarioItem",
    "RevisionManual",
    "SolicitudIdempotente",
    "Tarifa",
    "TipoServicio",
    "Vehiculo",
]
