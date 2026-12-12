"""Laboratorio de desarrollo del agente de IA (AI-003/AI-004): FastAPI independiente.

NO forma parte de `backend/app/main.py` de P2. Mock por defecto; el análisis REAL (OpenRouter) está deshabilitado
salvo AI_LAB_REAL_ENABLED=true, exige OPENROUTER_API_KEY en el entorno del servidor (nunca llega al navegador),
un modelo de AI_ALLOWED_MODELS y una confirmación explícita (`confirmar_real=true`) en cada análisis.

Orden de defensa de cada petición (middleware ASGI puro `GuardiaLab`, ANTES de que FastAPI lea el cuerpo):
  1. Laboratorio deshabilitado (defecto)  -> 404 (solo /health sigue disponible).
  2. Ruta no pública sin token válido     -> 401; demasiados fallos -> 429. No se lee ni parsea el cuerpo.
  2b. Límite de solicitudes autenticadas por minuto (global, no por IP) -> 429, también antes de leer el cuerpo.
  3. Límite del cuerpo HTTP completo      -> 413. Por `Content-Length` (rechazo sin leer nada) y contando los
                                            bytes realmente recibidos (sin Content-Length, fragmentado o con
                                            Content-Length falso); se corta la recepción al superar el límite.
     Además, plazo total para RECIBIR el cuerpo (AI_UPLOAD_TIMEOUT_S) -> 408.
  4. FastAPI: el multipart se parsea con límite de archivos/campos; la foto se valida y procesa con Pillow
     (hilo aparte) y, solo en modo real, pasa por los controles de tasa/concurrencia/llamadas por cotización.
Las fotos se analizan en memoria y NO se guardan; los archivos temporales de Starlette se cierran siempre.
Escucha en 127.0.0.1; el túnel lo inicia la persona, nunca este código.
"""

import asyncio
import hashlib
import json
import os
import secrets
import time
import uuid
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from decimal import Decimal, InvalidOperation

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.security import APIKeyHeader
import httpx
from pydantic import BaseModel, ValidationError
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.requests import ClientDisconnect

from app.ai_agents import evidencia as evid
from app.ai_agents.agents import AgenteAnalisis
from app.ai_agents.config import ConfigIA, ErrorConfiguracion
from app.ai_agents.consumo import ErrorRegistro
from app.ai_agents import estadisticas as est
from app.ai_agents.controles import ControlesIA, VentanaDeslizante
from app.ai_agents.imagenes import ErrorImagen, procesar_imagen_async
from app.ai_agents.providers import ErrorProveedor, MockProvider
from app.ai_agents.providers.mock import ESCENARIOS
from app.ai_agents.providers.openrouter import OpenRouterProvider
from app.ai_agents.schemas.analisis import ImagenEntrada, RespuestaAgente, SolicitudAnalisis
from app.ai_agents.schemas.contrato import FUENTE_CONTRATO, MetodoRespuesta
from app.ai_agents.tools import FakeBackendTools

TOKEN_MIN_LEN = 16
MAX_FALLOS_POR_MINUTO = 10
VENTANA_FALLOS_S = 60
MAX_JSON_BYTES = 64 * 1024  # cuerpo máximo de cualquier ruta que no sube fotos
MAX_ARCHIVOS = 1  # partes de archivo por petición multipart
MAX_CAMPOS = 12  # campos de texto por petición multipart (se usan 9)
MAX_AUTENTICADAS_POR_MINUTO = 60  # solicitudes autenticadas por minuto, globales (no por IP)
MAX_CAMPO_BYTES = 4 * 1024  # tamaño máximo de un campo de texto
MAX_CAMPO_ESTADO_BYTES = 512 * 1024  # AI-007: campo `estado` del grupo (JSON que guarda el navegador; hasta 200 objetos)
MAX_JSON_GRUPO_BYTES = 512 * 1024  # AI-007: cuerpo de /grupo/responder y /grupo/fallo (llevan el estado del grupo)
SOBRECARGA_MULTIPART_MB = 1.0  # cuerpo HTTP máximo = foto máxima + esto (por defecto)

