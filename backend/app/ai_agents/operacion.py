"""AI-009.A: piezas PURAS del endpoint `POST /api/ai/cotizaciones/{id}/analizar` (sin SQLAlchemy ni FastAPI).

Aquí vive todo lo que se puede probar sin base de datos: la identidad de una operación (clave de idempotencia y huella), la elección del
proveedor desde el SERVIDOR, el evento de consumo CT-006 que se envía a P2, la reasignación de ids al guardar en P2 y el mapa de errores.
La persistencia (transacciones, bloqueos) está en `persistencia/repositorio.py` y la orquestación en `servicio.py`.
"""

import hashlib
import json
import re
import uuid
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from app.ai_agents.config import ConfigIA
from app.ai_agents.evidencia import EstadoGrupo
from app.ai_agents.providers.base import ErrorProveedor
from app.ai_agents.schemas.analisis import ConsumoProveedor

MAX_FOTOS_GRUPO = 2
MAX_FOTOS_COTIZACION = 6
MAX_FALLOS_TECNICOS = 3
HOLGURA_RESERVA_S = 30.0  # una operación en curso más vieja que (timeout + holgura) se da por «resultado desconocido»

ESTADOS_OPERACION = ("reservada", "proveedor_en_curso", "completada", "fallida", "resultado_desconocido")
ESTADOS_ACTIVOS = ("reservada", "proveedor_en_curso")

_CLAVE = re.compile(r"^[A-Za-z0-9._:\-]{8,128}$")
_ID_SERVIDOR = re.compile(r"\b(?:obj|act)-\d+\b")


class ErrorOperacion(Exception):
    """Error de la operación con su código HTTP y código estable (se convierte en `AppError` de P2 en el router)."""

    def __init__(self, status: int, codigo: str, mensaje: str, detalles: Any = None):
        super().__init__(mensaje)
        self.status, self.codigo, self.mensaje, self.detalles = status, codigo, mensaje, detalles


# --- identidad de la operación ------------------------------------------------------------------------------------------------------------


def resolver_clave(idempotency_key: str | None, client_action_id: str | None) -> str | None:
    """`Idempotency-Key` y `X-Client-Action-ID` (el frontend manda el mismo valor en ambas). Si faltan las dos no hay idempotencia por clave:
    la misma fotografía repetida en el grupo se rechaza igualmente (no se cuenta dos veces). Si traen valores distintos → 422."""
    valores = [v.strip() for v in (idempotency_key, client_action_id) if v and v.strip()]
    if not valores:
        return None
    if len(set(valores)) > 1:
        raise ErrorOperacion(422, "clave_inconsistente", "Idempotency-Key y X-Client-Action-ID deben coincidir.")
    if not _CLAVE.match(valores[0]):
        raise ErrorOperacion(422, "clave_invalida", "La clave de idempotencia debe tener 8–128 caracteres (letras, números, «.», «_», «:», «-»).")
    return valores[0]


def huella(cotizacion_id: str, grupo_id: str, accion_id: str | None, sha256_imagen: str) -> str:
    """Huella del CONTENIDO de la petición (no del tiempo): misma clave + otra huella = reutilización indebida de la clave."""
    base = json.dumps([cotizacion_id, grupo_id, accion_id or "", sha256_imagen], ensure_ascii=False)
    return hashlib.sha256(base.encode()).hexdigest()


def validar_ids(cotizacion_id: str, grupo_id: str, accion_id: str | None) -> None:
    if not 1 <= len(grupo_id) <= 60 or not grupo_id.isprintable() or grupo_id != grupo_id.strip():
        raise ErrorOperacion(422, "grupo_invalido", "grupo_id debe tener entre 1 y 60 caracteres imprimibles, sin espacios en los extremos.")
    if accion_id is not None and (not 1 <= len(accion_id) <= 20 or not accion_id.isprintable()):
        raise ErrorOperacion(422, "accion_invalida", "accion_id no es válido.")
    if not 1 <= len(cotizacion_id) <= 40:
        raise ErrorOperacion(404, "cotizacion_no_encontrada", "No existe esa cotización.")


# --- proveedor: lo decide el servidor ----------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ProveedorElegido:
    nombre: str  # «mock» | «openrouter»
    modelo: str
    simulado: bool


