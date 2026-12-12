"""Modelos INTERNOS del agente (no forman parte del contrato público CT-002).

Separan los metadatos de ejecución (`simulado`, proveedor, escenario…) del `ResultadoAnalisis` público, porque
P2 todavía no aceptó un campo `simulado` en CT-002 (pendiente D-06). Cuando lo acepte, `RespuestaAgente.meta`
sigue siendo el origen y se copia al contrato.
"""

from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer, model_validator

from app.ai_agents.schemas.contrato import Calidad, Dinero, ResultadoAnalisis

# Importes reales (costo reportado por el proveedor): Decimal exacto, serializado como texto en JSON.
DineroExacto = Annotated[Decimal, PlainSerializer(lambda d: format(d, "f"), return_type=str, when_used="json")]

RolLlamada = Literal["primario", "revision", "comparacion"]
"""Propósito de una llamada. El reintento técnico NO es un rol: se marca con `reintento_tecnico` en el evento."""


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
    evidencia_id: str | None = Field(default=None, max_length=60, description="Evidencia (foto) que se analiza.")
    rol: RolLlamada = Field(default="comparacion", description="Para qué se hace la llamada (trazabilidad).")


TipoIncertidumbre = Literal["clasificacion", "cantidad", "visibilidad_parcial", "variante", "contenido", "duplicado", "otra"]
"""Clase de duda sobre un objeto (AI-006). Sin porcentajes de confianza: solo QUÉ se duda."""

OrigenIncertidumbre = Literal["modelo", "regla_local"]


class Deteccion(ModeloInterno):
    """Lo que el proveedor dice haber visto: sin medidas ni pesos (eso lo aporta el catálogo)."""

    nombre: str = Field(min_length=1, max_length=120)
    categoria: str | None = Field(default=None, max_length=60)
    incertidumbre: str | None = Field(default=None, max_length=200, description="Duda del modelo sobre este objeto.")
    tipo_incertidumbre: TipoIncertidumbre | None = None
    cantidad: int = Field(ge=1, le=500)
    contenido: str | None = Field(default=None, max_length=200)
    cerrada: bool = Field(default=False, description="Caja cerrada: su contenido NO se puede ver.")


class IncertidumbreObjeto(ModeloInterno):
    """Duda sobre un objeto, tipificada. INTERNA: no forma parte de CT-002 (el contrato público no cambia)."""

    objeto: str = Field(min_length=1, max_length=120)
    tipo: TipoIncertidumbre
    texto: str = Field(min_length=1, max_length=300)
    origen: OrigenIncertidumbre


class Descarte(ModeloInterno):
    """Detección que NO entra al inventario (y por qué): transparencia, nada se pierde en silencio."""

    nombre: str = Field(min_length=1, max_length=120)
    cantidad: int = Field(ge=1, le=500)
    motivo: Literal["elemento_estructural_o_fijo", "reflejo", "contenido_de_caja", "parte_de_mueble"]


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
    costo_estimado_usd: Dinero | None = Field(
        default=None, ge=0, description="Estimación con tarifas públicas; solo si el proveedor no reportó costo."
    )
    costo_reportado_usd: DineroExacto | None = Field(
        default=None, ge=0, description="Costo devuelto por el proveedor (usage.cost). Prevalece sobre la estimación."
    )
    costo_fuente: Literal["reportado", "estimado"] | None = None
    tarifas_fuente: str | None = Field(default=None, max_length=100)
    tarifas_version: str | None = Field(default=None, max_length=40)
    tokens_total: int | None = Field(default=None, ge=0)
    proveedor_inferencia: str | None = Field(default=None, max_length=100)
    modelo_devuelto: str | None = Field(default=None, max_length=120)
    generation_id: str | None = Field(default=None, max_length=120)
    evidencia_id: str | None = Field(default=None, max_length=60)
    misma_imagen_ya_analizada: bool = Field(default=False, description="True = revisión de una imagen ya analizada.")
    razonamiento_solicitado: str | None = Field(default=None, max_length=20)
    intento_llamada: int = Field(default=1, ge=1, le=2, description="1 = llamada original, 2 = reintento técnico.")
    latencia_ms: int | None = Field(default=None, ge=0)
    estado: Estado_operacion = "ok"
    simulado: bool

    @model_validator(mode="after")
    def _simulado_sin_consumo_real(self) -> "ConsumoProveedor":
        if self.simulado:
            numericos = (self.tokens_entrada, self.tokens_salida, self.tokens_razonamiento, self.imagenes,
                         self.tokens_total)
            costos = (self.costo_estimado_usd, self.costo_reportado_usd)
            if any(n not in (None, 0) for n in numericos) or any(c not in (None, Decimal(0)) for c in costos):
                raise ValueError("un consumo simulado debe tener consumo real igual a cero")
        return self


