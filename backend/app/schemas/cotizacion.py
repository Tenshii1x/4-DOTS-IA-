"""Respuestas propias de P2 para pausar, reanudar y listar cotizaciones."""

from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.contrato import AccionRequerida, Estado, ObjetoInventario, Traslado


class GrupoEstado(BaseModel):
    grupo_id: str
    intentos_usuario: int
    intentos_restantes: int = Field(description="Fotos que el usuario aún puede tomar en este grupo.")
    reintentos_tecnicos: int
    estado: Estado | None = Field(default=None, description="Estado del análisis de este grupo; null = sin fotos aún.")
    motivo: str | None = None


class EstadoCotizacion(BaseModel):
    """Todo lo necesario para reanudar una cotización donde se quedó."""

    cotizacion_id: str
    tipo_servicio: str
    estado: Estado
    motivo: str | None = None
    traslado: Traslado
    grupos: list[GrupoEstado]
    inventario: list[ObjetoInventario]
    acciones_pendientes: list[AccionRequerida]
    version: int = Field(description="Sube con cada cambio de inventario o traslado.")
    confirmada: bool = Field(description="True solo si se confirmó la versión actual.")
    confirmado_en: datetime | None = None
    creado_en: datetime
    actualizado_en: datetime


class ResumenCotizacion(BaseModel):
    """Una fila del listado del panel del negocio."""

    cotizacion_id: str
    tipo_servicio: str
    estado: Estado
    objetos: int
    acciones_pendientes: int
    creado_en: datetime
    actualizado_en: datetime
