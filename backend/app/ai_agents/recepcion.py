"""COR-014.1: recepción acotada del cuerpo de `/analizar` (ASGI puro, sin FastAPI ni SQLAlchemy).

El límite se aplica MIENTRAS llegan los mensajes `http.request` (antes de que el analizador multipart los guarde en disco): cuenta los bytes reales,
sin fiarse de `Content-Length` (ausente, inválido o mentiroso, y transferencia fragmentada), y fija un plazo TOTAL para recibir el cuerpo.
Mismo criterio que `GuardiaLab` del laboratorio (AI-003), pero acotado a esta ruta: no hay middleware global ni toca las rutas de P2.
`AI_MAX_BODY_MB` = cuerpo HTTP completo (por defecto `AI_MAX_IMAGE_MB` + 1 MB); `AI_MAX_IMAGE_MB` sigue limitando el archivo aparte.
"""

import asyncio
import os
from collections.abc import Awaitable, Callable

from app.ai_agents.operacion import ErrorOperacion

SOBRECARGA_MB = 1.0
PLAZO_DEFECTO_S = 60.0
MAX_CAMPO_BYTES = 8 * 1024  # campos de texto del formulario (grupo_id, accion_id)


def _mb(nombre: str, defecto: float) -> float:
    bruto = os.environ.get(nombre, "").strip()
    try:
        valor = float(bruto) if bruto else defecto
    except ValueError:
        return defecto
    return valor if valor > 0 else defecto


def max_imagen_bytes() -> int:
    return int(_mb("AI_MAX_IMAGE_MB", 10.0) * 1024 * 1024)


def max_cuerpo_bytes() -> int:
    """Siempre mayor que el límite de imagen (la foto cabe dentro del cuerpo): un valor menor se corrige al de imagen + sobrecarga."""
    imagen = max_imagen_bytes()
    cuerpo = int(_mb("AI_MAX_BODY_MB", imagen / 1024 / 1024 + SOBRECARGA_MB) * 1024 * 1024)
    return cuerpo if cuerpo > imagen else imagen + int(SOBRECARGA_MB * 1024 * 1024)


def plazo_recepcion_s() -> float:
    return min(max(_mb("AI_UPLOAD_TIMEOUT_S", PLAZO_DEFECTO_S), 5.0), 300.0)


def _mensaje_limite(limite: int) -> str:
    return f"El cuerpo de la petición supera el máximo de {limite / 1024 / 1024:g} MB."


def rechazar_si_declarado_excede(headers, limite: int) -> None:
    """Atajo: un `Content-Length` válido y mayor que el límite se rechaza sin leer un byte. Uno ausente o inválido NO exime: se cuentan los bytes reales."""
    bruto = headers.get("content-length")
    if bruto is not None and bruto.strip().isdigit() and int(bruto) > limite:
        raise ErrorOperacion(413, "cuerpo_demasiado_grande", _mensaje_limite(limite))


def receive_limitado(receive: Callable[[], Awaitable[dict]], limite: int, plazo_s: float) -> Callable[[], Awaitable[dict]]:
    """Envuelve `receive`: lanza `ErrorOperacion` 413 al superar `limite` bytes acumulados y 408 al agotar el plazo TOTAL de recepción."""
    estado = {"bytes": 0, "completo": False}
    fin = asyncio.get_running_loop().time() + plazo_s

    async def recibir() -> dict:
        if estado["completo"]:
            return await receive()  # tras el cuerpo solo llega la desconexión: no cuenta para el plazo
        restante = fin - asyncio.get_running_loop().time()
        try:
            if restante <= 0:
                raise asyncio.TimeoutError
            mensaje = await asyncio.wait_for(receive(), restante)
        except asyncio.TimeoutError:
            raise ErrorOperacion(408, "tiempo_de_recepcion_agotado", "No se recibió la petición completa a tiempo.") from None
        if mensaje["type"] == "http.request":
            estado["bytes"] += len(mensaje.get("body", b""))
            estado["completo"] = not mensaje.get("more_body", False)
            if estado["bytes"] > limite:
                raise ErrorOperacion(413, "cuerpo_demasiado_grande", _mensaje_limite(limite))
        return mensaje

    return recibir
