"""Registro de consumo real (AI-004, COR-001): libro JSONL append-only en `.local-ai/logs/usage.jsonl`.

Ciclo de vida de cada intento de llamada (una «llamada» = un `intento_id`):
  1. RESERVA (`tipo="reserva"`, `estado="pendiente"`): se escribe y se sincroniza a disco (flush + fsync) ANTES de enviar
     la petición HTTP. Si no se puede confirmar, la llamada NO se hace.
  2. RESULTADO (`tipo="resultado"`, mismo `intento_id`): consumo, costo, latencia y `estado_terminal`
     (`exitoso` | `fallido` | `cancelado` | `desconocido`). Los campos de consumo desconocidos quedan en `null`.
Las líneas nunca se modifican ni se borran. Una reserva sin resultado (caída, cancelación, fallo de escritura) sigue
contando para el límite: es «pendiente/desconocida» y NO se reenvía.
Compatibilidad: las líneas anteriores a COR-001 no tienen `tipo` ni `intento_id`; cada una es un resultado y cuenta como
una llamada. Agregación (AI-005): sumar costos SOLO de `tipo="resultado"` (y de las líneas heredadas), deduplicando por
`intento_id`; las reservas no llevan costo.

Qué se registra: identificadores, modelo, proveedor, tokens, latencia, estado y costo. Qué NO: imágenes, prompts,
respuestas del modelo, credenciales ni nombres de archivo. El archivo vive en `.local-ai/` (ignorado por Git).
La agregación persistente y la consulta por cotización son de AI-005; aquí solo hay un contador de llamadas.
"""

import asyncio
import contextlib
import json
import logging
import os
import re
import threading
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal, get_args

from pydantic import Field, PlainSerializer

from app.ai_agents.schemas.analisis import ModeloInterno, RolLlamada

log = logging.getLogger("ai_lab.consumo")
_RAIZ = Path(__file__).resolve().parents[3]  # backend/app/ai_agents/consumo.py -> raíz del repositorio
_Importe = Annotated[Decimal, PlainSerializer(lambda d: format(d, "f"), return_type=str, when_used="json")]


def ruta_registro_defecto() -> Path:
    return Path(os.environ.get("AI_USAGE_LOG") or _RAIZ / ".local-ai" / "logs" / "usage.jsonl")


EstadoTerminal = Literal["exitoso", "fallido", "cancelado", "desconocido"]


class ErrorRegistro(Exception):
    """El libro de consumo no es fiable (no se pudo escribir/sincronizar, está corrupto o ya falló antes).
    El mensaje es genérico: nunca incluye rutas, contenido ni la excepción original."""


class ReservaUso(ModeloInterno):
    """Reserva durable escrita ANTES de llamar al proveedor. No lleva consumo ni costo."""

    tipo: Literal["reserva"] = "reserva"
    intento_id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    request_id: str
    cotizacion_id: str
    grupo_id: str
    evidencia_id: str | None = None
    modelo_solicitado: str
    rol: RolLlamada
    fecha_utc: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    intento_llamada: int = 1  # número de intento técnico dentro de la solicitud (2 = reintento)
    reintento_tecnico: bool = False
    prompt_version: str | None = None
    estado: Literal["pendiente"] = "pendiente"
    simulado: Literal[False] = False


class EventoUso(ModeloInterno):
    """Una llamada (o reintento) a un proveedor real. `null` = dato desconocido, nunca 0 inventado."""

    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    tipo: Literal["resultado"] = "resultado"
    intento_id: str = Field(pattern=r"^[0-9a-f]{32}$", description="El de su reserva (obligatorio).")
    estado_terminal: EstadoTerminal = "fallido"
    request_id: str  # identificador de la solicitud del laboratorio (el mismo en la llamada y su reintento)
    generation_id: str | None = None  # id de generación de OpenRouter, cuando existe
    cotizacion_id: str
    grupo_id: str
    evidencia_id: str | None = None
    fecha_utc: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    rol: RolLlamada
    misma_imagen_ya_analizada: bool = False  # True = revisión de la MISMA imagen; False = fotografía nueva
    razonamiento_solicitado: str | None = None
    reintento_tecnico: bool = False
    intento_llamada: int = 1
    modelo_solicitado: str
    modelo_devuelto: str | None = None
    proveedor_api: str = "openrouter"
    proveedor_inferencia: str | None = None
    prompt_version: str | None = None
    tokens_entrada: int | None = None
    tokens_salida: int | None = None  # ya INCLUYE los tokens de razonamiento
    tokens_razonamiento: int | None = None  # subconjunto de tokens_salida: no se suma otra vez
    tokens_total: int | None = None
    imagenes: int = 0
    latencia_ms: int | None = None
    estado: str
    http_status: int | None = None
    simulado: Literal[False] = False
    costo_reportado_usd: _Importe | None = None
    costo_estimado_usd: _Importe | None = None
    moneda: Literal["USD"] = "USD"
    tarifas_fuente: str | None = None
    tarifas_version: str | None = None


