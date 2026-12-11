"""Laboratorio de desarrollo del agente de IA (AI-003): FastAPI independiente, solo Mock.

NO forma parte de `backend/app/main.py` de P2. Sin proveedores reales ni credenciales de IA.

Orden de defensa de cada petición (middleware ASGI puro `GuardiaLab`, ANTES de que FastAPI lea el cuerpo):
  1. Laboratorio deshabilitado (defecto)  -> 404 (solo /health sigue disponible).
  2. Ruta no pública sin token válido     -> 401; demasiados fallos -> 429. No se lee ni parsea el cuerpo.
  3. Límite del cuerpo HTTP completo      -> 413. Por `Content-Length` (rechazo sin leer nada) y contando los
                                            bytes realmente recibidos (sin Content-Length, fragmentado o con
                                            Content-Length falso); se corta la recepción al superar el límite.
  4. FastAPI: el multipart se parsea con límite de archivos/campos y se valida cada foto (firma y tamaño).
Las fotos se analizan en memoria y NO se guardan; los archivos temporales de Starlette se cierran siempre.
Escucha en 127.0.0.1; el túnel lo inicia la persona, nunca este código.
"""

import hashlib
import json
import os
import secrets
import time
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.security import APIKeyHeader
from pydantic import BaseModel
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.requests import ClientDisconnect

from app.ai_agents.agents import AgenteAnalisis
from app.ai_agents.providers import ErrorProveedor, MockProvider
from app.ai_agents.providers.mock import ESCENARIOS
from app.ai_agents.schemas.analisis import ImagenEntrada, RespuestaAgente, SolicitudAnalisis
from app.ai_agents.schemas.contrato import FUENTE_CONTRATO
from app.ai_agents.tools import FakeBackendTools

TOKEN_MIN_LEN = 16
MAX_FALLOS_POR_MINUTO = 10
VENTANA_FALLOS_S = 60
MAX_JSON_BYTES = 64 * 1024  # cuerpo máximo de cualquier ruta que no sube fotos
MAX_ARCHIVOS = 1  # partes de archivo por petición multipart
MAX_CAMPOS = 8  # campos de texto por petición multipart (se usan 5)
MAX_CAMPO_BYTES = 4 * 1024  # tamaño máximo de un campo de texto
SOBRECARGA_MULTIPART_MB = 1.0  # cuerpo HTTP máximo = foto máxima + esto (por defecto)

_STATIC = Path(__file__).parent / "static"
_RUTA_SUBIDA = "/analizar"
# Lo único accesible sin token: la interfaz (para poder introducir el token), su CSS/JS, la salud y Swagger.
_RUTAS_PUBLICAS = {"/", "/health", "/static/lab.js", "/static/lab.css", "/docs", "/openapi.json",
                   "/docs/oauth2-redirect"}
_CLAVE_AUTENTICADO = "ai_lab.autenticado"

_HTTP_POR_TIPO = {
    "conexion": 503,
    "autenticacion": 503,  # no se expone al cliente que es un problema de credenciales
    "cuota": 429,
    "respuesta_invalida": 503,
    "escenario_desconocido": 422,
}
_CABECERAS_SEGURIDAD = {
    b"cache-control": b"no-store",
    b"x-content-type-options": b"nosniff",
    b"referrer-policy": b"no-referrer",
    b"x-robots-tag": b"noindex",
    b"x-frame-options": b"DENY",
}
CSP_PAGINA = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src blob:; connect-src 'self'; "
    "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)


# --- configuración (se lee en cada petición: facilita pruebas y evita cachear secretos) ------------------


def lab_habilitado() -> bool:
    return os.environ.get("AI_LAB_ENABLED", "false").strip().lower() == "true"


def _token() -> str:
    return os.environ.get("AI_LAB_TOKEN", "")


def _mb(variable: str, defecto: float) -> float:
    return float(os.environ.get(variable, defecto))


def max_imagen_bytes() -> int:
    return int(_mb("AI_MAX_IMAGE_MB", 10) * 1024 * 1024)