_STATIC = Path(__file__).parent / "static"
_RUTAS_SUBIDA = {"/analizar", "/grupo/analizar"}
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
    "timeout": 504,
    "solicitud_invalida": 502,  # OpenRouter rechazó lo que enviamos: no es culpa del usuario
    "servidor": 502,
    "registro_no_confiable": 503,
    "limite_llamadas": 429,
    "modelo_no_autorizado": 422,
    "credenciales_ausentes": 503,
}
_HTTP_POR_ERROR_IMAGEN = {"imagen_dimensiones_excesivas": 413, "imagen_pixeles_excesivos": 413}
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
    bruto = os.environ.get(variable, "").strip()  # vacía (p. ej. `AI_MAX_BODY_MB=` en un .env de Docker) = valor por defecto
    return float(bruto) if bruto else float(defecto)


def max_imagen_bytes() -> int:
    return int(_mb("AI_MAX_IMAGE_MB", 10) * 1024 * 1024)


def max_cuerpo_bytes() -> int:
    """Cuerpo HTTP completo de /analizar: foto máxima + sobrecarga multipart (configurable)."""
    defecto = _mb("AI_MAX_IMAGE_MB", 10) + SOBRECARGA_MULTIPART_MB
    return int(_mb("AI_MAX_BODY_MB", defecto) * 1024 * 1024)


def limite_cuerpo(path: str) -> int:
    if path in _RUTAS_SUBIDA:
        return max_cuerpo_bytes()
    return MAX_JSON_GRUPO_BYTES if path.startswith("/grupo/") else MAX_JSON_BYTES


CONTROLES = ControlesIA()  # tasa, concurrencia y llamadas por cotización (en memoria, un solo proceso)
_solicitudes = VentanaDeslizante(60.0)  # solicitudes autenticadas por minuto


def _config() -> ConfigIA:
    try:
        return ConfigIA.desde_entorno()
    except ErrorConfiguracion as exc:  # solo nombra variables; nunca valores
        raise ErrorLab(503, "configuracion_invalida", str(exc)) from exc


def _timeout_subida() -> float:
    try:
        return ConfigIA.desde_entorno().timeout_subida_s
    except ErrorConfiguracion:
        return 60.0


def crear_cliente_http() -> httpx.AsyncClient | None:
    """Punto de sustitución para pruebas (transporte simulado). None = el proveedor crea su cliente HTTPX."""
    return None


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
    ConfigIA.desde_entorno()  # falla cerrado ante valores AI_* inválidos o modelos fuera de AI_ALLOWED_MODELS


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

            if not _solicitudes.intentar(MAX_AUTENTICADAS_POR_MINUTO):  # tasa de solicitudes autenticadas
                return await _responder(send_seguro, 429, "limite_de_uso",
                                        "Demasiadas solicitudes. Espera un minuto.",
                                        ((b"retry-after", str(VENTANA_FALLOS_S).encode()),))

        limite = limite_cuerpo(path)
        declarado = _content_length(headers)
        if declarado is not None and declarado > limite:  # rechazo sin leer ni un byte
            return await _responder(send_seguro, 413, "cuerpo_demasiado_grande",
                                    f"El cuerpo supera el máximo de {limite / 1024 / 1024:g} MB.",
                                    ((b"connection", b"close"),))

        estado = {"recibidos": 0, "rechazado": False, "respondimos": False, "app_respondio": False,
                  "completo": False}
        plazo = asyncio.get_running_loop().time() + _timeout_subida()

        async def cortar(status: int, codigo: str, mensaje: str) -> None:
            """Responde UNA vez (si la app no lo hizo) y marca la petición como rechazada."""
            estado["rechazado"] = True
            if not estado["app_respondio"] and not estado["respondimos"]:
                estado["respondimos"] = True
                await _responder(send_seguro, status, codigo, mensaje, ((b"connection", b"close"),))

        async def receive_limitado():
            if estado["rechazado"]:
                return {"type": "http.disconnect"}
            try:
                if estado["completo"]:
                    mensaje = await receive()
                else:  # plazo TOTAL para recibir el cuerpo (cliente lento / slowloris de cuerpo)
                    mensaje = await asyncio.wait_for(receive(), max(0.001, plazo - asyncio.get_running_loop().time()))
            except asyncio.TimeoutError:
                await cortar(408, "tiempo_de_recepcion_agotado", "No se recibió la petición a tiempo.")
                return {"type": "http.disconnect"}
            if mensaje["type"] == "http.request":
                estado["recibidos"] += len(mensaje.get("body", b""))
                estado["completo"] = not mensaje.get("more_body", False)
                if estado["recibidos"] > limite:  # cuenta bytes reales: cubre sin/falso Content-Length y chunked
                    await cortar(413, "cuerpo_demasiado_grande", f"El cuerpo supera el máximo de {limite / 1024 / 1024:g} MB.")
                    return {"type": "http.disconnect"}  # corta la lectura: la app ya no recibe más bytes
            return mensaje

        async def send_app(mensaje):
            if estado["respondimos"]:
                return  # ya respondimos nosotros: se descarta lo que intente enviar la app (evita duplicados)
            if mensaje["type"] == "http.response.start":
                estado["app_respondio"] = True
            await send_seguro(mensaje)

        try:
            await self.app(scope, receive_limitado, send_app)
        except ClientDisconnect:
            pass  # el cliente (o nuestro corte) cerró la conexión: no es un error del servidor
        except Exception:
            if not estado["rechazado"]:
                raise  # un fallo real sigue llegando al servidor; el derivado de nuestro corte se absorbe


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
    detalles: dict = {"simulado": exc.simulado}
    if exc.consumo is not None:
        detalles["consumo"] = exc.consumo.model_dump(mode="json")
    return error_json(_HTTP_POR_TIPO[exc.tipo], f"proveedor_{exc.tipo}", exc.mensaje, detalles,
                      headers={"X-Simulado": "true" if exc.simulado else "false"})