class RegistroUso:
    def __init__(self, ruta: Path | None = None):
        self._ruta_fija = ruta
        self._cerrojo = threading.Lock()
        self._confiable = True

    @property
    def ruta(self) -> Path:
        return self._ruta_fija or ruta_registro_defecto()

    @property
    def confiable(self) -> bool:
        """False tras un fallo de escritura/sincronización o un archivo corrupto: no se hacen más llamadas reales
        hasta reiniciar el servidor (tras revisar el archivo)."""
        return self._confiable

    def _no_confiable(self, motivo: str, exc: BaseException | None = None) -> ErrorRegistro:
        self._confiable = False
        log.error("Registro de consumo NO fiable (%s%s). Llamadas reales bloqueadas hasta reiniciar.", motivo,
                  f": {type(exc).__name__}" if exc else "")
        return ErrorRegistro("El registro de consumo no es fiable: se bloquean las llamadas reales al proveedor.")

    # --- escritura durable ---------------------------------------------------------------------------------------

    def _agregar(self, linea: str) -> None:
        """Hilo aparte. Añade UNA línea completa y la sincroniza a disco (fsync del archivo y, si es nuevo, del
        directorio). Fuerza permisos 0600 también en archivos preexistentes."""
        ruta = self.ruta
        datos = linea.encode("utf-8")
        with self._cerrojo:
            ruta.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            nuevo = not ruta.exists()
            fd = os.open(ruta, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_CLOEXEC, 0o600)
            try:
                os.fchmod(fd, 0o600)
                if os.fstat(fd).st_mode & 0o077:
                    raise OSError("permisos")
                if not nuevo and os.fstat(fd).st_size > 0:
                    with ruta.open("rb") as f:  # una línea final incompleta (caída a mitad de escritura) no se «pega»
                        f.seek(-1, os.SEEK_END)
                        if f.read(1) != b"\n":
                            raise ErrorRegistro("incompleto")
                vista = memoryview(datos)
                while vista:
                    vista = vista[os.write(fd, vista):]
                os.fsync(fd)
            finally:
                os.close(fd)
            if nuevo:
                dfd = os.open(ruta.parent, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(dfd)
                finally:
                    os.close(dfd)

    async def _persistir(self, registro: ModeloInterno) -> None:
        """Escribe y sincroniza sin bloquear el bucle. Si la tarea se cancela durante la escritura, ESPERA a que el
        hilo termine (para no dejar el libro en un estado incierto) y vuelve a lanzar la cancelación."""
        linea = json.dumps(registro.model_dump(mode="json"), ensure_ascii=False, separators=(",", ":")) + "\n"
        tarea = asyncio.ensure_future(asyncio.to_thread(self._agregar, linea))
        cancelada = False
        try:
            await asyncio.shield(tarea)
        except asyncio.CancelledError:
            cancelada = True
            with contextlib.suppress(BaseException):  # la escritura termina; su resultado se evalúa abajo
                await asyncio.shield(tarea)
        except BaseException:
            pass
        if tarea.done() and tarea.exception() is not None:
            exc = tarea.exception()
            raise self._no_confiable("escritura", exc) from None
        if cancelada:
            raise asyncio.CancelledError()

    async def reservar(self, reserva: ReservaUso, libro: "Libro | None" = None) -> None:
        """Escribe la reserva durable. Lanza ErrorRegistro si no se puede confirmar (la llamada NO debe hacerse).
        `libro` es el estado ya validado por quien llama (bajo su cerrojo); si no se da, se lee y valida aquí."""
        if not self._confiable:
            raise ErrorRegistro("El registro de consumo no es fiable: se bloquean las llamadas reales al proveedor.")
        if libro is None:
            libro = await asyncio.to_thread(self.leer_libro)
        if reserva.intento_id in libro.ids:  # un identificador repetido corrompería la deduplicación: no se escribe
            raise self._no_confiable("identificador de reserva duplicado")
        await self._persistir(reserva)

    async def registrar_resultado(self, evento: EventoUso) -> None:
        """Escribe el evento terminal. Lanza ErrorRegistro si falla (la reserva previa se conserva)."""
        await self._persistir(evento)

    async def registrar(self, evento: EventoUso) -> bool:
        """Compatibilidad: True si quedó escrito, False si no (se avisa en el log, sin datos)."""
        try:
            await self.registrar_resultado(evento)
            return True
        except ErrorRegistro:
            return False

    # --- lectura y validación semántica del libro ------------------------------------------------------------------

    def _fallo_lectura(self, motivo: str, bloquear: bool) -> ErrorRegistro:
        if bloquear:
            return self._no_confiable(motivo)
        log.error("Estadísticas: registro de consumo ilegible (%s).", motivo)
        return ErrorRegistro("El registro de consumo es inconsistente: no se pueden calcular estadísticas.")

    def _bruto(self, bloquear: bool = True):
        """Líneas del libro como objetos JSON. Ilegible, incompleta (sin salto final) o que no sea un objeto => bloquea."""
        ruta = self.ruta
        if not ruta.exists():
            return
        with self._cerrojo, ruta.open("rb") as f:
            for crudo in f:
                if not crudo.strip():
                    continue
                try:
                    e = json.loads(crudo.decode("utf-8"))
                except ValueError:
                    raise self._fallo_lectura("línea ilegible", bloquear) from None
                if not crudo.endswith(b"\n") or not isinstance(e, dict):
                    raise self._fallo_lectura("línea incompleta o con formato desconocido", bloquear)
                yield e

    def leer_libro(self, *, bloquear: bool = True) -> "Libro":
        """Reconstruye el estado de TODOS los intentos validando el libro completo (no solo una cotización).
        Cualquier inconsistencia deja el registro como no fiable y lanza ErrorRegistro (mensaje genérico; el motivo,
        sin valores, va al log). No modifica ni repara nada.

        `bloquear=False` (solo lectura, p. ej. las estadísticas de AI-005): una inconsistencia lanza igualmente ErrorRegistro,
        pero NO marca el registro como no fiable (eso solo lo decide el camino de escritura). La lectura completa se hace
        bajo el cerrojo de escritura, así que nunca ve una línea a medio escribir."""
        try:
            return _reconstruir(self._bruto(bloquear))
        except _Inconsistente as exc:
            if not bloquear:
                log.error("Estadísticas: libro de consumo inconsistente (%s).", exc)
                raise ErrorRegistro("El registro de consumo es inconsistente: no se pueden calcular estadísticas.") from None
            raise self._no_confiable(f"libro inconsistente: {exc}") from None

    def contar_llamadas(self, cotizacion_id: str) -> int:
        """Llamadas ÚNICAS de una cotización (reserva + resultado = 1; reserva pendiente cuenta; heredadas cuentan)."""
        return self.leer_libro().llamadas(cotizacion_id)

    def evidencia_vista(self, cotizacion_id: str, evidencia_id: str | None) -> bool:
        """¿Ya hay un intento de esta evidencia (imagen) en esta cotización? Distingue revisión vs. foto nueva."""
        return bool(evidencia_id) and (cotizacion_id, evidencia_id) in self.leer_libro().evidencias


# --- reglas semánticas del libro (COR-002) --------------------------------------------------------------------------

_ID = re.compile(r"^[0-9a-f]{32}$")
_ROLES = frozenset(get_args(RolLlamada))
_TERMINALES = frozenset(get_args(EstadoTerminal))
# Campos compartidos e INMUTABLES entre la reserva y su resultado. El modelo devuelto, los tokens, el costo, la latencia,
# el HTTP y el estado SÍ pueden diferir (se conocen al ejecutar), así que no se comparan.
_INMUTABLES = ("cotizacion_id", "request_id", "grupo_id", "evidencia_id", "modelo_solicitado", "rol", "intento_llamada",
               "reintento_tecnico", "prompt_version")
_MARCAS_NUEVO_FORMATO = ("tipo", "intento_id", "estado_terminal")


class _Inconsistente(Exception):
    pass


class Libro:
    """Estado reconstruido y validado del libro."""

    def __init__(self):
        self.reservas: dict[str, dict] = {}
        self.resultados: dict[str, dict] = {}
        self.heredadas: dict[str, int] = {}
        self.legado: list[dict] = []  # líneas anteriores a COR-001, tal cual (solo lectura; para estadísticas)
        self.evidencias: set[tuple[str, str]] = set()

    @property
    def ids(self) -> set[str]:
        return set(self.reservas)

    def llamadas(self, cotizacion_id: str) -> int:
        nuevas = sum(1 for r in self.reservas.values() if r["cotizacion_id"] == cotizacion_id)
        return nuevas + self.heredadas.get(cotizacion_id, 0)


def _texto(e: dict, campo: str, *, vacio_ok: bool = False) -> str:
    v = e.get(campo)
    if not isinstance(v, str) or (not v and not vacio_ok) or len(v) > 200:
        raise _Inconsistente("campo obligatorio ausente o inválido")
    return v


def _fecha(e: dict) -> datetime:
    try:
        f = datetime.fromisoformat(_texto(e, "fecha_utc"))
    except ValueError:
        raise _Inconsistente("fecha inválida") from None
    if f.tzinfo is None:
        raise _Inconsistente("fecha sin zona horaria")
    return f


def _comunes(e: dict) -> None:
    for campo in ("cotizacion_id", "request_id", "grupo_id", "modelo_solicitado"):
        _texto(e, campo)
    if e.get("evidencia_id") is not None:
        _texto(e, "evidencia_id")
    if e.get("rol") not in _ROLES:
        raise _Inconsistente("rol inválido")
    n = e.get("intento_llamada")
    if isinstance(n, bool) or n not in (1, 2) or e.get("reintento_tecnico") is not (n == 2):
        raise _Inconsistente("número de intento o reintento inválido")
    if e.get("simulado") is not False:
        raise _Inconsistente("un registro real no puede ser simulado")
    _fecha(e)


def _reconstruir(lineas) -> Libro:
    libro = Libro()
    for e in lineas:
        _texto(e, "cotizacion_id")
        tipo = e.get("tipo")
        if tipo is None:
            # Histórico (anterior a COR-001): ninguna marca del formato nuevo. Si hay alguna, es un registro nuevo mal formado.
            if any(m in e for m in _MARCAS_NUEVO_FORMATO):
                raise _Inconsistente("registro del formato nuevo parcialmente formado")
            libro.heredadas[e["cotizacion_id"]] = libro.heredadas.get(e["cotizacion_id"], 0) + 1
            libro.legado.append(e)
            if isinstance(e.get("evidencia_id"), str):
                libro.evidencias.add((e["cotizacion_id"], e["evidencia_id"]))
            continue
        if tipo not in ("reserva", "resultado"):
            raise _Inconsistente("tipo de registro desconocido")
        iid = e.get("intento_id")
        if not isinstance(iid, str) or not _ID.match(iid):
            raise _Inconsistente("identificador de intento ausente o inválido")
        _comunes(e)
        if tipo == "reserva":
            if e.get("estado") != "pendiente":
                raise _Inconsistente("la reserva debe estar pendiente")
            if "estado_terminal" in e:
                raise _Inconsistente("la reserva no puede tener estado terminal")
            if iid in libro.reservas:
                raise _Inconsistente("reserva duplicada")
            libro.reservas[iid] = e
            if isinstance(e.get("evidencia_id"), str):
                libro.evidencias.add((e["cotizacion_id"], e["evidencia_id"]))
            continue
        # resultado
        reserva = libro.reservas.get(iid)
        if reserva is None:
            raise _Inconsistente("resultado sin reserva previa")
        if iid in libro.resultados:
            raise _Inconsistente("resultado duplicado")
        terminal, estado = e.get("estado_terminal"), e.get("estado")
        if terminal not in _TERMINALES or not isinstance(estado, str):
            raise _Inconsistente("estado terminal inválido")
        coherente = {"exitoso": estado == "ok", "cancelado": estado == "error_cancelado",
                     "fallido": estado.startswith("error_") and estado != "error_cancelado",
                     "desconocido": estado.startswith("error_") and estado != "error_cancelado"}[terminal]
        if not coherente:
            raise _Inconsistente("estado inicial y terminal contradictorios")
        for campo in _INMUTABLES:
            if reserva.get(campo) != e.get(campo):
                raise _Inconsistente("metadatos inmutables contradictorios")
        if _fecha(e) < _fecha(reserva):
            raise _Inconsistente("resultado anterior a su reserva")
        libro.resultados[iid] = e
    return libro
