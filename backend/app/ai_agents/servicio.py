"""AI-009.A: orquestación de `POST /api/ai/cotizaciones/{id}/analizar`. Reutiliza el agente, la evidencia, el enriquecimiento, los proveedores y
el procesamiento de imágenes ya existentes; no crea otra arquitectura. La persistencia está en `persistencia/repositorio.py` (transacciones
cortas): aquí NO hay ninguna sesión abierta mientras se llama al proveedor o al catálogo.

Flujo: validar → procesar imagen → reservar (atómico: idempotencia, límites, foto y llamadas reales) → marcar «en curso» (commit) → proveedor →
agente + catálogo real → evidencia/consolidación → finalizar (P2: inventario, acciones, estado; CT-006; respuesta para repetir).
"""

import asyncio
import hashlib
import logging
import os
import uuid
from dataclasses import dataclass
from typing import Any, Callable

from starlette.concurrency import run_in_threadpool

from app.ai_agents import evidencia as evid
from app.ai_agents import operacion as op
from app.ai_agents.agents.analisis import AgenteAnalisis
from app.ai_agents.config import ConfigIA, ErrorConfiguracion
from app.ai_agents.recepcion import max_imagen_bytes  # noqa: F401  (un único cálculo del límite de imagen)
from app.ai_agents.controles import ControlesIA
from app.ai_agents.enriquecimiento import AdaptadorCatalogoP2
from app.ai_agents.imagenes import ErrorImagen, ImagenProcesada, procesar_imagen_async
from app.ai_agents.operacion import ErrorOperacion
from app.ai_agents.providers import ErrorProveedor, MockProvider
from app.ai_agents.providers.mock import ESCENARIOS
from app.ai_agents.schemas.analisis import ImagenEntrada, RespuestaProvider, SolicitudAnalisis

log = logging.getLogger("ai.analizar")

CONTROLES = ControlesIA()  # tasa y concurrencia de las llamadas reales (por proceso); el tope por cotización vive en PostgreSQL

HTTP_POR_TIPO = {"conexion": 503, "autenticacion": 503, "cuota": 429, "respuesta_invalida": 503, "escenario_desconocido": 422, "timeout": 504,
                 "solicitud_invalida": 502, "servidor": 502, "registro_no_confiable": 503, "limite_llamadas": 429, "modelo_no_autorizado": 422,
                 "credenciales_ausentes": 503}
HTTP_POR_ERROR_IMAGEN = {"imagen_dimensiones_excesivas": 413, "imagen_pixeles_excesivos": 413}
_RESULTADO_DESCONOCIDO = {"timeout", "conexion", "registro_no_confiable"}  # el proveedor pudo haber recibido la petición


def tipo_por_firma(datos: bytes) -> str | None:
    if datos.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if datos.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if datos[:4] == b"RIFF" and datos[8:12] == b"WEBP":
        return "image/webp"
    return None




class _ProveedorFijo:
    """Entrega al agente la respuesta que el proveedor ya devolvió (así el agente y el catálogo corren en un hilo, y el proveedor real en el bucle)."""

    def __init__(self, respuesta: RespuestaProvider):
        self._respuesta = respuesta

    def analizar(self, _solicitud: SolicitudAnalisis) -> RespuestaProvider:
        return self._respuesta


@dataclass
class Peticion:
    cotizacion_id: str
    grupo_id: str
    accion_id: str | None
    clave: str | None  # ya resuelta desde las cabeceras
    datos: bytes


def _escenario_mock() -> str | None:
    """Solo el SERVIDOR elige el escenario Mock (variable de entorno opcional); el cliente no puede."""
    valor = os.environ.get("AI_MOCK_SCENARIO", "").strip()
    if valor and valor not in ESCENARIOS:
        raise ErrorOperacion(503, "configuracion_invalida", "AI_MOCK_SCENARIO no es un escenario Mock válido.")
    return valor or None


def crear_cliente_http():
    """Punto de sustitución para pruebas (transporte HTTP simulado, sin red). None = el proveedor crea su propio cliente HTTPX."""
    return None


