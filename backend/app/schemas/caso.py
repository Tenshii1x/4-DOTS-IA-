"""Casos y seguimiento (CT-005). No son contrato con P1: los usan P3 y el panel."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.contrato import PrecioRango

EstadoCaso = Literal["registrado", "contactado", "programado", "en_curso", "completado", "cancelado"]


class CasoRegistrado(BaseModel):
    """Lo que recibe quien creó la cotización: su caso, el PDF y el enlace para compartir."""

    caso_id: str
    cotizacion_id: str
    estado: EstadoCaso
    pdf_url: str | None = Field(description="null si el PDF aún no se pudo generar")
    seguimiento_url: str
    creado_en: datetime


class EventoCaso(BaseModel):
    estado: EstadoCaso
    fecha: datetime


class EventoCasoPanel(EventoCaso):
    nota: str | None = None


class Seguimiento(BaseModel):
    """GET /api/seguimiento/{token}: público para quien tenga el enlace.

    No incluye el cotizacion_id (da acceso a modificar la cotización), direcciones
    ni las notas internas del negocio.
    """

    caso_id: str
    estado: EstadoCaso
    vehiculo: str | None = None
    ayudantes: int | None = None
    precio: PrecioRango | None = None
    historial: list[EventoCaso]
    creado_en: datetime
    actualizado_en: datetime


class CasoPanel(BaseModel):
    """Detalle del caso para el panel del negocio (pide X-Panel-Token)."""

    caso_id: str
    cotizacion_id: str
    folio: str
    estado: EstadoCaso
    pdf_url: str | None = None
    seguimiento_url: str
    historial: list[EventoCasoPanel]
    creado_en: datetime
    actualizado_en: datetime


class CambioEstadoCaso(BaseModel):
    estado: EstadoCaso
    nota: str | None = Field(default=None, max_length=500)
