"""Contratos compartidos P1 ↔ P2 ↔ P3.

Implementa la propuesta "Cotiza Carga — Contratos MVP v0.1" (CT-001 a CT-006).
Convenciones: JSON en español y snake_case; cm, m³, kg, km y ms; fechas UTC ISO 8601;
moneda ISO 4217; dinero en Decimal. Un dato desconocido es null, nunca 0.
Cualquier cambio aquí se avisa al equipo antes del PR.
"""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer, StringConstraints, model_validator

# --- Tipos base -----------------------------------------------------------------

# Dinero exacto en Python; en JSON sale como número (no como texto).
Dinero = Annotated[Decimal, PlainSerializer(float, return_type=float, when_used="json")]
# Los límites siguen a las columnas de la BD (NUMERIC(7,1) cm y NUMERIC(8,2) kg): un valor
# fuera de rango da 422 aquí en vez de un error 500 al guardar o al releer redondeado a 0.
Longitud = Annotated[float, Field(ge=0.1, le=2000)]
Kilos = Annotated[float, Field(ge=0.01, le=5000)]
# [largo, ancho, alto] por unidad, en cm
MedidasCm = tuple[Longitud, Longitud, Longitud]
Codigo = Annotated[str, Field(pattern=r"^[a-z_]+$")]
ENTERO_MAX = 2_147_483_647  # INTEGER de PostgreSQL


class ContratoModel(BaseModel):
    # extra="forbid": un campo mal escrito ("cantidd") falla en vez de perderse en silencio.
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class Estado(StrEnum):
    """Estados compartidos de una cotización (CT-002)."""

    AWAITING_IMAGES = "awaiting_images"
    ANALYZING = "analyzing"
    AWAITING_INFORMATION = "awaiting_information"
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    MANUAL_REVIEW = "manual_review"
    CALCULATING = "calculating"
    COMPLETED = "completed"
    FAILED = "failed"


class Calidad(StrEnum):
    OK = "ok"
    REPETIR = "repetir"


class OrigenDato(StrEnum):
    CATALOGO = "catalogo"
    ESTIMACION_IA = "estimacion_ia"
    USUARIO = "usuario"
    DESCONOCIDO = "desconocido"


class TipoAccion(StrEnum):
    OTRA_FOTOGRAFIA = "otra_fotografia"
    CONFIRMAR_CONTENIDO = "confirmar_contenido"
    CONFIRMAR_PESO = "confirmar_peso"
    CONFIRMAR_MEDIDAS = "confirmar_medidas"
    # ¿Es un objeto nuevo o el mismo de otra foto? Lo resuelve el usuario al confirmar
    # el inventario (corrige la cantidad) o con una descripción.
    CONFIRMAR_CANTIDAD = "confirmar_cantidad"


class MetodoRespuesta(StrEnum):
    DESCRIPCION = "descripcion"
    FOTOGRAFIA = "fotografia"
    PESO_MANUAL = "peso_manual"
    DESCONOCIDO = "desconocido"


# --- CT-001: crear solicitud ----------------------------------------------------


class Traslado(ContratoModel):
    origen: str = Field(min_length=1, max_length=200)
    destino: str = Field(min_length=1, max_length=200)
    distancia_km: float | None = Field(
        default=None, ge=0, le=5000, description="Puede quedar pendiente (null); no se inventa."
    )
    piso_origen: int = Field(default=0, ge=0, le=100, description="0 = planta baja")
    piso_destino: int = Field(default=0, ge=0, le=100)
    elevador_origen: bool = False
    elevador_destino: bool = False
    acceso: Codigo = "normal"


class SolicitudCotizacion(ContratoModel):
    """POST /api/cotizaciones"""

    tipo_servicio: Codigo = "mudanza"
    traslado: Traslado


class CotizacionCreada(BaseModel):
    cotizacion_id: str
    estado: Estado


# --- CT-002: inventario y evidencia ---------------------------------------------


class PesoRango(ContratoModel):
    """Peso unitario en kg: min <= estimado <= max."""

    min: Kilos | None = None
    estimado: Kilos
    max: Kilos | None = None

    @model_validator(mode="after")
    def _orden(self) -> "PesoRango":
        if self.min is not None and self.min > self.estimado:
            raise ValueError("peso_unitario_kg.min no puede ser mayor que estimado")
        if self.max is not None and self.max < self.estimado:
            raise ValueError("peso_unitario_kg.max no puede ser menor que estimado")
        return self


