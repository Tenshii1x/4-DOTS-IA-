"""Interfaz de proveedores de visión. Un proveedor real (p. ej. Gemini, AI-004) la implementará."""

from typing import Any, Protocol

from pydantic import ValidationError

from app.ai_agents.imagenes import ImagenProcesada

from app.ai_agents.schemas.analisis import (
    ConsumoProveedor,
    ErrorTipo,
    RespuestaProvider,
    SolicitudAnalisis,
)


class ErrorProveedor(Exception):
    """Fallo controlado de un proveedor. No incluye credenciales ni datos sensibles."""

    def __init__(self, tipo: ErrorTipo, mensaje: str, consumo: ConsumoProveedor | None = None, *,
                 simulado: bool = True):
        super().__init__(mensaje)
        self.simulado = simulado
        self.tipo: ErrorTipo = tipo
        self.mensaje = mensaje
        self.consumo = consumo


class VisionProvider(Protocol):
    nombre: str
    modelo: str
    simulado: bool

    def analizar(self, solicitud: SolicitudAnalisis) -> RespuestaProvider:
        """Devuelve detecciones validadas o lanza ErrorProveedor."""
        ...


class VisionProviderAsync(Protocol):
    """Proveedor real (red): corrutina que recibe la imagen ya procesada. Nunca bloquea el bucle de eventos."""

    nombre: str
    modelo: str
    simulado: bool

    async def analizar_async(self, solicitud: SolicitudAnalisis, imagen: "ImagenProcesada") -> RespuestaProvider: ...


def validar_respuesta(payload: dict[str, Any], consumo: ConsumoProveedor | None = None) -> RespuestaProvider:
    """Valida la salida cruda de un proveedor; si no cumple el esquema, ErrorProveedor('respuesta_invalida')."""
    try:
        return RespuestaProvider.model_validate(payload)
    except ValidationError as exc:
        raise ErrorProveedor(
            "respuesta_invalida",
            f"La respuesta del proveedor no cumple el esquema ({exc.error_count()} errores).",
            consumo,
        ) from exc