_HTTP_POR_ERROR_EVIDENCIA = {"grupo_cerrado": 409, "limite_de_fotos": 409, "foto_ya_analizada": 409, "reintentos_agotados": 429}


@api.exception_handler(evid.ErrorEvidencia)
async def _error_evidencia(_: Request, exc: evid.ErrorEvidencia) -> JSONResponse:
    return error_json(_HTTP_POR_ERROR_EVIDENCIA.get(exc.codigo, 422), exc.codigo, exc.mensaje)


@api.exception_handler(ErrorImagen)
async def _error_imagen(_: Request, exc: ErrorImagen) -> JSONResponse:
    return error_json(_HTTP_POR_ERROR_IMAGEN.get(exc.codigo, 422), exc.codigo, exc.mensaje)


async def get_agente() -> AgenteAnalisis:
    return AgenteAnalisis(MockProvider(), FakeBackendTools())


# --- imágenes: prefiltro por firma (barato, antes de decodificar) y procesamiento con Pillow -------------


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


class InfoProcesamientoLab(BaseModel):
    formato_original: str
    ancho_original: int
    alto_original: int
    bytes_originales: int
    ancho_final: int
    alto_final: int
    bytes_finales: int
    formato_final: str
    orientacion_corregida: bool
    redimensionada: bool
    metadatos_eliminados: bool
    calidad_jpeg: int
    tiempo_ms: int


class RespuestaLab(RespuestaAgente):
    """Respuesta del laboratorio: el resultado del agente + qué foto se recibió y cómo se procesó (no se guarda)."""

    imagen: InfoImagen | None = None
    procesamiento: InfoProcesamientoLab | None = None
    modelo_solicitado: str = "mock"


class RespuestaGrupoLab(BaseModel):
    """AI-007: una fotografía del grupo (`toma`, igual que /analizar) + el estado consolidado del grupo (`grupo`)."""

    toma: RespuestaLab
    grupo: evid.ResultadoGrupo


# --- rutas ----------------------------------------------------------------------------------------------


@api.get("/health", summary="Estado del laboratorio (siempre disponible, sin datos sensibles)")
async def health() -> dict:
    real = os.environ.get("AI_LAB_REAL_ENABLED", "false").strip().lower() == "true"
    return {"estado": "ok", "servicio": "ai-lab", "habilitado": lab_habilitado(), "simulado": not real}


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


# --- consumo IA (AI-005): solo lectura del registro validado; sin llamadas a proveedores -------------------------------


