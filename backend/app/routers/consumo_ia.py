"""Consumo de IA en el panel del negocio (CT-006). Todo pide X-Panel-Token.

No hay ruta para registrar: P1 llama a registrar_consumo_ia() en Python.
"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas.consumo import ResumenConsumo
from app.schemas.contrato import EventoConsumoIA
from app.seguridad import exigir_token_panel
from app.services import consumo_ia as servicio

router = APIRouter(prefix="/consumo-ia", tags=["consumo-ia"], dependencies=[Depends(exigir_token_panel)])

FiltroCotizacion = Query(default=None, min_length=1, max_length=40, description="Solo esta cotización")


@router.get(
    "",
    response_model=ResumenConsumo,
    summary="Costo de IA acumulado y por cotización",
    description=(
        "Los simulados (mocks) van aparte y no suman al gasto. `llamadas_sin_costo` > 0 "
        "indica que faltan registros de costo y el gasto real puede ser mayor."
    ),
)
def resumen(
    cotizacion_id: str | None = FiltroCotizacion,
    limite: int = Query(default=50, ge=1, le=200, description="Máximo de cotizaciones en el desglose"),
    db: Session = Depends(get_db),
) -> ResumenConsumo:
    return servicio.resumen_consumo(db, cotizacion_id, limite)


@router.get("/eventos", response_model=list[EventoConsumoIA], summary="Llamadas al proveedor, recientes primero")
def eventos(
    cotizacion_id: str | None = FiltroCotizacion,
    simulado: bool | None = Query(default=None, description="true: solo mocks; false: solo reales"),
    grupo_id: str | None = Query(default=None, min_length=1, max_length=60, description="Solo este grupo; exige cotizacion_id"),
    limite: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[EventoConsumoIA]:
    return servicio.listar_eventos(db, cotizacion_id, simulado, limite, grupo_id)
