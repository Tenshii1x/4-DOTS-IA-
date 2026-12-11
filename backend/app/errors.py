"""Formato único de errores de la API: {"error": {"codigo", "mensaje", "detalles"}}."""

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)

CODIGOS_HTTP = {
    400: "solicitud_invalida",
    401: "no_autorizado",
    403: "prohibido",
    404: "no_encontrado",
    405: "metodo_no_permitido",
    409: "conflicto",
    413: "archivo_demasiado_grande",
    422: "validacion",
    429: "limite_alcanzado",
    500: "error_interno",
    503: "servicio_no_disponible",
}


class AppError(Exception):
    """Error de negocio con código legible para el frontend y el agente."""

    def __init__(self, status_code: int, codigo: str, mensaje: str, detalles: Any = None):
        super().__init__(mensaje)
        self.status_code = status_code
        self.codigo = codigo
        self.mensaje = mensaje
        self.detalles = detalles


def error_response(status_code: int, codigo: str, mensaje: str, detalles: Any = None) -> JSONResponse:
    cuerpo: dict[str, Any] = {"codigo": codigo, "mensaje": mensaje}
    if detalles is not None:
        cuerpo["detalles"] = detalles
    return JSONResponse(status_code=status_code, content={"error": cuerpo})


async def _app_error_handler(_: Request, exc: AppError) -> JSONResponse:
    return error_response(exc.status_code, exc.codigo, exc.mensaje, exc.detalles)


async def _http_error_handler(_: Request, exc: StarletteHTTPException) -> JSONResponse:
    codigo = CODIGOS_HTTP.get(exc.status_code, "error_http")
    mensaje = exc.detail if isinstance(exc.detail, str) else codigo
    return error_response(exc.status_code, codigo, mensaje)


async def _validation_error_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    detalles = [
        {"campo": ".".join(str(parte) for parte in err["loc"]), "mensaje": err["msg"]}
        for err in exc.errors()
    ]
    return error_response(422, "validacion", "Los datos enviados no son válidos", detalles)


async def _data_error_handler(_: Request, exc: DataError) -> JSONResponse:
    # Red de seguridad: los esquemas ya limitan largos y rangos. Sin detalles de la BD en la respuesta.
    logger.warning("Dato rechazado por la BD: %s", exc.orig.__class__.__name__)
    return error_response(422, "dato_fuera_de_rango", "Algún dato es demasiado largo o está fuera de rango")


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _app_error_handler)
    app.add_exception_handler(StarletteHTTPException, _http_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_error_handler)
    app.add_exception_handler(DataError, _data_error_handler)