class MetaEjecucion(ModeloInterno):
    simulado: bool
    proveedor: str
    modelo: str
    escenario: str | None = None
    request_id: str
    prompt_version: str | None = None


class RespuestaProvider(ModeloInterno):
    """Salida estructurada y validada de un proveedor de visión."""

    detecciones: list[Deteccion] = Field(max_length=200)
    calidad: Calidad = Calidad.OK
    motivo: str = Field(default="", max_length=500)
    incertidumbres: list[str] = Field(default_factory=list, max_length=40)
    consumo: ConsumoProveedor
    meta: MetaEjecucion


TipoCoincidencia = Literal["exacta", "sinonimo", "aproximada", "variante_ambigua", "incompatible", "sin_coincidencia", "catalogo_no_disponible"]


class Coincidencia(ModeloInterno):
    """Cómo se relacionó un objeto reconocido con el catálogo (AI-008). Interno: no forma parte del contrato público."""

    objeto_id: str | None = Field(default=None, max_length=40)
    nombre: str = Field(max_length=120, description="Nombre original reconocido (nunca se reemplaza).")
    tipo: TipoCoincidencia
    catalogo_id: str | None = Field(default=None, max_length=80, description="Solo si la coincidencia se aceptó.")
    nombre_catalogo: str | None = Field(default=None, max_length=160)
    puntaje: float | None = Field(default=None, ge=0, le=1, description="Puntaje de P2 (0–1) del mejor candidato, aceptado o no.")
    motivo: str = Field(default="", max_length=500)
    candidatos: list[str] = Field(default_factory=list, max_length=20, description="Nombres posibles cuando la variante es ambigua.")
    fuente_catalogo: str = Field(default="desconocido", max_length=40, description="postgresql | simulado")


class RespuestaAgente(ModeloInterno):
    """Lo que devuelve el agente: contrato público + metadatos internos + consumo."""

    resultado: ResultadoAnalisis
    meta: MetaEjecucion
    consumo: ConsumoProveedor
    incertidumbres: list[str] = Field(default_factory=list, description="Dudas declaradas por el modelo y por las reglas locales.")
    incertidumbres_detalle: list[IncertidumbreObjeto] = Field(default_factory=list, max_length=100)
    descartados: list[Descarte] = Field(default_factory=list, max_length=200)
    coincidencias: list[Coincidencia] = Field(default_factory=list, max_length=200, description="Resultado del enriquecimiento con el catálogo (AI-008).")
    catalogo_fuente: str = Field(default="desconocido", max_length=40, description="postgresql (real, P2) | simulado (FakeBackendTools).")
    catalogo_disponible: bool = Field(default=True, description="False: el catálogo falló; los datos quedaron desconocidos (no se sustituyó por otro).")

    @model_validator(mode="after")
    def _coherente(self) -> "RespuestaAgente":
        if self.meta.simulado != self.consumo.simulado:
            raise ValueError("meta.simulado y consumo.simulado deben coincidir")
        return self


ErrorTipo = Literal[
    "conexion", "autenticacion", "cuota", "respuesta_invalida", "escenario_desconocido",
    "timeout", "solicitud_invalida", "servidor", "limite_llamadas", "modelo_no_autorizado", "credenciales_ausentes",
    "registro_no_confiable",
]
