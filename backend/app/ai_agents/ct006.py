"""Adaptador PRELIMINAR del registro local de consumo al contrato CT-006 de P2 (`EventoConsumoIA`).

Solo TRANSFORMA y define una interfaz de integración; no sincroniza con PostgreSQL, no importa SQLAlchemy ni nada de P2
(`app.services.consumo_ia.registrar_consumo_ia(db, evento)` es síncrono y necesita una `Session`: la conexión real se hace
en la fase de integración, ver `DestinoCT006`). Nada en este módulo se ejecuta solo.

Contrato revisado: `origin/feature/backend` @ 664b6a2 (`schemas/contrato.py` `EventoConsumoIA`, `services/consumo_ia.py`,
`docs/ia-en-docker.md`). No se modifica. Reglas de P2 que condicionan esta transformación:
- `request_id` único = nuestro `intento_id`. Reenviar el mismo evento es idempotente; con otros datos da 409.
- Costos: `costo_reportado_usd` (lo informa el proveedor) y `costo_estimado_usd` (lo calcula P1) pueden ir los dos; P2 usa el
  reportado si existe y si no el estimado. Ninguno = costo desconocido (`null`, nunca 0). P2 los redondea a 8 decimales
  (`ROUND_HALF_UP`) antes de guardar y de comparar reintentos; aquí se aplica el MISMO redondeo en la transferencia (el JSONL
  conserva la precisión original; si el redondeo cambia el valor, el original viaja en los metadatos).
- Una reserva sin resultado se envía como `estado="resultado_desconocido"` con costos `null`. P2 la cuenta como llamada
  FALLIDA y sin costo. Es la única que un resultado posterior (mismo `request_id`) puede reemplazar, siempre que conserve la
  identidad: cotización, empresa, grupo, simulado, proveedor y modelo. Por eso `proveedor`/`modelo` son los SOLICITADOS
  (estables entre reserva y resultado); el modelo y el proveedor efectivos van en los metadatos. P2 NO fusiona los metadatos
  de la reserva con los del resultado: los del resultado se calculan completos aquí.
- Diferencia de interpretación: para P2 «sin resultado» = fallida; para P1 una reserva pendiente NO demuestra que la petición
  HTTP saliera (pudo no enviarse, enviarse o quedar a medias). Esa naturaleza real viaja en los metadatos
  (`estado_local="reserva_pendiente"`, `peticion_http_confirmada=false`).
- `metadatos`: ≤ 30 claves `^[a-z0-9_]+$`, valores escalares (texto ≤ 300). Se usa una lista EXPLÍCITA (`METADATOS_PERMITIDOS`);
  nunca se transfieren prompts, respuestas, fotografías, rutas ni credenciales.

Resultado por intento (`Transformacion.estado`): `exportable` | `incompatible` (con motivos explícitos) | `omitido`
(experimentos `COT-LAB-*`, cotizaciones que no existirían en P2). No se inventan tokens, costos ni imágenes.
"""

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Protocol

from pydantic import ValidationError

from app.ai_agents.consumo import Libro
from app.ai_agents.estadisticas import Intento, intentos_desde_libro
from app.ai_agents.schemas.consumo_p2 import EventoConsumoIA

CAMPOS_CT006 = frozenset({
    "request_id", "cotizacion_id", "empresa_id", "proveedor", "modelo", "tokens_entrada", "tokens_salida",
    "tokens_razonamiento", "imagenes", "costo_estimado_usd", "costo_reportado_usd", "version_tarifa", "latencia_ms", "estado",
    "simulado", "fecha", "grupo_id", "metadatos"})
# Lista explícita de metadatos que pueden salir (clave → se rellena desde el registro local). Nada más.
METADATOS_PERMITIDOS = (
    "formato_registro", "estado_local", "estado_terminal", "peticion_http_confirmada", "rol", "evidencia_id",
    "solicitud_id", "intento_llamada", "reintento_tecnico", "misma_imagen_ya_analizada", "razonamiento_solicitado",
    "prompt_version", "generation_id", "http_status", "modelo_devuelto", "proveedor_inferencia", "tokens_total",
    "origen_costo", "costo_reportado_original_usd", "costo_estimado_original_usd", "tarifas_fuente", "tarifas_version",
    "estado_original")
