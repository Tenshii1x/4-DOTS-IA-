"""Rutas del agente de IA: analizar fotos, responder preguntas y confirmar el inventario.

Son las que llama el frontend (frontend/src/api.ts). Unen el agente de P1
(app.ai_agents) con los servicios de P2; la lógica vive en app.services.agente.

Mismo acceso que las demás rutas de la cotización: quien tiene el cotizacion_id.
Idempotency-Key (o X-Client-Action-ID): un reintento con la misma llave devuelve la
misma respuesta (encabezado Idempotent-Replayed: true) en vez de repetir la acción.
"""

import asyncio
import re
from pathlib import PurePath

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.db import get_db
from app.errors import AppError
from app.routers.cotizaciones import CotizacionId
from app.schemas.contrato import ConfirmacionInventario, RespuestaAccion
from app.schemas.cotizacion import AnalisisFoto, EstadoCotizacion
from app.services import agente, cotizaciones

router = APIRouter(prefix="/ai/cotizaciones", tags=["agente de IA"])

_CLAVE = re.compile(r"^[A-Za-z0-9._:-]{8,100}$")
_GRUPO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,59}$")
MAX_CAMPO_BYTES = 4 * 1024
SOBRECARGA_MULTIPART = 1024 * 1024  # el cuerpo puede medir la foto + esto

_ESQUEMA_MULTIPART = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["grupo_id", "fotos"],
                    "properties": {
                        "grupo_id": {
                            "type": "string",
                            "maxLength": 60,
                            "description": "Área o grupo de la foto (p. ej. 'sala-1'). Máximo 2 fotos por grupo.",
                        },
                        "fotos": {"type": "string", "format": "binary", "description": "Una foto JPEG, PNG o WebP"},
                    },
                }
            }
        },
    }
}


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
    "/{cotizacion_id}/analizar",
    response_model=AnalisisFoto,
    summary="Analizar una foto de un grupo (CT-001b / CT-002)",
    description=(
        "Multipart con `grupo_id` y una foto en `fotos`. Devuelve los objetos y las preguntas "
        "de ese grupo. `simulado: true` = proveedor Mock (los objetos no salen de la foto). "
        "Errores: 409 `intentos_agotados` (3.ª foto del grupo), 413 foto demasiado grande, "
        "422 foto inválida, 429 límite de uso, 503 proveedor no configurado o caído "
        "(la foto no cuenta como intento)."
    ),
    openapi_extra=_ESQUEMA_MULTIPART,
)
async def analizar(
    request: Request,
    cotizacion_id: str = CotizacionId,
    clave: str | None = Depends(clave_idempotencia),
    db: Session = Depends(get_db),
) -> JSONResponse:
    await run_in_threadpool(_existe, db, cotizacion_id)  # 404 antes de recibir la foto
    limite = agente.max_imagen_bytes()
    largo = request.headers.get("content-length")
    if largo and largo.isdigit() and int(largo) > limite + SOBRECARGA_MULTIPART:
        raise _foto_grande(limite)
    cuerpo_limitado = _con_tope(request, limite + SOBRECARGA_MULTIPART, limite, agente.tiempo_subida_s())
    try:
        async with cuerpo_limitado.form(max_files=1, max_fields=4, max_part_size=MAX_CAMPO_BYTES) as form:
            grupo_id, foto = form.get("grupo_id"), form.get("fotos") or form.get("foto")
            if not isinstance(grupo_id, str) or not _GRUPO.match(grupo_id.strip()):
                raise AppError(422, "grupo_invalido", "Falta grupo_id o no es válido (letras, números, '-', '_')")
            if not isinstance(foto, UploadFile):
                raise AppError(422, "foto_requerida", "Falta la foto en el campo 'fotos'")
            datos = await foto.read(limite + 1)
            nombre = PurePath((foto.filename or "foto").replace("\\", "/")).name[:200] or "foto"
    except StarletteHTTPException as exc:  # multipart malformado o con demasiadas partes
        raise AppError(422, "multipart_invalido", "No se pudo leer la foto enviada") from exc
    if len(datos) > limite:
        raise _foto_grande(limite)
    if not datos:
        raise AppError(422, "foto_vacia", "La foto está vacía")

    cuerpo, repetida = await agente.analizar_foto(db, cotizacion_id, grupo_id.strip(), datos, nombre, clave)
    return _respuesta(cuerpo, repetida)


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


def _existe(db: Session, cotizacion_id: str) -> None:
    cotizaciones.cargar(db, cotizacion_id)
    # Suelta la conexión: no se retiene una conexión de la BD mientras llega la foto
    # (una subida lenta no puede agotar el pool del resto de la API).
    db.commit()


def _con_tope(request: Request, maximo: int, limite_foto: int, tiempo_s: float) -> Request:
    """La misma petición, pero corta con 413 al pasar `maximo` bytes y con 408 si tarda más
    de `tiempo_s` en llegar.

    Sin esto, un envío sin Content-Length (chunked) se escribiría entero a disco antes de
    poder medirlo: Starlette solo limita los campos de texto, no los archivos.
    """
    recibidos = 0
    recibir = request.receive
    fin = asyncio.get_running_loop().time() + tiempo_s

    async def receive():
        nonlocal recibidos
        restante = fin - asyncio.get_running_loop().time()
        try:
            mensaje = await asyncio.wait_for(recibir(), timeout=max(restante, 0.001))
        except TimeoutError:
            raise AppError(408, "subida_lenta", "La foto tardó demasiado en llegar; vuelve a intentarlo") from None
        if mensaje["type"] == "http.request":
            recibidos += len(mensaje.get("body", b""))
            if recibidos > maximo:
                raise _foto_grande(limite_foto)
        return mensaje

    return Request(request.scope, receive)


def _foto_grande(limite: int) -> AppError:
    return AppError(413, "imagen_demasiado_grande", f"La foto supera el máximo de {limite / 1024 / 1024:g} MB")
