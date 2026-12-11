"""OpenRouterProvider (AI-004): un único cliente HTTP asíncrono (HTTPX) para varios modelos con visión.

Qué hace: una fotografía (JPEG ya procesado, en Base64) + prompt versionado + JSON Schema => `RespuestaProvider`
validada con Pydantic. Qué NO hace: elegir modelos solos, usar fallbacks entre modelos o entre proveedores de
inferencia, buscar en la web, usar herramientas, reintentar de forma oculta ni caer a Mock si algo falla.

Reglas de reintento (máximo `AI_MAX_RETRIES`, tope 1), todas explícitas en `_clasificar`:
- SE reintenta: fallo al CONECTAR (la petición no salió) y HTTP 502/503 (pasarela/proveedor caído).
- NO se reintenta: autenticación, cuota/créditos, petición inválida, respuesta fuera de esquema, y cualquier timeout o
  corte DESPUÉS de enviar (puede haber consumo sin respuesta: reintentar podría duplicarlo).
Cada intento reserva una llamada de la cotización ANTES de salir y deja un evento en el registro de consumo.

La API Key se lee del entorno en el momento de llamar; no se guarda en atributos ni aparece en mensajes ni logs.
"""

import asyncio
import base64
import json
import logging
import os
import time
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx
from pydantic import ValidationError

from app.ai_agents.config import ConfigIA
from app.ai_agents.consumo import ErrorRegistro, EventoUso, ReservaUso
from app.ai_agents.controles import ControlesIA
from app.ai_agents.imagenes import ImagenProcesada
from app.ai_agents.prompts import ESQUEMA_JSON, PROMPT_VERSION, SISTEMA, USUARIO, SalidaVisual
from app.ai_agents.providers.base import ErrorProveedor
from app.ai_agents.schemas.analisis import (
    ConsumoProveedor,
    ErrorTipo,
    MetaEjecucion,
    RespuestaProvider,
    SolicitudAnalisis,
)

log = logging.getLogger("ai_lab.openrouter")

URL_OPENROUTER = "https://openrouter.ai/api/v1/chat/completions"
NOMBRE = "openrouter"

# Tarifas públicas (USD por token) solo para ESTIMAR cuando OpenRouter no devuelve `usage.cost`.
# Fuente: GET https://openrouter.ai/api/v1/models, consultado el 2026-12-10. Prevalece siempre el costo reportado.
TARIFAS_FUENTE = "openrouter.ai/api/v1/models"
TARIFAS_VERSION = "2026-12-10"
TARIFAS_USD_POR_TOKEN: dict[str, tuple[Decimal, Decimal]] = {  # (entrada, salida)
    "google/gemini-3.5-flash-lite": (Decimal("0.0000003"), Decimal("0.0000025")),
    "qwen/qwen3.8-flash": (Decimal("0.000000113"), Decimal("0.000000382")),
}

_HTTP_ERROR: dict[int, tuple[ErrorTipo, str, bool]] = {  # status -> (tipo, estado, reintentable)
    400: ("solicitud_invalida", "error_solicitud", False),
    401: ("autenticacion", "error_autenticacion", False),
    402: ("cuota", "error_cuota", False),
    403: ("autenticacion", "error_autenticacion", False),
    404: ("solicitud_invalida", "error_solicitud", False),  # p. ej. ningún endpoint admite los parámetros pedidos
    408: ("timeout", "error_timeout", False),
    422: ("solicitud_invalida", "error_solicitud", False),
    429: ("cuota", "error_cuota", False),
    502: ("servidor", "error_servidor", True),
    503: ("servidor", "error_servidor", True),
}
_MENSAJES: dict[ErrorTipo, str] = {
    "autenticacion": "OpenRouter rechazó la autenticación (revisa OPENROUTER_API_KEY).",
    "cuota": "OpenRouter rechazó la solicitud por créditos o límite de uso.",
    "solicitud_invalida": "OpenRouter rechazó la solicitud (parámetros o modelo no admitidos por ningún endpoint).",
    "timeout": "La solicitud a OpenRouter excedió el tiempo límite; pudo generar consumo. Revisa Activity antes de repetir.",
    "servidor": "OpenRouter o el proveedor de inferencia no estaban disponibles.",
    "conexion": "No se pudo conectar con OpenRouter.",
    "respuesta_invalida": "El modelo no devolvió una respuesta válida según el esquema.",
}


