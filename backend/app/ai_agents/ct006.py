"""Adaptador PRELIMINAR del registro local de consumo al contrato CT-006 de P2 (`EventoConsumoIA`).

Solo TRANSFORMA y define una interfaz de integración; no sincroniza con PostgreSQL, no importa SQLAlchemy ni nada de P2
(el servicio de P2 `app.services.consumo_ia.registrar_consumo_ia(db, evento)` es síncrono y necesita una sesión: lo
enlazará quien integre, ver `DestinoCT006`).

Contrato de P2 revisado: `origin/feature/p2-consumo-ia` @ 7c111e2 (`schemas/contrato.py:272-287`, `models/consumo.py`,
`services/consumo_ia.py`). No se modifica. Campos de `EventoConsumoIA` (extra="forbid"): ver `CAMPOS_CT006`.

Resultado por intento (`Transformacion.estado`):
- `exportable`: el evento cabe sin pérdidas.
- `exportable_con_perdidas`: cabe, pero se pierden datos nuestros que CT-006 no tiene (listados en `perdidas`) y/o el origen
  del costo viaja en `version_tarifa` (uso provisional, pendiente de acordar con P2).
- `incompatible`: no se puede representar fielmente (motivos explícitos; no se inventa nada).
- `omitido`: no corresponde exportarlo (experimento de laboratorio, cotización no vinculable, reserva sin resultado).
"""

import hashlib
import json
import re
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Protocol

from app.ai_agents.consumo import Libro
from app.ai_agents.estadisticas import Intento, intentos_desde_libro

CAMPOS_CT006 = frozenset({
    "request_id", "cotizacion_id", "empresa_id", "proveedor", "modelo", "tokens_entrada", "tokens_salida",
    "tokens_razonamiento", "imagenes", "costo_estimado_usd", "version_tarifa", "latencia_ms", "estado", "simulado", "fecha"})
# Código de cotización de P2: «COT-» + 26 caracteres (`docs/plan-p2-datos-backend.md`). Otros ids (p. ej. COT-LAB-001)
# no existen en PostgreSQL y NO se crean artificialmente.
_COTIZACION_P2 = re.compile(r"^COT-[A-Z0-9]{26}$")
_CODIGO = re.compile(r"^[a-z_]+$")  # `Codigo` de P2 para `estado`
_MAX_DECIMALES_P2 = 8  # Numeric(14, 8) en `consumo_ia.costo_estimado_usd`

# Datos de nuestro registro que CT-006 no puede guardar (se informan cuando el evento los tiene).
CAMPOS_SIN_DESTINO = ("evidencia_id", "grupo_id", "rol", "reintento_tecnico", "intento_llamada", "estado_terminal",
                      "generation_id", "modelo_devuelto", "proveedor_inferencia", "tokens_total", "http_status", "prompt_version",
                      "razonamiento_solicitado", "misma_imagen_ya_analizada")


class DestinoCT006(Protocol):
    """Interfaz de integración: quien enlace P2 implementará esto con una `Session` y `registrar_consumo_ia`."""

    def registrar(self, evento: dict) -> None: ...


@dataclass
class Transformacion:
    intento_id: str
    estado: str  # exportable | exportable_con_perdidas | incompatible | omitido
    evento: dict | None = None  # kwargs de EventoConsumoIA (solo si exportable*)
    motivos: list[str] = field(default_factory=list)  # por qué es incompatible u omitido, o avisos
    perdidas: list[str] = field(default_factory=list)  # campos nuestros sin destino en CT-006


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