class ObjetoInventario(ContratoModel):
    id: str | None = Field(default=None, description="Lo asigna el servidor a las líneas nuevas.")
    grupo_id: str | None = Field(default=None, max_length=60)
    catalogo_id: str | None = Field(default=None, max_length=80)
    nombre: str = Field(min_length=1, max_length=120)
    categoria: str | None = Field(default=None, max_length=60)
    cantidad: int = Field(default=1, ge=1, le=500)
    medidas_cm: MedidasCm | None = None
    origen_medidas: OrigenDato = OrigenDato.DESCONOCIDO
    contenido: str | None = Field(default=None, max_length=200, description="Para cajas: ropa, libros…")
    peso_unitario_kg: PesoRango | None = None
    origen_peso: OrigenDato = OrigenDato.DESCONOCIDO
    requiere_revision: bool = False

    @model_validator(mode="after")
    def _origen_coherente(self) -> "ObjetoInventario":
        if (self.medidas_cm is None) != (self.origen_medidas is OrigenDato.DESCONOCIDO):
            raise ValueError("medidas_cm es null si y solo si origen_medidas es 'desconocido'")
        if (self.peso_unitario_kg is None) != (self.origen_peso is OrigenDato.DESCONOCIDO):
            raise ValueError("peso_unitario_kg es null si y solo si origen_peso es 'desconocido'")
        return self


class AccionRequerida(ContratoModel):
    id: str
    objeto_id: str | None = None
    grupo_id: str = Field(min_length=1, max_length=60)
    tipo: TipoAccion
    pregunta: str = Field(min_length=1, max_length=500)
    metodos_permitidos: list[MetodoRespuesta] = Field(min_length=1)
    bloquea_cotizacion: bool = True


class ResultadoAnalisis(ContratoModel):
    """Respuesta al analizar una foto o responder una acción."""

    cotizacion_id: str
    grupo_id: str = Field(min_length=1, max_length=60)
    intento: int = Field(ge=1, le=2, description="Máximo dos tomas por grupo en el MVP.")
    estado: Estado
    calidad: Calidad
    motivo: str = Field(default="", max_length=500)
    objetos: list[ObjetoInventario] = Field(default_factory=list, max_length=200)
    acciones_requeridas: list[AccionRequerida] = Field(default_factory=list)

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "cotizacion_id": "COT-001",
                    "grupo_id": "sala-01",
                    "intento": 1,
                    "estado": "awaiting_information",
                    "calidad": "ok",
                    "motivo": "",
                    "objetos": [
                        {
                            "id": "obj-001",
                            "grupo_id": "sala-01",
                            "catalogo_id": "sofa-3-plazas",
                            "nombre": "Sofá de 3 plazas",
                            "categoria": "sala",
                            "cantidad": 1,
                            "medidas_cm": [200, 90, 85],
                            "origen_medidas": "catalogo",
                            "contenido": None,
                            "peso_unitario_kg": {"min": 45, "estimado": 65, "max": 85},
                            "origen_peso": "catalogo",
                            "requiere_revision": False,
                        }
                    ],
                    "acciones_requeridas": [],
                }
            ]
        }
    )

    @model_validator(mode="after")
    def _motivo_si_repetir(self) -> "ResultadoAnalisis":
        if self.calidad is Calidad.REPETIR and not self.motivo:
            raise ValueError("motivo es obligatorio cuando calidad es 'repetir'")
        return self


# --- CT-004: responder preguntas y confirmar inventario -------------------------


class RespuestaAccion(ContratoModel):
    """POST /api/ai/cotizaciones/{id}/responder (ruta de P1)."""

    accion_id: str = Field(min_length=1, max_length=20)
    metodo: MetodoRespuesta
    descripcion: str | None = Field(default=None, max_length=1000)
    peso_unitario_kg: Kilos | None = None

    @model_validator(mode="after")
    def _datos_del_metodo(self) -> "RespuestaAccion":
        if self.metodo is MetodoRespuesta.FOTOGRAFIA:
            raise ValueError("una fotografía se envía por la ruta de análisis (CT-001), no aquí")
        if self.metodo is MetodoRespuesta.DESCRIPCION and not self.descripcion:
            raise ValueError("descripcion es obligatoria con el método 'descripcion'")
        if self.metodo is MetodoRespuesta.PESO_MANUAL and self.peso_unitario_kg is None:
            raise ValueError("peso_unitario_kg es obligatorio con el método 'peso_manual'")
        return self


class ConfirmacionInventario(ContratoModel):
    """POST /api/ai/cotizaciones/{id}/confirmar (ruta de P1): inventario completo editado."""

    inventario: list[ObjetoInventario] = Field(min_length=1, max_length=500)
    ids_eliminados: list[str] = Field(
        default_factory=list,
        max_length=500,
        description="COR-015.1: ids de objetos existentes que la persona quitó a propósito. Omitir un objeto sin listarlo aquí se rechaza.",
    )
    confirmado: Literal[True]


