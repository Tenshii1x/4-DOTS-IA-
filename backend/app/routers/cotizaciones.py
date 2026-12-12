"""Rutas públicas de P2 para cotizaciones.

Analizar fotos, responder preguntas y confirmar están en /api/ai/cotizaciones/...
(app.routers.ia), que une el agente de IA con app.services.cotizaciones.

Acceso en el MVP sin login: quien tiene el cotizacion_id (aleatorio, no adivinable) es
quien creó la cotización; el listado del panel pide además X-Panel-Token.
"""

from fastapi import APIRouter, Depends, Path, Query, Response, status
from sqlalchemy.orm import Session

from app.ai_agents.persistencia import puente
from app.db import get_db
from app.errors import AppError
from app.schemas.contrato import (
    CotizacionCreada,
    Estado,
    ResultadoCotizacion,
    SolicitudCotizacion,
    Traslado,
)
from app.schemas.caso import CasoRegistrado
from app.schemas.cotizacion import (
    EstadoCotizacion,
    ResolucionRevision,
    ResumenCotizacion,
    RevisionRegistrada,
    RevisionResuelta,
)
from app.seguridad import exigir_token_panel
from app.services import casos
from app.services import cotizaciones as servicio

router = APIRouter(prefix="/cotizaciones", tags=["cotizaciones"])

CotizacionId = Path(min_length=1, max_length=40, examples=["COT-7KQ2M9XH4PRTWB5NC8DJ3FGA6E"])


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
    description="Requiere el encabezado `X-Panel-Token` con el valor de `PANEL_TOKEN`.",
    dependencies=[Depends(exigir_token_panel)],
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


@router.get(
    "/{cotizacion_id}/pdf",
    summary="Descargar el PDF de la cotización (CT-005)",
    description="404 `pdf_no_disponible` hasta que la cotización quede completada y el PDF exista.",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}}},
)
def descargar_pdf(cotizacion_id: str = CotizacionId, db: Session = Depends(get_db)) -> Response:
    contenido, nombre = casos.obtener_pdf(db, cotizacion_id)
    return Response(
        content=contenido,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="{nombre}"',
            "Cache-Control": "no-store",  # trae datos del cliente
        },
    )


@router.post(
    "/{cotizacion_id}/caso",
    response_model=CasoRegistrado,
    summary="Registrar el caso de una cotización completada (idempotente)",
    description=(
        "Confirmar el inventario ya lo registra solo. Esta ruta sirve para reintentar: "
        "devuelve el mismo caso y genera el PDF si antes falló."
    ),
)
def registrar_caso(cotizacion_id: str = CotizacionId, db: Session = Depends(get_db)) -> CasoRegistrado:
    caso = casos.registrar_caso(db, cotizacion_id)
    db.commit()
    return caso


@router.post(
    "/{cotizacion_id}/revision",
    response_model=RevisionResuelta,
    summary="Resolver una cotización en revisión manual (panel del negocio)",
    description=(
        "Requiere `X-Panel-Token`. Solo para cotizaciones en `manual_review` (si no, 409). "
        "`recalcular`: aplica el inventario o traslado corregidos y las reglas; termina en "
        "`completed` con caso y PDF, o sigue en `manual_review` con el motivo nuevo. "
        "`precio_manual`: el negocio fija vehículo, ayudantes y precio; termina en `completed`. "
        "Las preguntas pendientes quedan resueltas y la nota es interna (no va al cliente)."
    ),
    dependencies=[Depends(exigir_token_panel)],
)
def resolver_revision(
    resolucion: ResolucionRevision, cotizacion_id: str = CotizacionId, db: Session = Depends(get_db)
) -> RevisionResuelta:
    # COR-016: primero la recuperación de P1 (operaciones persistentes vencidas, sin reenviar), después la heredada de P2 (grupos sin operación de P1).
    vigentes = puente.recuperar_para_revision(db, cotizacion_id)
    servicio.liberar_analisis_vencidos(db, cotizacion_id)
    db.commit()  # lo recuperado queda persistido aunque la resolución se rechace
    if vigentes:  # una operación de P1 sigue dentro de su plazo: no se completa la revisión con un análisis activo
        raise AppError(409, "estado_incompatible", "Espera a que termine el análisis de la foto", {"grupos": vigentes})
    resuelta = servicio.resolver_revision(db, cotizacion_id, resolucion)
    db.commit()
    return resuelta


@router.get(
    "/{cotizacion_id}/revisiones",
    response_model=list[RevisionRegistrada],
    summary="Historial de revisiones manuales (panel del negocio)",
    description="Requiere `X-Panel-Token`. Incluye la nota interna de cada resolución.",
    dependencies=[Depends(exigir_token_panel)],
)
def revisiones(cotizacion_id: str = CotizacionId, db: Session = Depends(get_db)) -> list[RevisionRegistrada]:
    return servicio.listar_revisiones(db, cotizacion_id)