def elegir_proveedor(config: ConfigIA) -> ProveedorElegido:
    """El cliente NO elige proveedor ni modelo. `AI_PROVIDER` (entorno del servidor) manda; el real exige además `AI_LAB_REAL_ENABLED=true` y la clave. No hay
    respaldo silencioso de OpenRouter a Mock: si se pidió el real y algo falta, es un error 503 explícito."""
    if config.proveedor == "mock":
        return ProveedorElegido("mock", "mock-v1", True)
    if not config.real_habilitado:  # el mismo interruptor de llamadas reales que ya existía (AI_LAB_REAL_ENABLED): AI_PROVIDER solo no basta
        raise ErrorOperacion(503, "modo_real_deshabilitado", "El proveedor real está seleccionado pero las llamadas reales no están habilitadas (AI_LAB_REAL_ENABLED).")
    if not config.api_key_configurada():
        raise ErrorOperacion(503, "credenciales_ausentes", "El proveedor real está configurado pero falta OPENROUTER_API_KEY en el servidor.")
    if not config.modelo_autorizado(config.modelo_primario):
        raise ErrorOperacion(503, "modelo_no_autorizado", "El modelo configurado no está en AI_ALLOWED_MODELS.")
    return ProveedorElegido("openrouter", config.modelo_primario, False)


def config_efectiva(config: ConfigIA) -> ConfigIA:
    """COR-014.2: en el endpoint de producción NO hay reintentos automáticos internos del proveedor, sea cual sea `AI_MAX_RETRIES`.
    Cada posible llamada real tiene su reserva CT-006 persistente y su evento terminal; un reintento interno no los tendría. El reintento lo decide
    la persona con una clave de idempotencia nueva. (Decisión de MVP; el laboratorio conserva su configuración.)"""
    return replace(config, max_reintentos=0)


def llamadas_a_reservar(proveedor: ProveedorElegido, config: ConfigIA) -> int:
    """Llamadas reales que una operación puede hacer como máximo. Mock = 0; real = 1."""
    return 0 if proveedor.simulado else 1  # COR-014.2: una llamada real por operación (sin reintentos internos)


def lease_s(config: ConfigIA) -> float:
    return config.timeout_solicitud_s + HOLGURA_RESERVA_S


# --- consumo CT-006 -----------------------------------------------------------------------------------------------------------------------

_METADATOS = ("evidencia_id", "generation_id", "modelo_devuelto", "proveedor_inferencia", "tokens_total", "tarifas_fuente", "tarifas_version",
              "razonamiento_solicitado", "misma_imagen_ya_analizada", "intento_llamada", "costo_fuente")


def nuevo_request_id() -> str:
    """Base ALEATORIA (no derivada de un contador de tabla) del identificador de consumo de una operación: así nunca choca con el historial de
    `consumo_ia` aunque la tabla de operaciones se recree o se restaure."""
    return "ai-" + uuid.uuid4().hex[:24]


def request_id_consumo(base: str, intento_llamada: int = 1) -> str:
    """Identificador estable y único del evento: el mismo para la reserva y para su resultado (`≤ 100`)."""
    return f"{base}-{intento_llamada}"


def evento_reserva(*, request_id: str, cotizacion_id: str, grupo_id: str, proveedor: ProveedorElegido, fecha: datetime) -> dict:
    """Reserva de una llamada real (CT-006 `resultado_desconocido`, costos `null`): queda constancia ANTES de contactar al proveedor."""
    return {"request_id": request_id, "cotizacion_id": cotizacion_id, "empresa_id": "demo", "proveedor": proveedor.nombre, "modelo": proveedor.modelo,
            "imagenes": 0, "estado": "resultado_desconocido", "simulado": proveedor.simulado, "fecha": fecha, "grupo_id": grupo_id,
            "metadatos": {"estado_local": "reserva_pendiente", "peticion_http_confirmada": False}}


def _estado_p2(estado: str) -> str:
    """Estado de consumo de P2 (`^[a-z_]+$`, ≤ 40)."""
    limpio = re.sub(r"[^a-z_]", "_", estado.lower()).strip("_")
    return limpio[:40] or "desconocido"


