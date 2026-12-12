"""Rutas del agente de IA de P2: responder preguntas y confirmar el inventario (CT-004 / CT-005).

INT-002: `POST /api/ai/cotizaciones/{id}/analizar` ya NO está aquí; su única implementación es la de P1 (`app.ai_agents.router`: recepción
limitada, límites de fotos y llamadas, CT-006 e idempotencia persistente). Estas rutas usan la lógica semántica de P1 (`app.ai_agents.persistencia.puente`)
y los servicios de P2; la lógica vive en `app.services.agente`.

Mismo acceso que las demás rutas de la cotización: quien tiene el cotizacion_id.
Idempotency-Key (o X-Client-Action-ID): un reintento con la misma llave devuelve la
misma respuesta (encabezado Idempotent-Replayed: true) en vez de repetir la acción.
"""

import re

from fastapi import APIRouter, Depends, Header
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import AppError
from app.routers.cotizaciones import CotizacionId
from app.schemas.contrato import ConfirmacionInventario, RespuestaAccion
from app.schemas.cotizacion import EstadoCotizacion
from app.services import agente

router = APIRouter(prefix="/ai/cotizaciones", tags=["agente de IA"])

_CLAVE = re.compile(r"^[A-Za-z0-9._:-]{8,100}$")

def clave_idempotencia(
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    client_action_id: str | None = Header(default=None, alias="X-Client-Action-ID"),
) -> str | None:
    clave = idempotency_key or client_action_id
    if clave is not None and not _CLAVE.match(clave):
        raise AppError(
            422,
            "idempotency_key_invalida",
            "Idempotency-Key debe tener de 8 a 100 caracteres: letras, números, '.', '_', ':' o '-'",
        )
    return clave


def _respuesta(cuerpo: dict, repetida: bool) -> JSONResponse:
    return JSONResponse(cuerpo, headers={"Idempotent-Replayed": "true"} if repetida else None)


@router.post(
    "/{cotizacion_id}/responder",
    response_model=EstadoCotizacion,
    summary="Responder una pregunta del agente (CT-004)",
    description=(
        "`peso_manual` fija el peso; `desconocido` deja el objeto para revisión; `descripcion` "
        "en una caja cerrada ('libros', 'trastes de cocina') le pone el peso de esa caja del "
        "catálogo, o la deja para revisión si no se reconoce. Para responder con otra foto, "
        "usa /analizar con el mismo grupo_id. Devuelve el inventario y las preguntas pendientes."
    ),
)
def responder(
    respuesta: RespuestaAccion,
    cotizacion_id: str = CotizacionId,
    clave: str | None = Depends(clave_idempotencia),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return _respuesta(*agente.responder(db, cotizacion_id, respuesta, clave))


@router.post(
    "/{cotizacion_id}/confirmar",
    response_model=EstadoCotizacion,
    summary="Confirmar el inventario y calcular la cotización (CT-004 / CT-005)",
    description=(
        "Inventario completo editado por el usuario. Si no falta nada, calcula: queda en "
        "`completed` con caso y PDF (el precio se lee con GET /api/cotizaciones/{id}). Si quedan "
        "preguntas o datos críticos, queda en `manual_review` con el motivo."
    ),
)
def confirmar(
    confirmacion: ConfirmacionInventario,
    cotizacion_id: str = CotizacionId,
    clave: str | None = Depends(clave_idempotencia),
    db: Session = Depends(get_db),
) -> JSONResponse:
    return _respuesta(*agente.confirmar(db, cotizacion_id, confirmacion, clave))
