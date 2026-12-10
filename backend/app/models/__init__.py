"""Modelos SQLAlchemy. Importa aquí cada modelo nuevo para que Alembic lo detecte."""

from app.db import Base
from app.models.catalogo import CatalogoItem, Tarifa, TipoServicio, Vehiculo
from app.models.cotizacion import Accion, Cotizacion, Grupo, InventarioItem

__all__ = [
    "Accion",
    "Base",
    "CatalogoItem",
    "Cotizacion",
    "Grupo",
    "InventarioItem",
    "Tarifa",
    "TipoServicio",
    "Vehiculo",
]
