"""Réplica PROVISIONAL de los esquemas compartidos de P2 (CT-002).

Existe solo porque `backend/app/schemas/contrato.py` de P2 todavía no está en `develop`. Se copió de
`origin/feature/p2-docker-backend` @ 8f08f28 y actualizado (AI-006) a los límites y a `confirmar_cantidad` de
`origin/feature/backend` @ cfdf0ec (nombre ≤ 120, categoría ≤ 60, `catalogo_id` ≤ 80, `grupo_id` ≤ 60, cantidad 1–500, ≤ 200 objetos).
`schemas/contrato.py` usa los de P2 en cuanto estén disponibles; este archivo debe borrarse entonces.
NO es una fuente de verdad: ante cualquier diferencia manda P2.
"""

from decimal import Decimal
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer, model_validator

Dinero = Annotated[Decimal, PlainSerializer(float, return_type=float, when_used="json")]
Longitud = Annotated[float, Field(ge=0.1, le=2000)]  # cm (P2 cfdf0ec)
Kilos = Annotated[float, Field(ge=0.01, le=5000)]  # kg (P2 cfdf0ec)
MedidasCm = tuple[Longitud, Longitud, Longitud]  # [largo, ancho, alto] por unidad, en cm
Codigo = Annotated[str, Field(pattern=r"^[a-z_]+$")]


class ContratoModel(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class Estado(StrEnum):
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
    # ¿Es un objeto nuevo o el mismo de otra foto? (P2 cfdf0ec). AI-006 solo garantiza compatibilidad; no la genera (AI-007).
    CONFIRMAR_CANTIDAD = "confirmar_cantidad"


class MetodoRespuesta(StrEnum):
    DESCRIPCION = "descripcion"
    FOTOGRAFIA = "fotografia"
    PESO_MANUAL = "peso_manual"
    DESCONOCIDO = "desconocido"


class PesoRango(ContratoModel):
    """Peso unitario en kg: min <= estimado <= max; min y max opcionales."""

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
    contenido: str | None = Field(default=None, max_length=200)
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
    """Respuesta al analizar una foto o responder una acción (CT-002)."""

    cotizacion_id: str
    grupo_id: str = Field(min_length=1, max_length=60)
    intento: int = Field(ge=1, le=2, description="Máximo dos tomas por grupo en el MVP.")
    estado: Estado
    calidad: Calidad
    motivo: str = Field(default="", max_length=500)
    objetos: list[ObjetoInventario] = Field(default_factory=list, max_length=200)
    acciones_requeridas: list[AccionRequerida] = Field(default_factory=list)

    @model_validator(mode="after")
    def _motivo_si_repetir(self) -> "ResultadoAnalisis":
        if self.calidad is Calidad.REPETIR and not self.motivo:
            raise ValueError("motivo es obligatorio cuando calidad es 'repetir'")
        return self


class RespuestaAccion(ContratoModel):
    """POST /api/ai/cotizaciones/{id}/responder (ruta de P1). Réplica de P2 @ cfdf0ec (AI-007)."""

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
