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
    costo_usd: Dinero = Field(description="Suma de los costos conocidos")
    llamadas_sin_costo: int = Field(description="Eventos sin costo_estimado_usd: el costo real puede ser mayor")
    costo_completo: bool


class ConsumoCotizacion(BaseModel):
    cotizacion_id: str
    llamadas: int
    imagenes: int
    costo_usd: Dinero
    llamadas_sin_costo: int


class ResumenConsumo(BaseModel):
    """`real` es el gasto; `simulado` (mocks) se muestra aparte y no suma al gasto."""

    real: TotalesConsumo
    simulado: TotalesConsumo
    por_cotizacion: list[ConsumoCotizacion] = Field(description="Solo gasto real, de mayor a menor")