def _filtros(desde: str | None, hasta: str | None) -> dict:
    try:
        return {"desde": est.parsear_fecha(desde, "desde"), "hasta": est.parsear_fecha(hasta, "hasta")}
    except est.ParametroInvalido as exc:
        raise ErrorLab(422, "parametro_invalido", str(exc)) from None


async def _leer(fn, *args, **kw):
    """Ejecuta la lectura en un hilo (usa el mismo cerrojo que las escrituras). Traduce errores a respuestas claras."""
    try:
        return await asyncio.to_thread(fn, *args, **kw)
    except est.ParametroInvalido as exc:
        raise ErrorLab(422, "parametro_invalido", str(exc)) from None
    except ErrorRegistro as exc:
        raise ErrorLab(503, "registro_inconsistente", str(exc)) from None


@api.get("/consumo/estadisticas", summary="Estadísticas históricas de consumo (solo lectura)", dependencies=[Depends(exigir_autenticado)])
async def consumo_estadisticas(desde: str | None = None, hasta: str | None = None, periodo: str = "dia", modelo: str | None = None,
                               rol: str | None = None, razonamiento: str | None = None) -> dict:
    return await _leer(est.estadisticas, CONTROLES.registro, periodo=periodo, modelo=modelo, rol=rol,
                       razonamiento=razonamiento, **_filtros(desde, hasta))


@api.get("/consumo/proyeccion", summary="Proyección HIPOTÉTICA con costos medios observados (sin llamadas)", dependencies=[Depends(exigir_autenticado)])
async def consumo_proyeccion(cotizaciones: int, fotos_por_cotizacion: str, modelo: str, revision_pct: str = "0",
                             modelo_revision: str | None = None, desde: str | None = None, hasta: str | None = None) -> dict:
    try:
        fotos, pct = Decimal(fotos_por_cotizacion), Decimal(revision_pct)
        if not (fotos.is_finite() and pct.is_finite()):
            raise InvalidOperation
    except InvalidOperation:
        raise ErrorLab(422, "parametro_invalido", "«fotos_por_cotizacion» y «revision_pct» deben ser números.") from None
    return await _leer(est.proyectar, CONTROLES.registro, cotizaciones=cotizaciones, fotos_por_cotizacion=fotos, modelo=modelo,
                       revision_pct=pct, modelo_revision=modelo_revision or None, **_filtros(desde, hasta))


