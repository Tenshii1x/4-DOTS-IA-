"""Resumen del consumo de IA para el panel del negocio (CT-006).

El evento que registra P1 es `EventoConsumoIA` (schemas/contrato.py); esto es solo lectura.
"""

from pydantic import BaseModel, Field

from app.schemas.contrato import Dinero


class TotalesConsumo(BaseModel):
    llamadas: int
    llamadas_fallidas: int = Field(description="Eventos con estado distinto de 'ok'")
    imagenes: int
    cotizaciones: int
    tokens_entrada: int = Field(description="Suma de los tokens informados (los null no cuentan)")
    tokens_salida: int
    tokens_razonamiento: int
    costo_usd: Dinero = Field(
        description="Suma del costo efectivo de cada llamada: el reportado por el proveedor o, si no hay, "
        "el estimado"
    )
    costo_reportado_usd: Dinero = Field(description="Parte de costo_usd que reportó el proveedor")
    costo_estimado_usd: Dinero = Field(
        description="Parte de costo_usd estimada por P1 (solo llamadas sin costo reportado)"
    )
    llamadas_sin_costo: int = Field(
        description="Eventos sin costo reportado ni estimado: el costo real puede ser mayor"
    )
    costo_completo: bool = Field(description="true si todas las llamadas tienen algún costo")


class ConsumoCotizacion(BaseModel):
    cotizacion_id: str
    llamadas: int
    imagenes: int
    costo_usd: Dinero = Field(description="Costo efectivo: reportado o, si no hay, estimado")
    llamadas_sin_costo: int = Field(description="Eventos sin costo reportado ni estimado")


class ResumenConsumo(BaseModel):
    """`real` es el gasto; `simulado` (mocks) se muestra aparte y no suma al gasto."""

    real: TotalesConsumo
    simulado: TotalesConsumo
    por_cotizacion: list[ConsumoCotizacion] = Field(description="Solo gasto real, de mayor a menor")
