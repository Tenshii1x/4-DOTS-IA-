"""Modelos SQLAlchemy. Importa aquí cada modelo nuevo para que Alembic lo detecte."""

from app.db import Base
from app.models.catalogo import CatalogoItem, Tarifa, TipoServicio, Vehiculo

__all__ = ["Base", "CatalogoItem", "Tarifa", "TipoServicio", "Vehiculo"]
