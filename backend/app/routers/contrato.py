from fastapi import APIRouter
from pydantic import BaseModel

from app.schemas.contrato import ResultadoAnalisis

router = APIRouter(prefix="/contrato", tags=["contrato"])


class ValidacionContrato(BaseModel):
    valido: bool
    resultado: ResultadoAnalisis


@router.post(
    "/validar",
    response_model=ValidacionContrato,
    summary="Comprueba que un resultado de análisis cumple el contrato CT-002",
    description=(
        "P1 puede mandar aquí la salida del agente para comprobar el formato. "
        "Si no cumple, responde 422 con la lista de campos que fallan."
    ),
)
def validar_contrato(resultado: ResultadoAnalisis) -> ValidacionContrato:
    return ValidacionContrato(valido=True, resultado=resultado)
