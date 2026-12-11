"""Modelos INTERNOS del agente (no forman parte del contrato público CT-002).

Separan los metadatos de ejecución (`simulado`, proveedor, escenario…) del `ResultadoAnalisis` público, porque
P2 todavía no aceptó un campo `simulado` en CT-002 (pendiente D-06). Cuando lo acepte, `RespuestaAgente.meta`
sigue siendo el origen y se copia al contrato.
"""

from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.ai_agents.schemas.contrato import Calidad, Dinero, ResultadoAnalisis


class ModeloInterno(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class ImagenEntrada(ModeloInterno):
    """Metadatos de una fotografía. AI-002 no procesa píxeles (Pillow llega en AI-004)."""

    nombre: str = Field(min_length=1, max_length=200)
    tipo_mime: str | None = Field(default=None, max_length=100)
    sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


class SolicitudAnalisis(ModeloInterno):
    """Entrada del agente: una toma de un grupo de una cotización existente."""

    cotizacion_id: str = Field(min_length=1, max_length=40)
    grupo_id: str = Field(min_length=1, max_length=60)
    intento: int = Field(default=1, ge=1, le=2, description="Tomas por grupo: máximo 2 en el MVP.")
    accion_id: str | None = Field(default=None, max_length=40)
    imagenes: list[ImagenEntrada] = Field(default_factory=list, max_length=10)
    escenario: str | None = Field(
        default=None, max_length=60, description="Solo MockProvider: escenario simulado a devolver."
    )


class Deteccion(ModeloInterno):
    """Lo que el proveedor dice haber visto: sin medidas ni pesos (eso lo aporta el catálogo)."""

    nombre: str = Field(min_length=1, max_length=120)
    categoria: str | None = None
    cantidad: int = Field(ge=1, le=500)
    contenido: str | None = Field(default=None, max_length=200)
    cerrada: bool = Field(default=False, description="Caja cerrada: su contenido NO se puede ver.")


Estado_operacion = Annotated[str, Field(pattern=r"^[a-z_]+$")]


class ConsumoProveedor(ModeloInterno):
    """Consumo de UNA llamada al proveedor (se mapeará a EventoConsumoIA/CT-006 en AI-005)."""

    request_id: str = Field(min_length=1, max_length=100)
    proveedor: str
    modelo: str
    tokens_entrada: int | None = Field(default=None, ge=0)
    tokens_salida: int | None = Field(default=None, ge=0)
    tokens_razonamiento: int | None = Field(default=None, ge=0)
    imagenes: int = Field(default=0, ge=0)
    costo_estimado_usd: Dinero | None = Field(default=None, ge=0)
    latencia_ms: int | None = Field(default=None, ge=0)
    estado: Estado_operacion = "ok"
    simulado: bool

    @model_validator(mode="after")
    def _simulado_sin_consumo_real(self) -> "ConsumoProveedor":
        if self.simulado:
            numericos = (self.tokens_entrada, self.tokens_salida, self.tokens_razonamiento, self.imagenes)
            if any(n not in (None, 0) for n in numericos) or self.costo_estimado_usd not in (None, Decimal(0)):
                raise ValueError("un consumo simulado debe tener consumo real igual a cero")
        return self


class MetaEjecucion(ModeloInterno):
    simulado: bool
    proveedor: str
    modelo: str
    escenario: str | None = None
    request_id: str


class RespuestaProvider(ModeloInterno):
    """Salida estructurada y validada de un proveedor de visión."""

    detecciones: list[Deteccion] = Field(max_length=200)
    calidad: Calidad = Calidad.OK
    motivo: str = Field(default="", max_length=500)
    consumo: ConsumoProveedor
    meta: MetaEjecucion


class RespuestaAgente(ModeloInterno):
    """Lo que devuelve el agente: contrato público + metadatos internos + consumo."""

    resultado: ResultadoAnalisis
    meta: MetaEjecucion
    consumo: ConsumoProveedor

    @model_validator(mode="after")
    def _coherente(self) -> "RespuestaAgente":
        if self.meta.simulado != self.consumo.simulado:
            raise ValueError("meta.simulado y consumo.simulado deben coincidir")
        return self


ErrorTipo = Literal["conexion", "autenticacion", "cuota", "respuesta_invalida", "escenario_desconocido"]