async def analizar(repo, fabrica_sesiones: Callable[[], Any], peticion: Peticion, *, herramientas_fabrica: Callable[[], Any] | None = None) -> op.ErrorOperacion | Any:
    """Devuelve `Final` o `Reproduccion` del repositorio; los errores previstos son `ErrorOperacion`."""
    op.validar_ids(peticion.cotizacion_id, peticion.grupo_id, peticion.accion_id)
    try:
        cfg = op.config_efectiva(ConfigIA.desde_entorno())
    except ErrorConfiguracion as exc:
        raise ErrorOperacion(503, "configuracion_invalida", str(exc)) from exc
    proveedor = op.elegir_proveedor(cfg)
    escenario = _escenario_mock() if proveedor.simulado else None

    if not peticion.datos:
        raise ErrorOperacion(422, "imagen_vacia", "La imagen está vacía.")
    mime = tipo_por_firma(peticion.datos)
    if mime is None:
        raise ErrorOperacion(422, "imagen_formato_no_admitido", "Formato no admitido: solo JPEG, PNG o WebP (se verifica el contenido).")
    sha = hashlib.sha256(peticion.datos).hexdigest()
    clave = peticion.clave or f"auto-{uuid.uuid4().hex}"  # sin clave del cliente no hay idempotencia por clave; la foto repetida igual se rechaza

    await run_in_threadpool(repo.verificar_cotizacion, peticion.cotizacion_id)  # 404 / 409 antes de gastar CPU
    try:
        procesada: ImagenProcesada = await procesar_imagen_async(peticion.datos, lado_max=cfg.lado_max_px, calidad=cfg.calidad_jpeg)
    except ErrorImagen as exc:
        raise ErrorOperacion(HTTP_POR_ERROR_IMAGEN.get(exc.codigo, 422), exc.codigo, str(exc)) from exc

    real = not proveedor.simulado
    entro = False
    if real:
        if not CONTROLES.tasa.intentar(cfg.max_solicitudes_por_minuto):
            raise ErrorOperacion(429, "limite_de_uso", f"Máximo {cfg.max_solicitudes_por_minuto} análisis reales por minuto.")
        if not CONTROLES.concurrencia.entrar(cfg.max_concurrentes):
            raise ErrorOperacion(429, "ocupado", "Ya hay análisis reales en curso. Espera a que terminen.")
        entro = True
    try:
        return await _ejecutar(repo, fabrica_sesiones, peticion, cfg, proveedor, escenario, clave, sha, mime, procesada, herramientas_fabrica)
    finally:
        if entro:
            CONTROLES.concurrencia.salir()


async def _ejecutar(repo, fabrica, p: Peticion, cfg: ConfigIA, proveedor: op.ProveedorElegido, escenario: str | None, clave: str, sha: str, mime: str,
                    procesada: ImagenProcesada, herramientas_fabrica):
    h = op.huella(p.cotizacion_id, p.grupo_id, p.accion_id, sha)
    reserva = await run_in_threadpool(
        lambda: repo.reservar(cotizacion_id=p.cotizacion_id, grupo_id=p.grupo_id, accion_id=p.accion_id, clave=clave, huella=h, sha256=sha, proveedor=proveedor,
                              llamadas=op.llamadas_a_reservar(proveedor, cfg), tope_llamadas=cfg.max_llamadas_por_cotizacion, lease_s=op.lease_s(cfg)))
    if not hasattr(reserva, "operacion_id"):  # reproducción de una operación anterior: nada se ejecuta
        return reserva

    solicitud = SolicitudAnalisis(cotizacion_id=p.cotizacion_id, grupo_id=p.grupo_id, intento=reserva.intento, accion_id=p.accion_id, escenario=escenario,
                                  evidencia_id="ev-" + sha[:12], rol="comparacion", imagenes=[ImagenEntrada(nombre="foto", tipo_mime=mime, sha256=sha)])
    await run_in_threadpool(repo.marcar_en_curso, reserva, p.cotizacion_id, p.grupo_id)  # commit ANTES de contactar al proveedor

    respuesta_proveedor: RespuestaProvider | None = None
    try:
        if proveedor.simulado:
            respuesta_proveedor = await run_in_threadpool(MockProvider().analizar, solicitud)
        else:
            from app.ai_agents.providers.openrouter import OpenRouterProvider

            real = OpenRouterProvider(proveedor.modelo, cfg, CONTROLES, request_id=reserva.request_id, cliente=crear_cliente_http())
            respuesta_proveedor = await real.analizar_async(solicitud, procesada)
        # Agente + catálogo real + evidencia en UN hilo (el adaptador del catálogo queda atado al hilo que lo crea; sesiones propias y cortas).
        resultado, respuesta = await run_in_threadpool(_agente_y_evidencia, respuesta_proveedor, solicitud, reserva, sha, p.accion_id, fabrica, herramientas_fabrica)
        intento_llamada = respuesta.consumo.intento_llamada
        return await run_in_threadpool(repo.finalizar_exito, reserva, p.cotizacion_id, p.grupo_id, resultado, respuesta.consumo, intento_llamada)
    except ErrorProveedor as exc:
        desconocido = not proveedor.simulado and exc.tipo in _RESULTADO_DESCONOCIDO
        evento = op.evento_desde_error(exc, request_id=op.request_id_consumo(reserva.request_id, exc.consumo.intento_llamada if exc.consumo else 1),
                                       cotizacion_id=p.cotizacion_id, grupo_id=p.grupo_id, proveedor=proveedor, fecha=op.ahora())
        realizadas = None if desconocido else (0 if proveedor.simulado else (exc.consumo.intento_llamada if exc.consumo else reserva.llamadas_reservadas))
        return await run_in_threadpool(lambda: repo.finalizar_fallo(
            reserva, p.cotizacion_id, p.grupo_id, codigo=f"proveedor_{exc.tipo}", http_status=HTTP_POR_TIPO.get(exc.tipo, 502), mensaje=exc.mensaje,
            evento=evento, llamadas_realizadas=realizadas, desconocido=desconocido))
    except evid.ErrorEvidencia as exc:  # tras gastar la llamada: el consumo queda registrado y la foto se devuelve
        evento = _evento_de(respuesta_proveedor, reserva, p, proveedor)
        return await run_in_threadpool(lambda: repo.finalizar_fallo(
            reserva, p.cotizacion_id, p.grupo_id, codigo=exc.codigo, http_status=409 if exc.codigo != "reintentos_agotados" else 429, mensaje=exc.mensaje,
            evento=evento, llamadas_realizadas=0 if proveedor.simulado else 1))
    except ErrorOperacion:
        raise
    except Exception as exc:  # noqa: BLE001  error nuestro tras (posiblemente) contactar al proveedor: se cuenta como fallo técnico, sin detalles al cliente
        log.exception("fallo inesperado en el análisis (operación %s)", reserva.operacion_id)
        evento = _evento_de(respuesta_proveedor, reserva, p, proveedor)
        return await run_in_threadpool(lambda: repo.finalizar_fallo(
            reserva, p.cotizacion_id, p.grupo_id, codigo="error_interno", http_status=500, mensaje="El análisis no se pudo completar; vuelve a intentarlo.",
            evento=evento, llamadas_realizadas=None if not proveedor.simulado and respuesta_proveedor is None else (0 if proveedor.simulado else 1),
            desconocido=not proveedor.simulado and respuesta_proveedor is None))


