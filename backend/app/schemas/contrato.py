"""Contrato JSON que conecta visión (P1), backend (P2) y frontend (P3).

Un solo formato: lista de objetos con nombre, cantidad y medidas, más
la calidad de la foto ("ok" o "repetir") y el motivo cuando hay que repetir.
Cualquier cambio aquí se avisa al equipo antes del PR.
"""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Calidad(StrEnum):
    OK = "ok"
    REPETIR = "repetir"


class ContratoModel(BaseModel):
    # extra="forbid": un campo mal escrito ("cantidd") falla en vez de perderse en silencio.
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class Medidas(ContratoModel):
    largo_cm: float = Field(gt=0, le=2000, description="Lado más largo, en centímetros")
    ancho_cm: float = Field(gt=0, le=1000, description="Profundidad, en centímetros")
    alto_cm: float = Field(gt=0, le=1000, description="Altura, en centímetros")


class ObjetoDetectado(ContratoModel):
    nombre: str = Field(min_length=1, max_length=120, examples=["sofá 3 plazas"])
    cantidad: int = Field(default=1, ge=1, le=500)
    medidas: Medidas | None = Field(
        default=None,
        description="Null si la visión no las estima; el catálogo de medidas las completa.",
    )
    peso_kg: float | None = Field(default=None, gt=0, le=20000)
    estimado: bool = Field(
        default=False,
        description="True si las medidas son una estimación que la persona debe revisar.",
    )


class ResultadoVision(ContratoModel):
    tipo_servicio: str = Field(
        default="mudanza",
        pattern=r"^[a-z_]+$",
        description="Código del tipo de servicio: mudanza, materiales…",
    )
    calidad: Calidad
    motivo: str | None = Field(
        default=None,
        max_length=500,
        description="Qué foto falta y por qué. Obligatorio si calidad es 'repetir'.",
    )
    objetos: list[ObjetoDetectado] = Field(default_factory=list, max_length=200)

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "tipo_servicio": "mudanza",
                    "calidad": "ok",
                    "motivo": None,
                    "objetos": [
                        {
                            "nombre": "sofá 3 plazas",
                            "cantidad": 1,
                            "medidas": {"largo_cm": 210, "ancho_cm": 90, "alto_cm": 85},
                            "peso_kg": 45,
                            "estimado": False,
                        }
                    ],
                },
                {
                    "tipo_servicio": "mudanza",
                    "calidad": "repetir",
                    "motivo": "El clóset tapa la cama; toma la foto desde la puerta.",
                    "objetos": [{"nombre": "clóset", "cantidad": 1}],
                },
            ]
        }
    )

    @model_validator(mode="after")
    def _reglas_de_calidad(self) -> "ResultadoVision":
        if self.calidad is Calidad.REPETIR and not self.motivo:
            raise ValueError("motivo es obligatorio cuando calidad es 'repetir'")
        if self.calidad is Calidad.OK and not self.objetos:
            raise ValueError("objetos no puede estar vacío cuando calidad es 'ok'")
        return self