@api.get("/consumo/estadisticas.csv", summary="Exporta estadísticas agregadas (CSV)", dependencies=[Depends(exigir_autenticado)])
async def consumo_csv(desde: str | None = None, hasta: str | None = None, periodo: str = "dia", modelo: str | None = None,
                      rol: str | None = None, razonamiento: str | None = None) -> Response:
    texto = await _leer(est.csv_agregado, CONTROLES.registro, periodo=periodo, modelo=modelo, rol=rol,
                        razonamiento=razonamiento, **_filtros(desde, hasta))
    return Response(texto, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="consumo-ia.csv"', "Cache-Control": "no-store"})


@api.get("/config", summary="Datos para la interfaz (escenarios, modelos y límites)", dependencies=[Depends(exigir_autenticado)])
async def config() -> dict:
    cfg = _config()
    roles = {cfg.modelo_primario: "primario", cfg.modelo_revision: "revision"}
    return {
        "escenarios": list(ESCENARIOS),  # solo valen con el proveedor Mock
        "max_fotos_por_grupo": evid.MAX_FOTOS,
        "modo_grupo_solo_mock": True,  # COR-009.1
        "max_imagen_mb": max_imagen_bytes() / 1024 / 1024,
        "max_cuerpo_mb": max_cuerpo_bytes() / 1024 / 1024,
        "formatos": ["image/jpeg", "image/png", "image/webp"],
        "contrato": FUENTE_CONTRATO,
        "proveedor_defecto": "mock",  # el laboratorio siempre arranca en Mock, aunque AI_PROVIDER diga otra cosa
        "real_habilitado": cfg.real_habilitado,
        "credenciales_configuradas": cfg.api_key_configurada(),  # solo un booleano; la clave nunca sale del servidor
        "modelos": [{"id": m, "rol": roles.get(m)} for m in cfg.modelos_autorizados],
        "cascada_habilitada": False,  # AI-004 no implementa escalamiento automático (aunque AI_CASCADE_ENABLED=true)
        "procesamiento": {"lado_max_px": cfg.lado_max_px, "calidad_jpeg": cfg.calidad_jpeg},
        "limites": {"llamadas_por_cotizacion": cfg.max_llamadas_por_cotizacion,
                    "solicitudes_por_minuto": cfg.max_solicitudes_por_minuto, "concurrentes": cfg.max_concurrentes},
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
            "escenario": {"type": "string", "maxLength": 60, "description": "Solo Mock"},
            "modelo": {"type": "string", "default": "mock", "description": "«mock» o un modelo de AI_ALLOWED_MODELS"},
            "rol": {"type": "string", "enum": ["primario", "revision", "comparacion"], "default": "comparacion"},
            "evidencia_id": {"type": "string", "maxLength": 60},
            "confirmar_real": {"type": "string", "enum": ["true"], "description": "Obligatorio para modelos reales (consumen API)"},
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
async def analizar(request: Request, response: Response) -> RespuestaLab:
    # Se parsea aquí (no con File/Form declarativos) para fijar límites de partes y garantizar el cierre
    # de los archivos temporales: `async with` los cierra en éxito, error o rechazo.
    try:
        async with request.form(max_files=MAX_ARCHIVOS, max_fields=MAX_CAMPOS, max_part_size=MAX_CAMPO_BYTES) as form:
            return await _procesar_formulario(form, response)
    except StarletteHTTPException as exc:
        if exc.status_code == 400:  # MultiPartException de Starlette: demasiadas partes, campo enorme o malformado
            mensaje = str(exc.detail)
            if "Too many" in mensaje or "exceeded" in mensaje:
                raise ErrorLab(413, "cuerpo_demasiado_grande", "La petición supera los límites de archivos o campos permitidos.") from exc
            raise HTTPException(422, "Cuerpo multipart inválido.") from exc
        raise


def _texto(form, nombre: str) -> str | None:
    valor = form.get(nombre)
    return valor if isinstance(valor, str) and valor else None


def _exigir_solo_mock_en_grupo(form) -> None:
    """COR-009.1: en el laboratorio el estado del grupo, la cotización y los contadores los controla el NAVEGADOR (se pueden editar y
    así reiniciar límites de fotos y cuotas). Por eso el modo grupo es SOLO Mock hasta AI-009, que usará estado e identidad
    autoritativos del backend. Una solicitud real se RECHAZA (nunca se sustituye en silencio por Mock) antes de leer la foto,
    reservar consumo o crear un cliente del proveedor."""
    modelo = _texto(form, "modelo")
    if (modelo and modelo != "mock") or _texto(form, "confirmar_real"):
        raise ErrorLab(403, "grupo_solo_mock", "El modo grupo solo admite el proveedor Mock hasta AI-009 (el estado y los contadores los controla el "
                       "navegador). Para un análisis real usa el modo individual (sin «Modo grupo»).")


async def _procesar_formulario(form, response: Response, estado: "evid.EstadoGrupo | None" = None, en_grupo: bool = False):
    imagen = form.get("imagen")
    if not isinstance(imagen, UploadFile):
        raise HTTPException(422, "Falta el archivo «imagen».")
    cotizacion_id, grupo_id = form.get("cotizacion_id"), form.get("grupo_id")
    if not isinstance(cotizacion_id, str) or not isinstance(grupo_id, str):
        raise HTTPException(422, "Faltan los campos «cotizacion_id» y «grupo_id».")

    if en_grupo:
        _exigir_solo_mock_en_grupo(form)  # COR-009.1: antes de cualquier otra cosa (ni foto, ni reservas, ni proveedor)
        # AI-007: el grupo manda; el cliente no elige el número de toma
        if estado is None:
            estado = evid.nuevo_estado(cotizacion_id, grupo_id)
        elif (estado.cotizacion_id, estado.grupo_id) != (cotizacion_id, grupo_id):
            raise ErrorLab(422, "grupo_distinto", "El estado enviado es de otro grupo o cotización.")
        if estado.estado.value == "failed" or len(estado.tomas) >= evid.MAX_FOTOS:  # antes de procesar nada
            evid.verificar_foto_permitida(estado)

    # 1. ¿Qué proveedor se pide y está permitido? (antes de gastar CPU en la foto)
    cfg = _config()
    modelo = _texto(form, "modelo") or "mock"
    real = modelo != "mock"
    if en_grupo and real:  # defensa en profundidad: nunca se llega aquí (ver _exigir_solo_mock_en_grupo)
        raise ErrorLab(403, "grupo_solo_mock", "El modo grupo solo admite el proveedor Mock hasta AI-009.")
    if real:
        if not cfg.real_habilitado:
            raise ErrorLab(403, "modo_real_deshabilitado", "El análisis real está deshabilitado (AI_LAB_REAL_ENABLED).")
        if not cfg.modelo_autorizado(modelo):
            raise ErrorLab(422, "modelo_no_autorizado", "El modelo no está en la lista de modelos autorizados.")
        if not cfg.api_key_configurada():
            raise ErrorLab(503, "credenciales_ausentes", "Falta OPENROUTER_API_KEY en el entorno del servidor.")
        if _texto(form, "confirmar_real") != "true":
            raise ErrorLab(422, "confirmacion_requerida", "El análisis real consume API: envía confirmar_real=true.")
        if _texto(form, "escenario"):
            raise ErrorLab(422, "escenario_solo_mock", "Los escenarios simulados solo existen con el proveedor Mock.")

    # 2. Foto: tamaño y firma (barato), luego decodificación completa con Pillow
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
        intento = len(estado.tomas) + 1 if en_grupo else int(bruto) if isinstance(bruto, str) and bruto else 1
        solicitud = SolicitudAnalisis(
            cotizacion_id=cotizacion_id,
            grupo_id=grupo_id,
            intento=intento,
            accion_id=_texto(form, "accion_id"),
            escenario=_texto(form, "escenario"),
            # AJ-004: sin id indicado, la evidencia se deriva del contenido de la foto (hash, no se guarda la imagen):
            # la MISMA foto enviada a distintos modelos comparte evidencia; una foto nueva tiene otra.
            evidencia_id=_texto(form, "evidencia_id") or "ev-" + info.sha256[:12],
            rol=_texto(form, "rol") or "comparacion",
            imagenes=[ImagenEntrada(nombre=info.nombre, tipo_mime=mime, sha256=info.sha256)],
        )
    except ValueError as exc:  # ValueError de int() o pydantic.ValidationError (subclase de ValueError)
        detalle = f"{exc.error_count()} error(es)" if hasattr(exc, "error_count") else "valor no numérico"
        raise HTTPException(422, f"Datos de la solicitud inválidos: {detalle}.") from exc

    if en_grupo:  # la misma imagen ya analizada en el grupo no es una fotografía nueva: se rechaza antes de llamar al proveedor
        evid.verificar_foto_permitida(estado, info.sha256)

    # 3. Controles técnicos del modo real: tasa y concurrencia (la reserva de llamadas la hace el proveedor)
    if real:
        if not CONTROLES.tasa.intentar(cfg.max_solicitudes_por_minuto):
            raise ErrorLab(429, "limite_de_uso", f"Máximo {cfg.max_solicitudes_por_minuto} análisis reales por minuto.")
        if not CONTROLES.concurrencia.entrar(cfg.max_concurrentes):
            raise ErrorLab(429, "ocupado", "Ya hay análisis reales en curso. Espera a que terminen.")
    try:
        procesada = await procesar_imagen_async(datos, lado_max=cfg.lado_max_px, calidad=cfg.calidad_jpeg)
        if real:
            proveedor = OpenRouterProvider(modelo, cfg, CONTROLES, request_id="lab-" + uuid.uuid4().hex[:16],
                                           cliente=crear_cliente_http())
            resultado = await AgenteAnalisis(proveedor, FakeBackendTools()).analizar_async(solicitud, procesada)
        else:
            resultado = AgenteAnalisis(MockProvider(), FakeBackendTools()).analizar(solicitud)
    finally:
        if real:
            CONTROLES.concurrencia.salir()

    response.headers["X-Simulado"] = "false" if real else "true"
    toma = RespuestaLab(**resultado.model_dump(), imagen=info,
                        procesamiento=InfoProcesamientoLab(**procesada.info.como_dict()), modelo_solicitado=modelo)
    if not en_grupo:
        return toma
    grupo = evid.incorporar_toma(estado, resultado, sha256=info.sha256, evidencia_id=solicitud.evidencia_id, accion_id=solicitud.accion_id)
    return RespuestaGrupoLab(toma=toma, grupo=grupo)


@api.post(
    "/grupo/analizar",
    response_model=RespuestaGrupoLab,
    summary="AI-007: analiza la siguiente fotografía de un grupo (máximo 2) y consolida el inventario",
    description="Igual que /analizar (una foto, mismas validaciones y controles de consumo), más el campo opcional `estado` "
    "(el JSON `grupo.estado_grupo` de la respuesta anterior). El laboratorio NO guarda nada: el navegador conserva el estado. "
    "El número de toma lo decide el estado, nunca el cliente; una tercera foto o la misma imagen repetida se rechazan (409) sin llamar al proveedor.",
    dependencies=[Depends(exigir_autenticado)],
    openapi_extra=_ESQUEMA_MULTIPART,
)
async def analizar_grupo(request: Request, response: Response) -> RespuestaGrupoLab:
    try:
        async with request.form(max_files=MAX_ARCHIVOS, max_fields=MAX_CAMPOS, max_part_size=MAX_CAMPO_ESTADO_BYTES) as form:
            bruto = form.get("estado")
            estado = None
            if isinstance(bruto, str) and bruto:
                try:
                    estado = evid.EstadoGrupo.model_validate_json(bruto)
                except ValidationError as exc:
                    raise ErrorLab(422, "estado_invalido", f"El estado del grupo no es válido ({exc.error_count()} error(es)).") from exc
            return await _procesar_formulario(form, response, estado, en_grupo=True)
    except StarletteHTTPException as exc:
        if exc.status_code == 400:
            mensaje = str(exc.detail)
            if "Too many" in mensaje or "exceeded" in mensaje:
                raise ErrorLab(413, "cuerpo_demasiado_grande", "La petición supera los límites de archivos o campos permitidos.") from exc
            raise HTTPException(422, "Cuerpo multipart inválido.") from exc
        raise


class SolicitudResponderGrupo(BaseModel):
    estado: evid.EstadoGrupo
    accion_id: str
    metodo: MetodoRespuesta
    descripcion: str | None = None
    peso_unitario_kg: float | None = None


class SolicitudFalloGrupo(BaseModel):
    estado: evid.EstadoGrupo | None = None  # sin estado (falló la 1.ª foto): se crea uno con cotizacion_id y grupo_id
    cotizacion_id: str | None = None
    grupo_id: str | None = None
    codigo: str = "fallo_tecnico"


@api.post("/grupo/responder", response_model=evid.ResultadoGrupo, summary="AI-007: responde una aclaración (sin fotografía)",
          dependencies=[Depends(exigir_autenticado)])
async def responder_grupo(cuerpo: SolicitudResponderGrupo) -> evid.ResultadoGrupo:
    return evid.responder(cuerpo.estado, cuerpo.accion_id, cuerpo.metodo, cuerpo.descripcion, cuerpo.peso_unitario_kg,
                          herramientas=FakeBackendTools())  # AI-008: catálogo FICTICIO (simulado); el real solo llega con AI-009


@api.post("/grupo/fallo", response_model=evid.ResultadoGrupo, summary="AI-007: registra un fallo técnico (no consume fotografía)",
          dependencies=[Depends(exigir_autenticado)])
async def fallo_grupo(cuerpo: SolicitudFalloGrupo) -> evid.ResultadoGrupo:
    estado = cuerpo.estado
    if estado is None:
        if not (cuerpo.cotizacion_id and cuerpo.grupo_id):
            raise ErrorLab(422, "validacion", "Indica `estado` o bien `cotizacion_id` y `grupo_id`.")
        estado = evid.nuevo_estado(cuerpo.cotizacion_id, cuerpo.grupo_id)
    return evid.registrar_fallo_tecnico(estado, cuerpo.codigo[:60])