def max_cuerpo_bytes() -> int:
    """Cuerpo HTTP completo de /analizar: foto máxima + sobrecarga multipart (configurable)."""
    defecto = _mb("AI_MAX_IMAGE_MB", 10) + SOBRECARGA_MULTIPART_MB
    return int(_mb("AI_MAX_BODY_MB", defecto) * 1024 * 1024)


def limite_cuerpo(path: str) -> int:
    return max_cuerpo_bytes() if path == _RUTA_SUBIDA else MAX_JSON_BYTES


def validar_configuracion() -> None:
    """Falla cerrado: habilitado con configuración insegura o incoherente no arranca."""
    if not lab_habilitado():
        return
    if len(_token()) < TOKEN_MIN_LEN:
        raise RuntimeError(f"AI_LAB_ENABLED=true exige AI_LAB_TOKEN de al menos {TOKEN_MIN_LEN} caracteres.")
    try:
        imagen, cuerpo = max_imagen_bytes(), max_cuerpo_bytes()
    except ValueError as exc:
        raise RuntimeError("AI_MAX_IMAGE_MB y AI_MAX_BODY_MB deben ser números.") from exc
    if imagen <= 0 or cuerpo <= imagen:
        raise RuntimeError("AI_MAX_BODY_MB debe ser mayor que AI_MAX_IMAGE_MB (la foto cabe dentro del cuerpo).")


# --- autenticación: UNA sola comprobación, en el middleware, antes de leer el cuerpo --------------------

_fallos: deque[float] = deque()


def _purgar_fallos(ahora: float) -> None:
    while _fallos and ahora - _fallos[0] > VENTANA_FALLOS_S:
        _fallos.popleft()


def _bloqueado() -> bool:
    _purgar_fallos(time.monotonic())
    return len(_fallos) >= MAX_FALLOS_POR_MINUTO


def _autenticar(headers: list[tuple[bytes, bytes]]) -> tuple[int, str, str] | None:
    """None si el token es válido; si no, (status, codigo, mensaje). Cada intento fallido cuenta una vez."""
    if _bloqueado():  # bloquea también al token correcto: frena la fuerza bruta
        return 429, "limite_de_uso", "Demasiados intentos fallidos. Espera un minuto."
    esperado = _token().encode()
    recibido = next((v for k, v in headers if k == b"x-lab-token"), b"")
    if recibido and esperado and secrets.compare_digest(recibido, esperado):
        return None
    _fallos.append(time.monotonic())
    return 401, "no_autorizado", "Token del laboratorio ausente o inválido."


async def _responder(send, status: int, codigo: str, mensaje: str, extra: tuple = ()) -> None:
    cuerpo = json.dumps({"error": {"codigo": codigo, "mensaje": mensaje}}, ensure_ascii=False).encode()
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(cuerpo)).encode()), *extra]})
    await send({"type": "http.response.body", "body": cuerpo})


def _content_length(headers: list[tuple[bytes, bytes]]) -> int | None:
    for k, v in headers:
        if k == b"content-length":
            return int(v) if v.isdigit() else None  # malformado: se ignora y se cuentan los bytes reales
    return None