DECIMALES_COSTO = Decimal("0.00000001")  # NUMERIC(14,8) en P2
_COTIZACION_P2 = re.compile(r"^COT-[A-Z0-9]{26}$")  # código de P2: «COT-» + 26 caracteres
_COSTO_MAX = Decimal(999_999)
_EXPONENTE_MAX = 400  # evita formatear/cuantizar números con exponentes absurdos
ESTADO_RESERVA = "resultado_desconocido"  # el que P2 reconoce como reserva sin resultado
_CODIGO = re.compile(r"^[a-z_]+$")


class DestinoCT006(Protocol):
    """Interfaz de integración: quien enlace P2 implementará esto con una `Session` y `registrar_consumo_ia`."""

    def registrar(self, evento: dict) -> None: ...


@dataclass
class Transformacion:
    intento_id: str
    estado: str  # exportable | incompatible | omitido
    evento: dict | None = None  # kwargs de EventoConsumoIA (solo si exportable)
    motivos: list[str] = field(default_factory=list)  # por qué es incompatible u omitido
    avisos: list[str] = field(default_factory=list)  # exportable, pero con algo que conviene saber (p. ej. redondeo)


# --- identificadores históricos (COR-004) --------------------------------------------------------------------------------


def contenido_canonico(linea: dict) -> str:
    return json.dumps(linea, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def id_estable(linea: dict, ocurrencia: int = 1) -> str:
    """Id determinista de una línea HISTÓRICA: `legado-` + SHA-256 del contenido canónico[:32] + `-` + nº de ocurrencia de
    ese mismo contenido en el libro COMPLETO (1, 2, …). Dos líneas idénticas reciben ids distintos; el id no cambia al añadir
    registros al final, ni al filtrar (el cálculo siempre usa el libro entero), y nunca es aleatorio. Longitud ≤ 48 (P2: ≤ 100)."""
    huella = hashlib.sha256(contenido_canonico(linea).encode()).hexdigest()
    return f"legado-{huella[:32]}-{ocurrencia}"


def ids_historicos(libro: Libro) -> dict[int, str]:
    """{posición (1-based) de la línea heredada: id estable}. Las posiciones son las del libro completo."""
    vistas: dict[str, int] = {}
    salida = {}
    for n, linea in enumerate(libro.legado, 1):
        c = contenido_canonico(linea)
        vistas[c] = vistas.get(c, 0) + 1
        salida[n] = id_estable(linea, vistas[c])
    return salida


# --- transformación -------------------------------------------------------------------------------------------------------


def _decimal_o_error(v: Any) -> tuple[Decimal | None, bool]:
    """(valor, inválido). None = ausente (desconocido), no inválido. Un valor presente que no sea un importe finito y no negativo
    es INVÁLIDO: no se sustituye por None ni por cero."""
    if v is None:
        return None, False
    if isinstance(v, bool) or not isinstance(v, (str, int, float, Decimal)):
        return None, True
    try:
        d = Decimal(str(v))
    except InvalidOperation:
        return None, True
    if not d.is_finite() or d < 0 or abs(d.as_tuple().exponent) > _EXPONENTE_MAX:
        return None, True
    return d, False


def _costo(campo: str, bruto: Any, motivos: list[str], avisos: list[str], meta: dict) -> Decimal | None:
    """Redondeo acordado (ROUND_HALF_UP a 8 decimales, como P2). Si cambia el valor, el original EXACTO va en los metadatos;
    si no cabe ahí, el esquema lo rechaza (incompatible). Nunca se trunca ni se cambia por cero."""
    d, invalido = _decimal_o_error(bruto)
    if invalido:
        motivos.append(f"{campo}:valor_invalido")
        return None
    if d is None:
        return None
    if d > _COSTO_MAX:
        motivos.append(f"{campo}:fuera_de_rango")
        return None
    r = d.quantize(DECIMALES_COSTO, ROUND_HALF_UP)
    if r != d:
        avisos.append("costo_redondeado_a_8_decimales_half_up")
        meta[campo.replace("_usd", "") + "_original_usd"] = format(d, "f")
    return r


def _estado_p2(i: Intento, res: dict | None) -> tuple[str, str | None]:
    """(estado de P2, estado local original si hubo que normalizarlo). Pendiente → `resultado_desconocido`."""
    if res is None:
        return ESTADO_RESERVA, None
    if i.estado == "exitoso":
        return "ok", None
    original = res.get("estado")
    if isinstance(original, str) and _CODIGO.match(original) and len(original) <= 40 and original != ESTADO_RESERVA:
        return original, None
    return {"cancelado": "error_cancelado", "desconocido": "error_desconocido"}.get(i.estado, "error"), original


def _metadatos(i: Intento, reserva: dict, res: dict | None, historico: bool, estado_original: Any, origen: str) -> dict:
    d = {**reserva, **(res or {})}
    if res is None:
        confirmada = False  # reserva pendiente: la petición HTTP NO está confirmada
    elif i.estado == "exitoso":
        confirmada = True
    else:
        confirmada = None  # fallo/cancelación/desconocido: puede o no haber salido
    brutos = {
        "formato_registro": "historico" if historico else "reserva_resultado",
        "estado_local": "reserva_pendiente" if res is None else i.estado,
        "estado_terminal": i.estado if res is not None else None,
        "peticion_http_confirmada": confirmada, "rol": d.get("rol"), "evidencia_id": d.get("evidencia_id"),
        "solicitud_id": d.get("request_id"), "intento_llamada": d.get("intento_llamada"),
        "reintento_tecnico": d.get("reintento_tecnico"), "misma_imagen_ya_analizada": d.get("misma_imagen_ya_analizada"),
        "razonamiento_solicitado": d.get("razonamiento_solicitado"), "prompt_version": d.get("prompt_version"),
        "generation_id": d.get("generation_id"), "http_status": d.get("http_status"),
        "modelo_devuelto": d.get("modelo_devuelto"), "proveedor_inferencia": d.get("proveedor_inferencia"),
        "tokens_total": d.get("tokens_total"), "origen_costo": origen,
        "tarifas_fuente": d.get("tarifas_fuente"), "tarifas_version": d.get("tarifas_version"), "estado_original": estado_original,
    }
    # Sin limpiar, recortar ni convertir: un valor presente se pasa tal cual y lo juzga el esquema de P2.
    return {k: brutos[k] for k in METADATOS_PERMITIDOS if brutos.get(k) is not None}


def _errores(exc: ValidationError) -> list[str]:
    """«campo:causa» sin el valor recibido (puede ser largo, inválido o sensible). Las uniones de tipos de los metadatos generan
    un error por rama: se deja uno por campo, prefiriendo la causa que no sea un simple «tipo incorrecto»."""
    por_campo: dict[str, list[str]] = {}
    for e in exc.errors(include_input=False, include_url=False, include_context=False):
        loc = [str(x) for x in e["loc"]]
        campo = ".".join(loc[:2] if loc and loc[0] == "metadatos" else loc[:1]) or "evento"
        por_campo.setdefault(campo, []).append(e["type"])
    return [f"{c}:{next((t for t in tipos if not t.endswith('_type')), tipos[0])}" for c, tipos in por_campo.items()]


def _nulos(evento: dict) -> list[str]:
    """Solo diagnóstico: en qué campos de texto hay NUL (el validador de P2 no dice cuál)."""
    campos = [k for k, v in evento.items() if isinstance(v, str) and "\x00" in v]
    return campos + [f"metadatos.{k}" for k, v in (evento.get("metadatos") or {}).items() if isinstance(v, str) and "\x00" in v]


def validar_evento(evento: dict) -> list[str]:
    """ÚNICA validación del evento: lo valida con el esquema de referencia de P2 (el real si está integrado; si no, la réplica
    contrastada con `664b6a2`) en modo ESTRICTO (sin coerciones: un texto no se convierte en número). Devuelve los problemas
    (`campo:causa`); vacío = P2 lo aceptaría. También rechaza lo que P2 normalizaría y alteraría (p. ej. espacios en los extremos
    de un identificador)."""
    try:
        modelo = EventoConsumoIA.model_validate(evento, strict=True)
    except ValidationError as exc:
        errores = _errores(exc)
        if any(e.startswith("evento:") for e in errores):
            errores = [e for e in errores if not e.startswith("evento:")] + [f"{c}:caracter_nulo" for c in _nulos(evento)] or errores
        return errores
    alterados = [k for k, v in evento.items() if isinstance(v, str) and getattr(modelo, k) != v]
    alterados += [f"metadatos.{k}" for k, v in (evento.get("metadatos") or {}).items() if isinstance(v, str) and modelo.metadatos[k] != v]
    return [f"{c}:se_alteraria_al_normalizar" for c in alterados]


def transformar(i: Intento, *, reserva: dict, res: dict | None, intento_id: str | None = None, historico: bool = False) -> Transformacion:
    iid = intento_id or i.intento_id
    if i.cotizacion_id.startswith("COT-LAB-"):
        return Transformacion(iid, "omitido", motivos=["experimento_de_laboratorio"])
    if not _COTIZACION_P2.match(i.cotizacion_id):
        return Transformacion(iid, "omitido", motivos=["cotizacion_no_vinculable_en_p2"])
    d = {**reserva, **(res or {})}
    motivos: list[str] = []
    avisos: list[str] = []
    meta_costos: dict = {}
    try:
        fecha = datetime.fromisoformat(d["fecha_utc"]) if isinstance(d.get("fecha_utc"), str) else None
    except ValueError:
        fecha = None
    if fecha is None:
        motivos.append("fecha:invalida")
    elif fecha.tzinfo is None:
        motivos.append("fecha:sin_zona_horaria")
        fecha = None
    estado, original = _estado_p2(i, res)
    rep = _costo("costo_reportado_usd", res.get("costo_reportado_usd") if res else None, motivos, avisos, meta_costos)
    est = _costo("costo_estimado_usd", res.get("costo_estimado_usd") if res else None, motivos, avisos, meta_costos)
    origen = "reportado" if rep is not None else "estimado" if est is not None else "desconocido"
    meta = _metadatos(i, reserva, res, historico, original, origen)
    meta.update(meta_costos)
    leido = res or {}
    evento = {
        "request_id": iid, "cotizacion_id": i.cotizacion_id, "empresa_id": "demo",
        "proveedor": d.get("proveedor_api") or "openrouter", "modelo": d.get("modelo_solicitado"),
        "tokens_entrada": leido.get("tokens_entrada"), "tokens_salida": leido.get("tokens_salida"),
        "tokens_razonamiento": leido.get("tokens_razonamiento"),
        "imagenes": leido["imagenes"] if res is not None and "imagenes" in leido else 0,
        "costo_estimado_usd": est, "costo_reportado_usd": rep, "version_tarifa": d.get("tarifas_version"),
        "latencia_ms": leido.get("latencia_ms"), "estado": estado, "simulado": False,
        "fecha": fecha.astimezone(timezone.utc) if fecha is not None else None, "grupo_id": d.get("grupo_id"),
        "metadatos": meta or None,
    }
    if fecha is None:  # ya se informó; el esquema no puede validar un evento sin fecha
        return Transformacion(iid, "incompatible", motivos=motivos)
    # Un solo juez: el esquema de referencia de P2 (tipos, rangos, longitudes, patrones, NUL, NaN/Infinity, ≤ 30 metadatos…).
    motivos += [m for m in validar_evento(evento) if m not in motivos]
    if motivos:
        return Transformacion(iid, "incompatible", motivos=motivos)
    return Transformacion(iid, "exportable", evento, avisos=avisos)


def transformar_libro(libro: Libro) -> list[Transformacion]:
    """Un evento por intento (reserva + resultado = uno). Históricos con ids deterministas sobre el libro completo."""
    ids = ids_historicos(libro)
    salida = []
    for i in intentos_desde_libro(libro):
        if i.intento_id.startswith("legado-"):
            n = int(i.intento_id.removeprefix("legado-"))
            linea = libro.legado[n - 1]
            salida.append(transformar(i, reserva=linea, res=linea, intento_id=ids[n], historico=True))
        else:
            salida.append(transformar(i, reserva=libro.reservas[i.intento_id], res=libro.resultados.get(i.intento_id)))
    return salida


@dataclass
class ResumenExportacion:
    enviados: int = 0
    omitidos: int = 0
    incompatibles: int = 0
    detalle: list[Transformacion] = field(default_factory=list)


def exportar(libro: Libro, destino: DestinoCT006) -> ResumenExportacion:
    """Transforma y valida TODO el libro y solo después entrega lo exportable (idempotente en P2 por `request_id`). Un evento
    incompatible jamás llega al destino; los motivos quedan en `detalle`. No modifica el libro, no llama a ningún proveedor,
    no lo usa ningún endpoint ni se ejecuta solo."""
    r = ResumenExportacion()
    pendientes = []
    for t in transformar_libro(libro):
        r.detalle.append(t)
        if t.estado == "omitido":
            r.omitidos += 1
        elif t.estado == "incompatible":
            r.incompatibles += 1
        elif (problemas := validar_evento(t.evento)):  # defensa: revalida justo antes de entregar
            t.estado, t.motivos = "incompatible", problemas
            r.incompatibles += 1
        else:
            pendientes.append(t)
    for t in pendientes:
        destino.registrar(t.evento)
        r.enviados += 1
    return r
