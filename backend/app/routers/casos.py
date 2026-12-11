"""Seguimiento público del caso y gestión de casos en el panel del negocio (CT-005)."""

from fastapi import APIRouter, Depends, Path, Query, Response
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas.caso import CambioEstadoCaso, CasoPanel, EstadoCaso, Seguimiento
from app.seguridad import exigir_token_panel
from app.services import casos as servicio

router = APIRouter(tags=["casos"])

CasoId = Path(pattern=r"^CASO-\d{6,}$", examples=["CASO-000123"])
TokenSeguimiento = Path(min_length=20, max_length=64)


@router.get(
    "/seguimiento/{token}",
    response_model=Seguimiento,
    summary="Estado del caso para quien tenga el enlace",
    description="Público. No muestra el cotizacion_id, direcciones ni notas internas.",
)
def seguimiento(response: Response, token: str = TokenSeguimiento, db: Session = Depends(get_db)) -> Seguimiento:
    response.headers["Cache-Control"] = "no-store"
    return servicio.consultar_seguimiento(db, token)


panel = APIRouter(
    prefix="/casos",
    tags=["casos"],
    dependencies=[Depends(exigir_token_panel)],
)


@panel.get("", response_model=list[CasoPanel], summary="Listar casos (panel del negocio)")
def listar(
    estado: EstadoCaso | None = Query(default=None),
    limite: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[CasoPanel]:
    return servicio.listar_casos(db, estado, limite)


@panel.get("/{caso_id}", response_model=CasoPanel, summary="Detalle e historial de un caso")
def detalle(caso_id: str = CasoId, db: Session = Depends(get_db)) -> CasoPanel:
    return servicio.detalle_caso(db, caso_id)


@panel.patch(
    "/{caso_id}/estado",
    response_model=CasoPanel,
    summary="Avanzar el caso (contactado, programado, en_curso, completado o cancelado)",
    description="completado y cancelado son finales: después responde 409 `caso_cerrado`.",
)
def cambiar_estado(
    cambio: CambioEstadoCaso, caso_id: str = CasoId, db: Session = Depends(get_db)
) -> CasoPanel:
    actualizado = servicio.cambiar_estado(db, caso_id, cambio)
    db.commit()
    return actualizado


router.include_router(panel)
