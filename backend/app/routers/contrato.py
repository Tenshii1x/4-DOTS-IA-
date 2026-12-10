from fastapi import APIRouter
from pydantic import BaseModel

from app.schemas.contrato import ResultadoVision

router = APIRouter(prefix="/contrato", tags=["contrato"])


class ValidacionContrato(BaseModel):
    valido: bool
    resultado: ResultadoVision


@router.post(
    "/validar",
    response_model=ValidacionContrato,
    summary="Comprueba que un resultado de visión cumple el contrato JSON",
    description=(
        "P1 puede mandar aquí la salida del modelo de visión para comprobar el formato. "
        "Si no cumple, responde 422 con la lista de campos que fallan."
    ),
)
def validar_contrato(resultado: ResultadoVision) -> ValidacionContrato:
    return ValidacionContrato(valido=True, resultado=resultado)