def evento_resultado(consumo: ConsumoProveedor, *, request_id: str, cotizacion_id: str, grupo_id: str, proveedor: ProveedorElegido, fecha: datetime,
                     estado: str | None = None) -> dict:
    """CT-006 desde el consumo que informó el proveedor. NO se inventa nada: lo desconocido queda `null` (nunca 0) y los costos que el proveedor
    no reportó no se rellenan. `proveedor`/`modelo` son los SOLICITADOS (iguales a los de la reserva, que P2 exige para completarla); el
    modelo efectivo viaja en los metadatos."""
    meta: dict[str, Any] = {}
    for campo in _METADATOS:
        valor = getattr(consumo, campo, None)
        if isinstance(valor, (str, int, float, bool)) and valor is not None:
            meta[campo] = valor[:300] if isinstance(valor, str) else valor
    meta["estado_local"] = "resultado"
    # INT-002: la petición HTTP se confirma solo si SALIÓ (el proveedor real cuenta `imagenes=1` únicamente cuando envió); un fallo de conexión anterior
    # al envío informa `imagenes=0` y por tanto `False`. Mock nunca hace una petición HTTP.
    meta["peticion_http_confirmada"] = (not proveedor.simulado) and consumo.imagenes > 0
    evento = {"request_id": request_id, "cotizacion_id": cotizacion_id, "empresa_id": "demo", "proveedor": proveedor.nombre, "modelo": proveedor.modelo,
              "tokens_entrada": consumo.tokens_entrada, "tokens_salida": consumo.tokens_salida, "tokens_razonamiento": consumo.tokens_razonamiento,
              "imagenes": consumo.imagenes, "costo_estimado_usd": consumo.costo_estimado_usd, "costo_reportado_usd": consumo.costo_reportado_usd,
              "version_tarifa": consumo.tarifas_version, "latencia_ms": consumo.latencia_ms, "estado": _estado_p2(estado or consumo.estado),
              "simulado": proveedor.simulado, "fecha": fecha, "grupo_id": grupo_id, "metadatos": meta or None}
    for campo in ("costo_estimado_usd", "costo_reportado_usd"):
        if isinstance(evento[campo], Decimal):
            evento[campo] = evento[campo].quantize(Decimal("0.00000001"))
    return evento


def evento_desde_error(error: ErrorProveedor, *, request_id: str, cotizacion_id: str, grupo_id: str, proveedor: ProveedorElegido, fecha: datetime) -> dict | None:
    """Un intento fallido que sí tocó al proveedor deja su evento (con el consumo que informó, o desconocido). Sin consumo ni llamada real: None."""
    if error.consumo is not None:
        return evento_resultado(error.consumo, request_id=request_id, cotizacion_id=cotizacion_id, grupo_id=grupo_id, proveedor=proveedor, fecha=fecha,
                                estado="error_" + error.tipo)
    if proveedor.simulado:
        return None
    return {"request_id": request_id, "cotizacion_id": cotizacion_id, "empresa_id": "demo", "proveedor": proveedor.nombre, "modelo": proveedor.modelo,
            "imagenes": 0, "estado": _estado_p2("error_" + error.tipo), "simulado": False, "fecha": fecha, "grupo_id": grupo_id,
            "metadatos": {"estado_local": "resultado", "peticion_http_confirmada": False}}


def ahora() -> datetime:
    return datetime.now(timezone.utc)


# --- ids del servidor ---------------------------------------------------------------------------------------------------------------------


def ids_de(estado: EstadoGrupo) -> tuple[list[str], list[str]]:
    """(ids de objetos, ids de acciones) en el orden en que aparecen en el estado."""
    return [o.id for o in estado.inventario if o.id], [a.id for a in estado.acciones]


def remapear_ids(estado: EstadoGrupo, mapa: dict[str, str]) -> EstadoGrupo:
    """Reescribe `obj-NNN` / `act-NNN` en TODO el estado (inventario, acciones, respuestas, coincidencias, datos del usuario…) con el mapa dado.
    Los ids tienen la forma fija del servidor, así que se sustituyen como TOKENS completos en el JSON (una sola pasada: sin cadenas de cambios)."""
    if not mapa or all(k == v for k, v in mapa.items()):
        return estado
    texto = estado.model_dump_json()
    texto = _ID_SERVIDOR.sub(lambda m: mapa.get(m.group(0), m.group(0)), texto)
    return EstadoGrupo.model_validate_json(texto)


def mapa_de_ids_nuevos(locales: list[str], conocidos: set[str], guardados: list[str]) -> dict[str, str]:
    """Ids del agente que el servidor aún no conocía (líneas nuevas) → ids que P2 les asignó. P2 numera las líneas nuevas EN EL ORDEN en que
    aparecen y cada número es mayor que todos los anteriores de la cotización, así que se emparejan por orden. Si las cuentas no coinciden hay
    una incoherencia que no se disfraza."""
    nuevos_locales = [i for i in locales if i not in conocidos]
    nuevos_guardados = sorted((i for i in guardados if i not in conocidos), key=lambda s: int(s.rsplit("-", 1)[1]))
    if len(nuevos_locales) != len(nuevos_guardados):
        raise ErrorOperacion(500, "ids_inconsistentes", "No se pudieron emparejar los ids asignados por el servidor.")
    return dict(zip(nuevos_locales, nuevos_guardados))
