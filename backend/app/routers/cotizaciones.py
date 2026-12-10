"""Rutas públicas de P2 para cotizaciones.

Analizar fotos, responder preguntas y confirmar son rutas de P1 (/api/ai/cotizaciones/...),
que usan las funciones de app.services.cotizaciones.
"""

from fastapi import APIRouter, Depends, Path, Query, status
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas.contrato import (
    CotizacionCreada,
    Estado,
    ResultadoCotizacion,
    SolicitudCotizacion,
    Traslado,
)
from app.schemas.cotizacion import EstadoCotizacion, ResumenCotizacion
from app.services import cotizaciones as servicio

router = APIRouter(prefix="/cotizaciones", tags=["cotizaciones"])

CotizacionId = Path(min_length=1, max_length=20, examples=["COT-000001"])


@router.post(
    "",
    response_model=CotizacionCreada,
    status_code=status.HTTP_201_CREATED,
    summary="Crear una solicitud con los datos del traslado (CT-001)",
)
def crear(solicitud: SolicitudCotizacion, db: Session = Depends(get_db)) -> CotizacionCreada:
    creada = servicio.crear_cotizacion(db, solicitud)
    db.commit()
    return creada


@router.get(
    "",
    response_model=list[ResumenCotizacion],
    summary="Listar las solicitudes de la empresa (panel del negocio)",
)
def listar(
    estado: Estado | None = Query(default=None),
    limite: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[ResumenCotizacion]:
    return servicio.listar_cotizaciones(db, estado, limite)


@router.get(
    "/{cotizacion_id}",
    response_model=ResultadoCotizacion,
    summary="Resultado e inventario confirmado (CT-005)",
)
def resultado(cotizacion_id: str = CotizacionId, db: Session = Depends(get_db)) -> ResultadoCotizacion:
    return servicio.obtener_resultado(db, cotizacion_id)


@router.get(
    "/{cotizacion_id}/estado",
    response_model=EstadoCotizacion,
    summary="Todo lo necesario para reanudar: inventario, preguntas pendientes, grupos y versión",
)
def estado(cotizacion_id: str = CotizacionId, db: Session = Depends(get_db)) -> EstadoCotizacion:
    return servicio.recuperar_estado(db, cotizacion_id)


@router.put(
    "/{cotizacion_id}/traslado",
    response_model=EstadoCotizacion,
    summary="Actualizar el traslado (p. ej. la distancia que quedó pendiente)",
    description="Si cambia algo, sube la versión e invalida una confirmación previa.",
)
def actualizar_traslado(
    traslado: Traslado, cotizacion_id: str = CotizacionId, db: Session = Depends(get_db)
) -> EstadoCotizacion:
    actualizado = servicio.actualizar_traslado(db, cotizacion_id, traslado)
    db.commit()
    return actualizado