class GuardiaLab:
    """Middleware ASGI puro (no BaseHTTPMiddleware): no almacena el cuerpo y no duplica respuestas."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":  # lifespan
            await self.app(scope, receive, send)
            return

        async def send_seguro(mensaje):
            if mensaje["type"] == "http.response.start":
                presentes = {k.lower() for k, _ in mensaje.get("headers", [])}
                mensaje = {**mensaje, "headers": [*mensaje.get("headers", []),
                           *((k, v) for k, v in _CABECERAS_SEGURIDAD.items() if k not in presentes)]}
            await send(mensaje)

        path = scope["path"].rstrip("/") or "/"
        headers = scope["headers"]

        if not lab_habilitado() and path != "/health":
            return await _responder(send_seguro, 404, "no_encontrado", "No encontrado.")

        if path not in _RUTAS_PUBLICAS:
            rechazo = _autenticar(headers)
            if rechazo:
                extra = ((b"retry-after", str(VENTANA_FALLOS_S).encode()),) if rechazo[0] == 429 else ()
                return await _responder(send_seguro, *rechazo, extra=extra)
            scope[_CLAVE_AUTENTICADO] = True

        limite = limite_cuerpo(path)
        declarado = _content_length(headers)
        if declarado is not None and declarado > limite:  # rechazo sin leer ni un byte
            return await _responder(send_seguro, 413, "cuerpo_demasiado_grande",
                                    f"El cuerpo supera el máximo de {limite / 1024 / 1024:g} MB.",
                                    ((b"connection", b"close"),))

        estado = {"recibidos": 0, "rechazado": False, "respondimos_413": False, "app_respondio": False}

        async def receive_limitado():
            if estado["rechazado"]:
                return {"type": "http.disconnect"}
            mensaje = await receive()
            if mensaje["type"] == "http.request":
                estado["recibidos"] += len(mensaje.get("body", b""))
                if estado["recibidos"] > limite:  # cuenta bytes reales: cubre sin/falso Content-Length y chunked
                    estado["rechazado"] = True
                    if not estado["app_respondio"]:
                        estado["respondimos_413"] = True
                        await _responder(send_seguro, 413, "cuerpo_demasiado_grande",
                                         f"El cuerpo supera el máximo de {limite / 1024 / 1024:g} MB.",
                                         ((b"connection", b"close"),))
                    return {"type": "http.disconnect"}  # corta la lectura: la app ya no recibe más bytes
            return mensaje

        async def send_app(mensaje):
            if estado["respondimos_413"]:
                return  # ya respondimos 413: se descarta lo que intente enviar la app (evita duplicados)
            if mensaje["type"] == "http.response.start":
                estado["app_respondio"] = True
            await send_seguro(mensaje)

        try:
            await self.app(scope, receive_limitado, send_app)
        except ClientDisconnect:
            pass  # el cliente (o nuestro corte) cerró la conexión: no es un error del servidor
        except Exception:
            if not estado["rechazado"]:
                raise  # un fallo real sigue llegando al servidor; el derivado de nuestro 413 se absorbe


@asynccontextmanager
async def _lifespan(_: FastAPI):
    validar_configuracion()
    yield


api = FastAPI(
    title="Cotiza Carga — Laboratorio del agente de IA (P1)",
    version="0.3.0-ai003",
    description="Solo MockProvider y FakeBackendTools. Todo resultado es SIMULADO. "
    "Pulsa Authorize e introduce AI_LAB_TOKEN para probar los endpoints.",
    lifespan=_lifespan,
)
app = GuardiaLab(api)  # objeto ASGI que sirve uvicorn: `server:app`

_cabecera_token = APIKeyHeader(name="X-Lab-Token", auto_error=False, description="Valor de AI_LAB_TOKEN")


async def exigir_autenticado(request: Request, _token_doc: Annotated[str | None, Depends(_cabecera_token)]) -> None:
    """No vuelve a validar ni a contar fallos: comprueba que `GuardiaLab` ya autenticó (falla cerrado)
    y declara el esquema X-Lab-Token en OpenAPI para el botón Authorize."""
    if not request.scope.get(_CLAVE_AUTENTICADO):
        raise HTTPException(401, "Token del laboratorio ausente o inválido.")


class ErrorLab(StarletteHTTPException):
    """HTTPException con código de error propio (formato {"error": {"codigo", "mensaje"}} de P2)."""

    def __init__(self, status_code: int, codigo: str, mensaje: str):
        super().__init__(status_code=status_code, detail=mensaje)
        self.codigo = codigo


def error_json(status: int, codigo: str, mensaje: str, detalles: dict | None = None, **kw) -> JSONResponse:
    cuerpo: dict = {"codigo": codigo, "mensaje": mensaje}
    if detalles is not None:
        cuerpo["detalles"] = detalles
    return JSONResponse(status_code=status, content={"error": cuerpo}, **kw)


@api.exception_handler(StarletteHTTPException)
async def _http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
    codigos = {401: "no_autorizado", 404: "no_encontrado", 405: "metodo_no_permitido", 422: "validacion",
               429: "limite_de_uso"}
    codigo = getattr(exc, "codigo", None) or codigos.get(exc.status_code, "error_http")
    return error_json(exc.status_code, codigo, str(exc.detail))


@api.exception_handler(ErrorProveedor)
async def _error_proveedor(_: Request, exc: ErrorProveedor) -> JSONResponse:
    detalles: dict = {"simulado": True}
    if exc.consumo is not None:
        detalles["consumo"] = exc.consumo.model_dump(mode="json")
    return error_json(_HTTP_POR_TIPO[exc.tipo], f"proveedor_{exc.tipo}", exc.mensaje, detalles,
                      headers={"X-Simulado": "true"})


async def get_agente() -> AgenteAnalisis:
    return AgenteAnalisis(MockProvider(), FakeBackendTools())


# --- imágenes (validación ligera; el procesamiento con Pillow llega en AI-004) --------------------------


def tipo_por_firma(datos: bytes) -> str | None:
    if datos.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if datos.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if datos[:4] == b"RIFF" and datos[8:12] == b"WEBP":
        return "image/webp"
    return None


class InfoImagen(BaseModel):
    nombre: str
    tipo_mime: str
    tamano_bytes: int
    sha256: str


class RespuestaLab(RespuestaAgente):
    """Respuesta del laboratorio: el resultado del agente + qué foto se recibió (no se guarda)."""

    imagen: InfoImagen | None = None


# --- rutas ----------------------------------------------------------------------------------------------


@api.get("/health", summary="Estado del laboratorio (siempre disponible, sin datos sensibles)")
async def health() -> dict:
    return {"estado": "ok", "servicio": "ai-lab", "habilitado": lab_habilitado(), "simulado": True}


@api.get("/", response_class=HTMLResponse, include_in_schema=False)
async def pagina() -> HTMLResponse:
    return HTMLResponse((_STATIC / "index.html").read_text(encoding="utf-8"),
                        headers={"Content-Security-Policy": CSP_PAGINA})


@api.get("/static/lab.js", include_in_schema=False)
async def lab_js() -> Response:
    return Response((_STATIC / "lab.js").read_text(encoding="utf-8"), media_type="text/javascript")


@api.get("/static/lab.css", include_in_schema=False)
async def lab_css() -> Response:
    return Response((_STATIC / "lab.css").read_text(encoding="utf-8"), media_type="text/css")


@api.get("/config", summary="Datos para la interfaz (escenarios y límites)", dependencies=[Depends(exigir_autenticado)])
async def config() -> dict:
    return {
        "escenarios": list(ESCENARIOS),
        "max_imagen_mb": max_imagen_bytes() / 1024 / 1024,
        "max_cuerpo_mb": max_cuerpo_bytes() / 1024 / 1024,
        "formatos": ["image/jpeg", "image/png", "image/webp"],
        "contrato": FUENTE_CONTRATO,
        "simulado": True,
    }


@api.post(
    "/analizar-simulado",
    response_model=RespuestaAgente,
    summary="Ejecuta el agente con MockProvider (JSON, sin imagen)",
    dependencies=[Depends(exigir_autenticado)],
)
async def analizar_simulado(
    solicitud: SolicitudAnalisis, response: Response, agente: Annotated[AgenteAnalisis, Depends(get_agente)]
) -> RespuestaAgente:
    response.headers["X-Simulado"] = "true"
    return agente.analizar(solicitud)


_ESQUEMA_MULTIPART = {
    "requestBody": {"required": True, "content": {"multipart/form-data": {"schema": {
        "type": "object",
        "required": ["imagen", "cotizacion_id", "grupo_id"],
        "properties": {
            "imagen": {"type": "string", "format": "binary", "description": "Fotografía JPEG, PNG o WebP"},
            "cotizacion_id": {"type": "string", "maxLength": 40},
            "grupo_id": {"type": "string", "maxLength": 60},
            "intento": {"type": "integer", "minimum": 1, "maximum": 2, "default": 1},
            "accion_id": {"type": "string", "maxLength": 40},
            "escenario": {"type": "string", "maxLength": 60},
        },
    }}}}
}


@api.post(
    "/analizar",
    response_model=RespuestaLab,
    summary="Recibe una fotografía (multipart) y ejecuta el agente Mock",
    description="Equivale a CT-001b: `cotizacion_id` en el cuerpo (en la ruta final es parte de la URL). "
    "Una sola foto por petición; JPEG/PNG/WebP verificado por contenido; NO se guarda. Límites: "
    "1 archivo, 8 campos, foto ≤ AI_MAX_IMAGE_MB y cuerpo completo ≤ AI_MAX_BODY_MB (413).",
    dependencies=[Depends(exigir_autenticado)],
    openapi_extra=_ESQUEMA_MULTIPART,
)
async def analizar(
    request: Request, response: Response, agente: Annotated[AgenteAnalisis, Depends(get_agente)]
) -> RespuestaLab:
    # Se parsea aquí (no con File/Form declarativos) para fijar límites de partes y garantizar el cierre
    # de los archivos temporales: `async with` los cierra en éxito, error o rechazo.
    try:
        async with request.form(max_files=MAX_ARCHIVOS, max_fields=MAX_CAMPOS, max_part_size=MAX_CAMPO_BYTES) as form:
            return await _procesar_formulario(form, response, agente)
    except StarletteHTTPException as exc:
        if exc.status_code == 400:  # MultiPartException de Starlette: demasiadas partes, campo enorme o malformado
            mensaje = str(exc.detail)
            if "Too many" in mensaje or "exceeded" in mensaje:
                raise ErrorLab(413, "cuerpo_demasiado_grande", "La petición supera los límites de archivos o campos permitidos.") from exc
            raise HTTPException(422, "Cuerpo multipart inválido.") from exc
        raise


async def _procesar_formulario(form, response: Response, agente: AgenteAnalisis) -> RespuestaLab:
    imagen = form.get("imagen")
    if not isinstance(imagen, UploadFile):
        raise HTTPException(422, "Falta el archivo «imagen».")
    cotizacion_id, grupo_id = form.get("cotizacion_id"), form.get("grupo_id")
    if not isinstance(cotizacion_id, str) or not isinstance(grupo_id, str):
        raise HTTPException(422, "Faltan los campos «cotizacion_id» y «grupo_id».")

    limite = max_imagen_bytes()
    if imagen.size is not None and imagen.size > limite:  # se rechaza sin leer el contenido
        raise ErrorLab(413, "imagen_demasiado_grande", f"La imagen supera el máximo de {limite / 1024 / 1024:g} MB.")
    datos = await imagen.read(limite + 1)  # nunca más de límite+1 bytes
    if len(datos) > limite:
        raise ErrorLab(413, "imagen_demasiado_grande", f"La imagen supera el máximo de {limite / 1024 / 1024:g} MB.")
    if not datos:
        raise HTTPException(422, "La imagen está vacía.")
    mime = tipo_por_firma(datos)
    if mime is None:
        raise HTTPException(422, "Formato no admitido: solo JPEG, PNG o WebP (se verifica el contenido).")

    nombre = Path((imagen.filename or "foto").replace("\\", "/")).name[:200] or "foto"
    info = InfoImagen(nombre=nombre, tipo_mime=mime, tamano_bytes=len(datos), sha256=hashlib.sha256(datos).hexdigest())
    try:
        bruto = form.get("intento")
        intento = int(bruto) if isinstance(bruto, str) and bruto else 1
        accion, escenario = form.get("accion_id"), form.get("escenario")
        solicitud = SolicitudAnalisis(
            cotizacion_id=cotizacion_id,
            grupo_id=grupo_id,
            intento=intento,
            accion_id=accion if isinstance(accion, str) and accion else None,
            escenario=escenario if isinstance(escenario, str) and escenario else None,
            imagenes=[ImagenEntrada(nombre=info.nombre, tipo_mime=mime, sha256=info.sha256)],
        )
    except ValueError as exc:  # ValueError de int() o pydantic.ValidationError (subclase de ValueError)
        detalle = f"{exc.error_count()} error(es)" if hasattr(exc, "error_count") else "valor no numérico"
        raise HTTPException(422, f"Datos de la solicitud inválidos: {detalle}.") from exc

    response.headers["X-Simulado"] = "true"
    resultado = agente.analizar(solicitud)
    return RespuestaLab(**resultado.model_dump(), imagen=info)