def _decimal(valor: Any) -> Decimal | None:
    if isinstance(valor, bool) or valor is None:
        return None
    try:
        d = Decimal(str(valor))
    except InvalidOperation:
        return None
    return d if d.is_finite() and d >= 0 else None


def _entero(valor: Any) -> int | None:
    return valor if isinstance(valor, int) and not isinstance(valor, bool) and valor >= 0 else None


class _Intento:
    """Resultado interno de UNA llamada HTTP: o un cuerpo 200 o un error clasificado."""

    def __init__(self):
        self.error: ErrorTipo | None = None
        self.estado = "ok"
        self.reintentable = False
        self.http_status: int | None = None
        self.cuerpo: dict | None = None
        self.enviada = True  # False solo si falló antes de enviar nada (conexión)


class OpenRouterProvider:
    nombre = NOMBRE
    simulado = False

    def __init__(self, modelo: str, config: ConfigIA, controles: ControlesIA, *, request_id: str,
                 cliente: httpx.AsyncClient | None = None):
        self.modelo = modelo
        self._config, self._controles, self._request_id, self._cliente = config, controles, request_id, cliente
        self._repetida = False

    # --- solicitud -------------------------------------------------------------------------------------------

    def construir_payload(self, imagen: ImagenProcesada) -> dict:
        """Cuerpo de la petición. Público para poder auditarlo en las pruebas (no contiene la API Key)."""
        b64 = base64.b64encode(imagen.datos).decode("ascii")
        payload = {
            "model": self.modelo,
            "messages": [
                {"role": "system", "content": SISTEMA},
                {"role": "user", "content": [
                    {"type": "text", "text": USUARIO},
                    {"type": "image_url", "image_url": {"url": f"data:{imagen.tipo_mime};base64,{b64}"}},
                ]},
            ],
            "response_format": {"type": "json_schema",
                                "json_schema": {"name": "analisis_visual", "strict": True, "schema": ESQUEMA_JSON}},
            "max_tokens": self._config.max_tokens_salida,
            "temperature": 0,
            # require_parameters: solo endpoints que admiten TODO lo pedido (imagen + JSON Schema + reasoning).
            # allow_fallbacks=false: no se salta a otro proveedor de inferencia si el elegido falla.
            "provider": {"require_parameters": True, "allow_fallbacks": False},
            "stream": False,
        }
        esfuerzo = self._config.esfuerzo_razonamiento(self.modelo)  # AJ-002: según modelo; None = no se envía
        if esfuerzo is not None:
            payload["reasoning"] = {"effort": esfuerzo}
        return payload

    def cabeceras(self, clave: str) -> dict[str, str]:
        """Atribución oficial de OpenRouter (X-Title y HTTP-Referer opcional). Sin datos del proyecto ni del usuario."""
        h = {"Authorization": f"Bearer {clave}", "X-Title": self._config.app_titulo}
        if self._config.app_url:
            h["HTTP-Referer"] = self._config.app_url
        return h

    # --- ejecución -------------------------------------------------------------------------------------------

    async def analizar_async(self, solicitud: SolicitudAnalisis, imagen: ImagenProcesada) -> RespuestaProvider:
        if not self._config.modelo_autorizado(self.modelo):
            raise ErrorProveedor("modelo_no_autorizado", "El modelo no está en AI_ALLOWED_MODELS.", simulado=False)
        clave = os.environ.get("OPENROUTER_API_KEY", "").strip()
        if not clave:
            raise ErrorProveedor("credenciales_ausentes", "Falta OPENROUTER_API_KEY en el entorno del servidor.",
                                 simulado=False)
        payload = self.construir_payload(imagen)
        propio = self._cliente is None
        cliente = self._cliente or httpx.AsyncClient(follow_redirects=False)  # sin redirecciones: la clave no viaja a otro host
        try:
            return await self._con_reintentos(cliente, clave, payload, solicitud)
        finally:
            if propio:
                await cliente.aclose()

    async def _con_reintentos(self, cliente, clave, payload, solicitud) -> RespuestaProvider:
        maximo = 1 + self._config.max_reintentos
        # AJ-004: ¿esta misma imagen (evidencia) ya se analizó en la cotización? Se mide ANTES de la primera llamada.
        try:
            self._repetida = await asyncio.to_thread(self._controles.registro.evidencia_vista,
                                                     solicitud.cotizacion_id, solicitud.evidencia_id)
        except ErrorRegistro:
            raise self._controles.llamadas._no_fiable() from None
        for n in range(1, maximo + 1):
            try:
                # Reserva DURABLE (escrita y sincronizada) antes de salir: si no se confirma, no hay llamada.
                reserva = ReservaUso(
                    request_id=self._request_id, cotizacion_id=solicitud.cotizacion_id, grupo_id=solicitud.grupo_id,
                    evidencia_id=solicitud.evidencia_id, modelo_solicitado=self.modelo, rol=solicitud.rol,
                    intento_llamada=n, reintento_tecnico=n > 1, prompt_version=PROMPT_VERSION)
                await self._controles.llamadas.reservar(reserva, self._config.max_llamadas_por_cotizacion)
            except ErrorProveedor:
                if n == 1:
                    raise
                break  # no hay cupo para el reintento: se devuelve el error original del intento anterior
            intento, consumo = await self._una_llamada(cliente, clave, payload, solicitud, n, reserva.intento_id)
            if intento.error is None:
                return self._respuesta(solicitud, consumo, intento)
            ultimo_error = (intento.error, consumo)
            if not (intento.reintentable and n < maximo):
                break
            log.warning("openrouter reintento técnico (%s) request=%s", intento.estado, self._request_id)
        tipo, consumo = ultimo_error
        raise ErrorProveedor(tipo, _MENSAJES[tipo], consumo, simulado=False)

    async def _una_llamada(self, cliente, clave, payload, solicitud, n, intento_id) -> tuple[_Intento, ConsumoProveedor]:
        t0 = time.perf_counter()
        try:
            intento = await self._enviar(cliente, clave, payload)
        except asyncio.CancelledError:
            # Cancelación tras iniciar el envío: la reserva se conserva y se intenta dejar constancia (consumo
            # desconocido = null, nunca 0). La cancelación NO se suprime.
            await self._cerrar_sin_respuesta(solicitud, n, intento_id, t0, "cancelado", "error_cancelado", payload)
            raise
        except Exception:
            await self._cerrar_sin_respuesta(solicitud, n, intento_id, t0, "desconocido", "error_desconocido", payload)
            raise
        latencia = round((time.perf_counter() - t0) * 1000)
        cuerpo = intento.cuerpo or {}
        usage = cuerpo.get("usage") if isinstance(cuerpo.get("usage"), dict) else {}
        if intento.error is None:
            intento = self._validar_contenido(intento)  # puede convertirlo en error por respuesta inválida
        consumo = self._consumo(usage, cuerpo, intento, latencia, n).model_copy(update={
            "evidencia_id": solicitud.evidencia_id, "misma_imagen_ya_analizada": self._repetida,
            "razonamiento_solicitado": (payload.get("reasoning") or {}).get("effort")})
        try:
            await self._controles.registro.registrar_resultado(EventoUso(
            intento_id=intento_id, estado_terminal=self._estado_terminal(intento),
            request_id=self._request_id, generation_id=consumo.generation_id,
            cotizacion_id=solicitud.cotizacion_id, grupo_id=solicitud.grupo_id, evidencia_id=solicitud.evidencia_id,
            rol=solicitud.rol, misma_imagen_ya_analizada=self._repetida, reintento_tecnico=n > 1,
            razonamiento_solicitado=(payload.get("reasoning") or {}).get("effort"), intento_llamada=n,
            modelo_solicitado=self.modelo, modelo_devuelto=consumo.modelo_devuelto,
            proveedor_inferencia=consumo.proveedor_inferencia, prompt_version=PROMPT_VERSION,
            tokens_entrada=consumo.tokens_entrada, tokens_salida=consumo.tokens_salida,
            tokens_razonamiento=consumo.tokens_razonamiento, tokens_total=consumo.tokens_total,
            imagenes=consumo.imagenes, latencia_ms=latencia, estado=consumo.estado, http_status=intento.http_status,
            costo_reportado_usd=consumo.costo_reportado_usd, costo_estimado_usd=consumo.costo_estimado_usd,
            tarifas_fuente=consumo.tarifas_fuente, tarifas_version=consumo.tarifas_version,
            ))
        except ErrorRegistro:
            # La llamada SÍ ocurrió pero no quedó su resultado: la reserva se conserva (el límite sigue correcto), no se
            # devuelve como éxito, no se reintenta y el registro queda marcado como no fiable (bloquea nuevas llamadas).
            raise ErrorProveedor(
                "registro_no_confiable",
                "La llamada al proveedor se realizó, pero su resultado o consumo no pudo registrarse. "
                "Revisa OpenRouter Activity; no se harán más llamadas reales hasta reiniciar el laboratorio.",
                consumo, simulado=False) from None
        log.info("openrouter llamada %d modelo=%s estado=%s http=%s %d ms request=%s", n, self.modelo,
                 consumo.estado, intento.http_status, latencia, self._request_id)
        return intento, consumo

    @staticmethod
    def _estado_terminal(intento: "_Intento") -> str:
        if intento.error is None:
            return "exitoso"
        if intento.enviada and intento.estado in ("error_timeout", "error_conexion"):
            return "desconocido"  # se envió y no sabemos si hubo consumo
        return "fallido"

    async def _cerrar_sin_respuesta(self, solicitud, n, intento_id, t0, terminal, estado, payload) -> None:
        """Evento terminal best-effort para cancelación/error inesperado. Si falla, la reserva queda como respaldo."""
        evento = EventoUso(
            intento_id=intento_id, estado_terminal=terminal, request_id=self._request_id,
            cotizacion_id=solicitud.cotizacion_id, grupo_id=solicitud.grupo_id, evidencia_id=solicitud.evidencia_id,
            rol=solicitud.rol, misma_imagen_ya_analizada=self._repetida, reintento_tecnico=n > 1, intento_llamada=n,
            razonamiento_solicitado=(payload.get("reasoning") or {}).get("effort"), modelo_solicitado=self.modelo,
            prompt_version=PROMPT_VERSION, imagenes=1, latencia_ms=round((time.perf_counter() - t0) * 1000), estado=estado)
        try:
            await asyncio.shield(self._controles.registro.registrar_resultado(evento))
        except (ErrorRegistro, asyncio.CancelledError):
            pass

    async def _enviar(self, cliente: httpx.AsyncClient, clave: str, payload: dict) -> _Intento:
        r = _Intento()
        total = self._config.timeout_solicitud_s
        timeout = httpx.Timeout(connect=min(10.0, total), read=total, write=total, pool=5.0)
        try:
            async with asyncio.timeout(total):
                resp = await cliente.post(URL_OPENROUTER, json=payload, timeout=timeout,
                                          headers=self.cabeceras(clave))
        except (httpx.ConnectError, httpx.ConnectTimeout):
            r.error, r.estado, r.reintentable, r.enviada = "conexion", "error_conexion", True, False
            return r
        except (httpx.TimeoutException, TimeoutError):  # tras enviar: ambiguo (¿hubo consumo?) => NO se reintenta
            r.error, r.estado = "timeout", "error_timeout"
            return r
        except httpx.HTTPError:  # corte/lectura/protocolo tras enviar: tampoco se reintenta
            r.error, r.estado = "conexion", "error_conexion"
            return r
        r.http_status = resp.status_code
        try:
            cuerpo = resp.json()
        except ValueError:
            cuerpo = None
        r.cuerpo = cuerpo if isinstance(cuerpo, dict) else None
        if resp.status_code == 200 and r.cuerpo is not None and "error" not in r.cuerpo:
            return r
        if resp.status_code == 200:  # 200 pero con error en el cuerpo (o cuerpo ilegible)
            if r.cuerpo is None:
                r.error, r.estado = "respuesta_invalida", "error_respuesta_invalida"
                return r
            codigo = r.cuerpo["error"].get("code") if isinstance(r.cuerpo["error"], dict) else None
            tipo, estado, reintentable = _HTTP_ERROR.get(codigo if isinstance(codigo, int) else 0,
                                                         ("servidor", "error_servidor", False))
            r.error, r.estado, r.reintentable = tipo, estado, reintentable
            return r
        tipo, estado, reintentable = _HTTP_ERROR.get(resp.status_code, ("servidor", "error_servidor", False))
        r.error, r.estado, r.reintentable = tipo, estado, reintentable
        return r

    def _validar_contenido(self, intento: _Intento) -> _Intento:
        try:
            eleccion = intento.cuerpo["choices"][0]
            if eleccion.get("finish_reason") == "length":
                raise ValueError("salida truncada por AI_MAX_OUTPUT_TOKENS")
            contenido = eleccion["message"]["content"]
            if not isinstance(contenido, str):
                raise ValueError("contenido no textual")
            intento.cuerpo["_salida"] = SalidaVisual.model_validate(json.loads(contenido))
        except (KeyError, IndexError, TypeError, ValueError, ValidationError):  # ValidationError y JSONDecodeError son ValueError
            intento.error, intento.estado = "respuesta_invalida", "error_respuesta_invalida"
        return intento

    # --- consumo -----------------------------------------------------------------------------------------------

    def _consumo(self, usage: dict, cuerpo: dict, intento: _Intento, latencia: int, n: int) -> ConsumoProveedor:
        entrada, salida = _entero(usage.get("prompt_tokens")), _entero(usage.get("completion_tokens"))
        detalle = usage.get("completion_tokens_details")
        razon = _entero(detalle.get("reasoning_tokens")) if isinstance(detalle, dict) else None
        total = _entero(usage.get("total_tokens"))
        if total is None and entrada is not None and salida is not None:
            total = entrada + salida  # salida ya incluye el razonamiento: no se suma dos veces
        reportado = _decimal(usage.get("cost"))
        estimado, fuente = None, None
        if reportado is not None:
            fuente = "reportado"
        elif entrada is not None and salida is not None and self.modelo in TARIFAS_USD_POR_TOKEN:
            tin, tout = TARIFAS_USD_POR_TOKEN[self.modelo]
            estimado, fuente = entrada * tin + salida * tout, "estimado"
        proveedor = cuerpo.get("provider")
        return ConsumoProveedor(
            request_id=self._request_id, proveedor=NOMBRE, modelo=self.modelo,
            tokens_entrada=entrada, tokens_salida=salida, tokens_razonamiento=razon, tokens_total=total,
            imagenes=1 if intento.enviada else 0,
            costo_reportado_usd=reportado, costo_estimado_usd=estimado, costo_fuente=fuente,
            tarifas_fuente=TARIFAS_FUENTE if estimado is not None else None,
            tarifas_version=TARIFAS_VERSION if estimado is not None else None,
            proveedor_inferencia=proveedor if isinstance(proveedor, str) else None,
            modelo_devuelto=cuerpo.get("model") if isinstance(cuerpo.get("model"), str) else None,
            generation_id=cuerpo.get("id") if isinstance(cuerpo.get("id"), str) else None,
            intento_llamada=n, latencia_ms=latencia, estado=intento.estado, simulado=False,
        )

    def _respuesta(self, solicitud: SolicitudAnalisis, consumo: ConsumoProveedor, intento: _Intento) -> RespuestaProvider:
        salida: SalidaVisual = intento.cuerpo["_salida"]
        meta = MetaEjecucion(simulado=False, proveedor=NOMBRE, modelo=self.modelo, request_id=self._request_id,
                             prompt_version=PROMPT_VERSION)
        return RespuestaProvider(detecciones=salida.detecciones(), calidad=salida.calidad, motivo=salida.motivo,
                                 incertidumbres=salida.lista_incertidumbres(), consumo=consumo, meta=meta)