def transformar(i: Intento, *, intento_id: str | None = None, extra: dict | None = None) -> Transformacion:
    iid = intento_id or i.intento_id
    extra = extra or {}
    if i.estado == "pendiente":
        # Una reserva sin resultado NO es una llamada HTTP confirmada y CT-006 no tiene estado «pendiente».
        return Transformacion(iid, "omitido", motivos=["reserva_pendiente_sin_resultado"])
    if i.cotizacion_id.startswith("COT-LAB-"):
        return Transformacion(iid, "omitido", motivos=["experimento_de_laboratorio"])
    if not _COTIZACION_P2.match(i.cotizacion_id):
        return Transformacion(iid, "omitido", motivos=["cotizacion_no_vinculable_en_p2"])
    if i.fecha is None:
        return Transformacion(iid, "incompatible", motivos=["fecha_invalida"])

    motivos: list[str] = []
    estado_p2 = "ok" if i.estado == "exitoso" else str(extra.get("estado") or "error")
    if not _CODIGO.match(estado_p2):
        motivos.append("estado_fuera_del_patron_de_p2")

    costo, version = None, None
    if i.costo_reportado is not None:
        costo, version = i.costo_reportado, "reportado:openrouter"
    elif i.costo_estimado is not None:
        costo = i.costo_estimado
        version = f"{extra.get('tarifas_fuente') or 'estimado'}@{extra.get('tarifas_version') or 'sin_version'}"
    if costo is not None and costo.as_tuple().exponent < -_MAX_DECIMALES_P2 and costo != costo.quantize(Decimal(1).scaleb(-_MAX_DECIMALES_P2)):
        motivos.append("precision_decimal_mayor_a_8_decimales")
    if motivos:
        return Transformacion(iid, "incompatible", motivos=motivos)

    evento = {
        "request_id": iid, "cotizacion_id": i.cotizacion_id, "empresa_id": "demo", "proveedor": "openrouter",
        "modelo": i.modelo, "tokens_entrada": i.tokens_entrada, "tokens_salida": i.tokens_salida,
        "tokens_razonamiento": i.tokens_razonamiento, "imagenes": int(extra.get("imagenes") or 0),
        "costo_estimado_usd": costo, "version_tarifa": version, "latencia_ms": i.latencia_ms, "estado": estado_p2,
        "simulado": False, "fecha": i.fecha,
    }
    perdidas = [c for c in CAMPOS_SIN_DESTINO if extra.get(c) not in (None, False, "")]
    avisos = []
    if i.costo_reportado is not None:
        avisos.append("costo_reportado_en_costo_estimado_usd_con_origen_en_version_tarifa")
    if i.estado in ("desconocido", "cancelado"):
        avisos.append("estado_terminal_solo_distinguible_por_el_texto_de_estado")
    return Transformacion(iid, "exportable_con_perdidas" if perdidas or avisos else "exportable", evento, avisos, perdidas)


def transformar_libro(libro: Libro) -> list[Transformacion]:
    """Un resultado por intento (reserva + resultado = uno). Las líneas heredadas reciben ids deterministas."""
    intentos = intentos_desde_libro(libro)
    ids = ids_historicos(libro)  # siempre sobre el libro completo (estable ante filtros y nuevos registros)
    salida = []
    for i in intentos:
        if i.intento_id.startswith("legado-"):
            n = int(i.intento_id.removeprefix("legado-"))
            linea = libro.legado[n - 1]
            salida.append(transformar(i, intento_id=ids[n], extra=_extra(linea, linea)))
        else:
            res = libro.resultados.get(i.intento_id)
            salida.append(transformar(i, extra=_extra(libro.reservas[i.intento_id], res)))
    return salida


def _extra(ident: dict, res: dict | None) -> dict:
    d = {**ident, **(res or {})}
    return {k: d.get(k) for k in (*CAMPOS_SIN_DESTINO, "estado", "imagenes", "tarifas_fuente", "tarifas_version")}


@dataclass
class ResumenExportacion:
    enviados: int = 0
    omitidos: int = 0
    incompatibles: int = 0
    con_perdidas: int = 0
    detalle: list[Transformacion] = field(default_factory=list)


def exportar(libro: Libro, destino: DestinoCT006, *, permitir_perdidas: bool = False) -> ResumenExportacion:
    """Envía al destino SOLO lo exportable. Con pérdidas solo si `permitir_perdidas` (por defecto no: falta acordar con P2).
    No lo usa ningún endpoint ni se ejecuta solo: es la interfaz para cuando P2 confirme el contrato."""
    r = ResumenExportacion()
    for t in transformar_libro(libro):
        r.detalle.append(t)
        if t.estado == "omitido":
            r.omitidos += 1
        elif t.estado == "incompatible" or (t.estado == "exportable_con_perdidas" and not permitir_perdidas):
            r.incompatibles += t.estado == "incompatible"
            r.con_perdidas += t.estado == "exportable_con_perdidas"
        else:
            destino.registrar(t.evento)
            r.enviados += 1
            r.con_perdidas += t.estado == "exportable_con_perdidas"
    return r
