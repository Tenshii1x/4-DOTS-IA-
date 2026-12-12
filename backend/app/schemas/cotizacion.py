"""Respuestas propias de P2 para pausar, reanudar y listar cotizaciones."""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, Field, model_validator

from app.schemas.contrato import (
    AccionRequerida,
    ContratoModel,
    Dinero,
    Estado,
    ObjetoInventario,
    ResultadoAnalisis,
    ResultadoCotizacion,
    Traslado,
)

PRECIO_MANUAL_MAX = 10_000_000
CENTAVO = Decimal("0.01")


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


# --- Revisión manual (panel del negocio) ----------------------------------------


class DecisionRevision(StrEnum):
    RECALCULAR = "recalcular"
    PRECIO_MANUAL = "precio_manual"


class PrecioManual(ContratoModel):
    """Lo que fija el negocio cuando las reglas no pueden dar un precio (p. ej. nada cabe)."""

    vehiculo_id: str = Field(min_length=1, max_length=60, description="Código de un vehículo activo del catálogo")
    ayudantes: int = Field(ge=0, le=20)
    precio_min: Dinero = Field(ge=1, le=PRECIO_MANUAL_MAX, decimal_places=2)
    precio_max: Dinero = Field(ge=1, le=PRECIO_MANUAL_MAX, decimal_places=2)
    moneda: str | None = Field(
        default=None, pattern=r"^[A-Z]{3}$", description="Por defecto, la de la tarifa del servicio"
    )

    @model_validator(mode="after")
    def _rango_valido(self) -> "PrecioManual":
        if self.precio_min > self.precio_max:
            raise ValueError("precio_min no puede ser mayor que precio_max")
        # Siempre con 2 decimales: se guarda como "9500.00", nunca en notación exponencial.
        self.precio_min = self.precio_min.quantize(CENTAVO)
        self.precio_max = self.precio_max.quantize(CENTAVO)
        return self


class ResolucionRevision(ContratoModel):
    """POST /api/cotizaciones/{id}/revision: cómo resuelve el negocio una revisión manual.

    - recalcular: corrige lo que haga falta (inventario o traslado) y vuelve a aplicar las
      reglas. Si aún falta un dato, la cotización sigue en manual_review con el motivo nuevo.
    - precio_manual: el negocio fija vehículo, ayudantes y precio; queda completed.
    En ambos casos las preguntas pendientes se dan por resueltas y la nota queda registrada.
    """

    decision: DecisionRevision
    nota: str = Field(
        min_length=1, max_length=1000, description="Por qué se resolvió así (interna, no va al cliente)"
    )
    inventario: list[ObjetoInventario] | None = Field(
        default=None, min_length=1, max_length=500, description="Inventario completo corregido; null = no cambia"
    )
    traslado: Traslado | None = Field(default=None, description="Traslado corregido; null = no cambia")
    precio_manual: PrecioManual | None = None

    @model_validator(mode="after")
    def _precio_segun_decision(self) -> "ResolucionRevision":
        manual = self.decision == DecisionRevision.PRECIO_MANUAL
        if manual and self.precio_manual is None:
            raise ValueError("precio_manual es obligatorio con decision='precio_manual'")
        if not manual and self.precio_manual is not None:
            raise ValueError("precio_manual solo va con decision='precio_manual'")
        return self


class RevisionRegistrada(BaseModel):
    """Una entrada del historial de revisiones (solo panel: lleva la nota interna)."""

    decision: DecisionRevision
    nota: str
    revisado_en: datetime
    motivo_previo: str | None = Field(description="Por qué estaba en revisión manual")
    estado_resultante: Estado
    version: int = Field(description="Versión del inventario y traslado que se resolvió")


class RevisionResuelta(RevisionRegistrada):
    resultado: ResultadoCotizacion


class AnalisisFoto(ResultadoAnalisis):
    """Respuesta de POST /api/ai/cotizaciones/{id}/analizar: lo que quedó guardado del grupo."""

    request_id: str | None = Field(
        default=None,
        description="Identifica el evento de consumo de la llamada al proveedor (CT-006). null cuando no hubo ninguno (p. ej. el análisis se cerró a "
        "revisión manual por fallos técnicos): nunca se inventa.",
    )
    simulado: bool = Field(description="True = proveedor Mock: los objetos NO salen de la foto.")
    proveedor: str
    modelo: str