# --- CT-005: cálculo y entrega --------------------------------------------------


class VehiculoResumen(BaseModel):
    id: str
    nombre: str
    capacidad_m3: float
    carga_util_kg: float


class PrecioRango(BaseModel):
    min: Dinero
    max: Dinero
    moneda: str = Field(pattern=r"^[A-Z]{3}$")


class ResultadoCotizacion(BaseModel):
    """GET /api/cotizaciones/{cotizacion_id}"""

    cotizacion_id: str
    estado: Estado
    motivo: str | None = None
    volumen_m3: float | None = None
    volumen_con_margen_m3: float | None = None
    peso_estimado_kg: float | None = None
    peso_maximo_estimado_kg: float | None = None
    vehiculo: VehiculoResumen | None = None
    ayudantes: int | None = None
    precio: PrecioRango | None = None
    pdf_url: str | None = None
    caso_id: str | None = None
    # Extensión de P2: enlace público para seguir el caso (sin el cotizacion_id).
    seguimiento_url: str | None = None
    inventario: list[ObjetoInventario] = Field(default_factory=list)


# --- CT-006: consumo de IA ------------------------------------------------------

# Metadatos técnicos del evento: solo escalares y con límites, para que no se vuelva un
# volcado de la respuesta del proveedor. Los números van acotados a ±10^15: así JSONB
# no los reescribe en notación exponencial y el reintento idéntico vuelve igual de la BD.
NUMERO_METADATO_MAX = 10**15
ClaveMetadato = Annotated[str, StringConstraints(min_length=1, max_length=60, pattern=r"^[a-z0-9_]+$")]
ValorMetadato = (
    Annotated[str, StringConstraints(max_length=300)]
    | Annotated[int, Field(ge=-NUMERO_METADATO_MAX, le=NUMERO_METADATO_MAX)]
    | Annotated[float, Field(ge=-NUMERO_METADATO_MAX, le=NUMERO_METADATO_MAX, allow_inf_nan=False)]
    | bool
    | None
)


class EventoConsumoIA(ContratoModel):
    """Un intento real al proveedor de IA (también los fallidos o sin resultado).

    Costo: `costo_reportado_usd` es el que informa el proveedor; `costo_estimado_usd`, el
    que calcula P1 con su tarifa. Pueden venir los dos; ninguno = costo desconocido.
    """

    request_id: str = Field(min_length=1, max_length=100)
    cotizacion_id: str | None = Field(default=None, max_length=40)
    empresa_id: str = Field(default="demo", max_length=40)
    proveedor: str = Field(min_length=1, max_length=60)
    modelo: str = Field(min_length=1, max_length=120)
    tokens_entrada: int | None = Field(default=None, ge=0, le=ENTERO_MAX)
    tokens_salida: int | None = Field(default=None, ge=0, le=ENTERO_MAX)
    tokens_razonamiento: int | None = Field(default=None, ge=0, le=ENTERO_MAX)
    imagenes: int = Field(default=0, ge=0, le=10_000)
    # La BD guarda 8 decimales (NUMERIC(14,8)); el registro redondea a eso.
    costo_estimado_usd: Dinero | None = Field(default=None, ge=0, le=999_999)
    costo_reportado_usd: Dinero | None = Field(
        default=None, ge=0, le=999_999, description="Costo que informa el proveedor; manda sobre el estimado"
    )
    version_tarifa: str | None = Field(default=None, max_length=60)
    latencia_ms: int | None = Field(default=None, ge=0, le=ENTERO_MAX)
    estado: Codigo = Field(default="ok", max_length=40)
    simulado: bool = False
    fecha: datetime
    grupo_id: str | None = Field(default=None, min_length=1, max_length=60)
    metadatos: dict[ClaveMetadato, ValorMetadato] | None = Field(
        default=None,
        max_length=30,
        description="Datos técnicos extra (evidencia_id, generation_id, http_status…): solo escalares",
    )

    @model_validator(mode="after")
    def _sin_caracter_nulo(self) -> "EventoConsumoIA":
        # PostgreSQL no guarda \x00 en textos ni en JSONB: mejor 422 aquí que un error de la BD.
        textos = [v for v in self.__dict__.values() if isinstance(v, str)]
        textos += [v for v in (self.metadatos or {}).values() if isinstance(v, str)]
        if any("\x00" in texto for texto in textos):
            raise ValueError("los textos no pueden contener el carácter nulo (\\x00)")
        return self
