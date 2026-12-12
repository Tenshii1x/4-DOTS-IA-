"""AI-009.A: `POST /api/ai/cotizaciones/{cotizacion_id}/analizar` (multipart). Ruta de P1; la monta `app.main` bajo `/api`.

Campos: `imagen` (archivo; el frontend actual lo manda como `fotos`, se acepta ese alias), `grupo_id`, `accion_id` (opcional). Cabeceras:
`Idempotency-Key` / `X-Client-Action-ID` (el mismo valor). El servidor decide el intento, el estado, el proveedor y el modelo: nada de eso se
lee del cliente. Los errores usan el formato común de P2 (`{"error": {"codigo", "mensaje", "detalles"}}`).
"""

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from starlette.datastructures import UploadFile
from starlette.requests import ClientDisconnect
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.ai_agents import operacion as op
from app.ai_agents import recepcion, servicio
from app.ai_agents.persistencia.repositorio import Repositorio
from app.db import SessionLocal
from app.errors import AppError, error_response
from app.schemas.cotizacion import AnalisisFoto

router = APIRouter(prefix="/ai", tags=["ai"])


def sesiones():
    """Fábrica de sesiones del análisis (cada operación abre las suyas, cortas). Dependencia sustituible en pruebas (p. ej. sesiones sobre una transacción)."""
    return SessionLocal


def _error(exc: op.ErrorOperacion) -> JSONResponse:
    respuesta = error_response(exc.status, exc.codigo, exc.mensaje, exc.detalles)
    if exc.codigo in ("operacion_en_curso", "grupo_ocupado"):
        respuesta.headers["Retry-After"] = "5"
    if exc.status in (408, 413):
        respuesta.headers["Connection"] = "close"
    return respuesta


async def _recibir(request: Request) -> tuple[bytes, str, str | None]:
    """COR-014.1: recibe el multipart con tope de bytes acumulados y plazo total ANTES de analizarlo; nada se reserva si esto falla."""
    limite_imagen, limite_cuerpo = recepcion.max_imagen_bytes(), recepcion.max_cuerpo_bytes()
    recepcion.rechazar_si_declarado_excede(request.headers, limite_cuerpo)
    limitada = Request(request.scope, receive=recepcion.receive_limitado(request.receive, limite_cuerpo, recepcion.plazo_recepcion_s()))
    try:
        async with limitada.form(max_files=2, max_fields=8, max_part_size=recepcion.MAX_CAMPO_BYTES) as form:
            archivos = [v for k, v in form.multi_items() if k in ("imagen", "fotos") and isinstance(v, UploadFile)]
            if len(archivos) != 1:
                raise AppError(422, "imagen_requerida", "Envía exactamente una fotografía en el campo «imagen».")
            grupo_id, accion_id = form.get("grupo_id"), form.get("accion_id")
            if not isinstance(grupo_id, str) or not grupo_id:
                raise AppError(422, "grupo_requerido", "Falta el campo «grupo_id».")
            if accion_id is not None and not isinstance(accion_id, str):
                raise AppError(422, "accion_invalida", "accion_id debe ser texto.")
            if archivos[0].size is not None and archivos[0].size > limite_imagen:
                raise op.ErrorOperacion(413, "imagen_demasiado_grande", f"La imagen supera el máximo de {limite_imagen / 1024 / 1024:g} MB.")
            datos = await archivos[0].read(limite_imagen + 1)  # nunca más de límite+1 bytes
            if len(datos) > limite_imagen:
                raise op.ErrorOperacion(413, "imagen_demasiado_grande", f"La imagen supera el máximo de {limite_imagen / 1024 / 1024:g} MB.")
    except StarletteHTTPException as exc:
        if exc.status_code == 400:
            raise AppError(422, "multipart_invalido", "Cuerpo multipart inválido o con demasiados campos o archivos.") from exc
        raise
    return datos, grupo_id, accion_id


_ESQUEMA_MULTIPART = {"requestBody": {"required": True, "content": {"multipart/form-data": {"schema": {
    "type": "object", "required": ["imagen", "grupo_id"],
    "properties": {"imagen": {"type": "string", "format": "binary", "description": "Una fotografía JPEG, PNG o WebP."},
                   "grupo_id": {"type": "string", "minLength": 1, "maxLength": 60},
                   "accion_id": {"type": "string", "description": "Opcional: la AccionRequerida a la que responde la foto."}}}}}}}


@router.post(
    "/cotizaciones/{cotizacion_id}/analizar",
    response_model=AnalisisFoto,
    summary="Analiza UNA fotografía de un grupo y devuelve el inventario consolidado del grupo",
    description="Máx. 2 fotografías aceptadas por grupo y 6 por cotización; un fallo técnico no consume fotografía (3 acumulados → manual_review). "
    "Repetir la petición con la misma `Idempotency-Key` devuelve el resultado guardado sin llamar otra vez al proveedor.",
    openapi_extra=_ESQUEMA_MULTIPART,
)
async def analizar(cotizacion_id: str, request: Request, fabrica=Depends(sesiones)) -> JSONResponse:
    try:
        datos, grupo_id, accion_id = await _recibir(request)
    except op.ErrorOperacion as exc:
        return _error(exc)
    except ClientDisconnect:  # el cliente cortó durante la recepción: no se reservó nada
        return error_response(400, "cliente_desconectado", "La conexión se cerró antes de recibir la petición completa.")

    try:
        clave = op.resolver_clave(request.headers.get("idempotency-key"), request.headers.get("x-client-action-id"))
        peticion = servicio.Peticion(cotizacion_id=cotizacion_id, grupo_id=grupo_id, accion_id=accion_id or None, clave=clave, datos=datos)
        resultado = await servicio.analizar(Repositorio(fabrica), fabrica, peticion)
    except op.ErrorOperacion as exc:
        return _error(exc)

    cabeceras = {"Cache-Control": "no-store"}
    if hasattr(resultado, "fotos_usadas"):  # ejecución nueva
        cabeceras |= {"X-Simulado": "true" if resultado.simulado else "false", "X-Fotos-Usadas": str(resultado.fotos_usadas),
                      "X-Fotos-Restantes": str(resultado.fotos_restantes)}
    else:  # reproducción: lo guardado, sin ejecutar nada
        cabeceras["Idempotent-Replayed"] = "true"
    return JSONResponse(resultado.cuerpo, status_code=resultado.status, headers=cabeceras)