def _agente_y_evidencia(respuesta_proveedor: RespuestaProvider, solicitud: SolicitudAnalisis, reserva, sha: str, accion_id: str | None, fabrica,
                        herramientas_fabrica) -> tuple[evid.ResultadoGrupo, Any]:
    herramientas = herramientas_fabrica() if herramientas_fabrica else AdaptadorCatalogoP2(fabrica=fabrica)
    respuesta = AgenteAnalisis(_ProveedorFijo(respuesta_proveedor), herramientas).analizar(solicitud)
    resultado = evid.incorporar_toma(reserva.estado, respuesta, sha256=sha, evidencia_id=solicitud.evidencia_id, accion_id=accion_id)
    if respuesta.catalogo_disponible and _hay_pendientes(resultado.estado_grupo):
        # Objetos de una toma anterior que quedaron sin catálogo: se completan ahora que PostgreSQL responde (solo ellos; sin proveedor).
        resultado = evid.reenriquecer(resultado.estado_grupo, herramientas)
    return resultado, respuesta


def _evento_de(respuesta: RespuestaProvider | None, reserva, p: Peticion, proveedor: op.ProveedorElegido) -> dict | None:
    if respuesta is None:
        return None
    return op.evento_resultado(respuesta.consumo, request_id=op.request_id_consumo(reserva.request_id, respuesta.consumo.intento_llamada),
                               cotizacion_id=p.cotizacion_id, grupo_id=p.grupo_id, proveedor=proveedor, fecha=op.ahora())


def _hay_pendientes(estado: evid.EstadoGrupo) -> bool:
    return any(c.tipo == "catalogo_no_disponible" for c in estado.coincidencias.values())


async def reenriquecer_pendientes(repo, fabrica, cotizacion_id: str, grupo_id: str, herramientas=None) -> bool:
    """Recuperación del catálogo sin IA: reintenta SOLO los objetos pendientes de un grupo y guarda el resultado en P2. Nunca pide otra fotografía ni
    llama al proveedor. Devuelve si se aplicó algo. (AI-009.B la usará desde /responder.)"""
    estado, pendientes = await run_in_threadpool(repo.estado_grupo, cotizacion_id, grupo_id)
    if estado is None or not pendientes:
        return False
    version = await run_in_threadpool(repo.version_estado, cotizacion_id, grupo_id)
    resultado = await run_in_threadpool(lambda: evid.reenriquecer(estado, herramientas or AdaptadorCatalogoP2(fabrica=fabrica)))
    if not resultado.estado_grupo.catalogo_disponible:
        return False
    return await run_in_threadpool(repo.aplicar_reenriquecimiento, cotizacion_id, grupo_id, version, resultado)
