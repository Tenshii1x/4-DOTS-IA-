from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas.catalogo import (
    ItemCatalogo,
    RespuestaEnriquecer,
    SolicitudEnriquecer,
    TipoServicioOut,
    VehiculoCatalogo,
)
from app.services import catalogo as servicio

router = APIRouter(tags=["catálogo"])

TipoServicioQuery = Query(default="mudanza", pattern=r"^[a-z_]+$")


@router.get("/tipos-servicio", response_model=list[TipoServicioOut], summary="Servicios activos")
def tipos_servicio(db: Session = Depends(get_db)) -> list[TipoServicioOut]:
    return servicio.listar_tipos_servicio(db)


@router.get(
    "/catalogo",
    response_model=list[ItemCatalogo],
    summary="Lista o busca objetos del catálogo",
    description="Con `q` ordena por parecido (para corregir la lista en el frontend).",
)
def catalogo(
    tipo_servicio: str = TipoServicioQuery,
    q: str | None = Query(default=None, max_length=120),
    categoria: str | None = Query(default=None, max_length=60),
    limite: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[ItemCatalogo]:
    return servicio.listar_catalogo(db, tipo_servicio, q, categoria, limite)


@router.get(
    "/catalogo/buscar",
    response_model=ItemCatalogo | None,
    summary="Mejor coincidencia para un nombre (CT-003 buscar_objeto)",
    description="Devuelve `null` si no hay una coincidencia confiable.",
)
def buscar(
    nombre: str = Query(min_length=1, max_length=120),
    categoria: str | None = Query(default=None, max_length=60),
    contenido: str | None = Query(default=None, max_length=60),
    tipo_servicio: str = TipoServicioQuery,
    db: Session = Depends(get_db),
) -> ItemCatalogo | None:
    servicio.obtener_tipo_servicio(db, tipo_servicio)
    return servicio.buscar_objeto(db, nombre, categoria, contenido, tipo_servicio)


@router.post(
    "/catalogo/enriquecer",
    response_model=RespuestaEnriquecer,
    summary="Completa medidas y peso de una lista de objetos desde el catálogo",
)
def enriquecer(solicitud: SolicitudEnriquecer, db: Session = Depends(get_db)) -> RespuestaEnriquecer:
    servicio.obtener_tipo_servicio(db, solicitud.tipo_servicio)
    return RespuestaEnriquecer(
        objetos=[servicio.enriquecer_objeto(db, o, solicitud.tipo_servicio) for o in solicitud.objetos]
    )


@router.get("/vehiculos", response_model=list[VehiculoCatalogo], summary="Los vehículos disponibles")
def vehiculos(db: Session = Depends(get_db)) -> list[VehiculoCatalogo]:
    return servicio.listar_vehiculos(db)
