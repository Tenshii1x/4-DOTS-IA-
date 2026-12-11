"""Estadísticas de consumo de IA (AI-005): agregación de SOLO LECTURA sobre el libro validado `usage.jsonl`.

Nada de aquí escribe, repara ni crea otro registro; lee con `RegistroUso.leer_libro(bloquear=False)` (la misma validación
estricta de COR-001/COR-002, bajo el cerrojo de escritura: nunca ve una línea a medias). Las llamadas a proveedores no
existen en este módulo.

Modelo: un INTENTO = un `intento_id` (reserva + resultado = uno; la reserva sin resultado es un intento «pendiente»; cada
línea heredada anterior a COR-001 es un intento). Reglas de agregación (documentadas en ARCHITECTURE §13.6):
- Estados: exitoso | fallido | cancelado | desconocido (con resultado) y pendiente (reserva sin resultado: NO demuestra
  que la petición HTTP se enviara). Heredadas: `ok`→exitoso; `error_timeout`→desconocido; otro `error_*`→fallido.
- Costo por intento: el REPORTADO si existe; si no, el ESTIMADO; nunca ambos. Sin ninguno = costo desconocido (≠ 0).
- Tokens: solo los informados. `tokens_salida` ya incluye el razonamiento: el total usa `tokens_total` o entrada+salida,
  nunca suma el razonamiento otra vez.
- Latencia (promedio, mín., máx., p95 por rango más cercano): solo análisis EXITOSOS con latencia conocida.
- Costo medio observado por análisis = Σ costo conocido de exitosos / nº de exitosos con costo conocido (la «muestra»).
- Fecha del intento = la de su reserva (UTC). Periodos: día, semana (lunes UTC), mes, o todo.
"""

import csv
import io
import math
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

from app.ai_agents.consumo import Libro, RegistroUso

PERIODOS = ("dia", "semana", "mes", "todo")
MUESTRA_MINIMA = 5  # por debajo no se proyecta
MUESTRA_PEQUENA = 30  # por debajo se advierte
DECIMALES_MEDIA = Decimal("1e-12")
CAMPOS_CSV = ("periodo", "modelo", "intentos", "analisis_exitosos", "tokens_entrada", "tokens_salida", "tokens_razonamiento",
              "tokens_total", "costo_reportado_usd", "costo_estimado_usd", "intentos_costo_desconocido",
              "latencia_promedio_ms", "latencia_p95_ms")


@dataclass(frozen=True)
class Intento:
    intento_id: str
    cotizacion_id: str
    evidencia_id: str | None
    modelo: str
    modelo_devuelto: str | None
    rol: str
    razonamiento: str
    reintento_tecnico: bool
    revision_misma_imagen: bool
    fecha: datetime | None
    estado: str  # exitoso | fallido | cancelado | desconocido | pendiente
    tokens_entrada: int | None
    tokens_salida: int | None
    tokens_razonamiento: int | None
    tokens_total: int | None
    costo_reportado: Decimal | None
    costo_estimado: Decimal | None
    latencia_ms: int | None

    @property
    def costo_conocido(self) -> Decimal | None:
        """Reportado si existe; si no, estimado. Nunca la suma de ambos."""
        return self.costo_reportado if self.costo_reportado is not None else self.costo_estimado


def _entero(v: Any) -> int | None:
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None


def _decimal(v: Any) -> Decimal | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        d = Decimal(str(v))
    except InvalidOperation:
        return None
    return d if d.is_finite() and d >= 0 else None


def _fecha(v: Any) -> datetime | None:
    try:
        f = datetime.fromisoformat(str(v))
    except ValueError:
        return None
    return f.astimezone(timezone.utc) if f.tzinfo else None


def _estado_heredado(estado: Any) -> str:
    if estado == "ok":
        return "exitoso"
    if estado == "error_cancelado":
        return "cancelado"
    return "desconocido" if estado == "error_timeout" else "fallido"


def _desde_campos(iid: str, ident: dict, res: dict | None, estado: str) -> Intento:
    d = res or {}
    return Intento(
        intento_id=iid, cotizacion_id=ident["cotizacion_id"],
        evidencia_id=ident.get("evidencia_id") if isinstance(ident.get("evidencia_id"), str) else None,
        modelo=str(ident.get("modelo_solicitado") or "desconocido"), modelo_devuelto=d.get("modelo_devuelto"),
        rol=str(ident.get("rol") or "desconocido"),
        razonamiento=str(d.get("razonamiento_solicitado") or ident.get("razonamiento_solicitado") or "no_indicado"),
        reintento_tecnico=ident.get("reintento_tecnico") is True,
        revision_misma_imagen=(d.get("misma_imagen_ya_analizada") or ident.get("misma_imagen_ya_analizada")) is True
        and ident.get("reintento_tecnico") is not True,
        fecha=_fecha(ident.get("fecha_utc")), estado=estado,
        tokens_entrada=_entero(d.get("tokens_entrada")), tokens_salida=_entero(d.get("tokens_salida")),
        tokens_razonamiento=_entero(d.get("tokens_razonamiento")), tokens_total=_entero(d.get("tokens_total")),
        costo_reportado=_decimal(d.get("costo_reportado_usd")), costo_estimado=_decimal(d.get("costo_estimado_usd")),
        latencia_ms=_entero(d.get("latencia_ms")),
    )


def intentos_desde_libro(libro: Libro) -> list[Intento]:
    """Un `Intento` por `intento_id` (reserva + resultado = uno) y uno por línea heredada. Orden estable por fecha."""
    salida = []
    for iid, reserva in libro.reservas.items():
        res = libro.resultados.get(iid)
        salida.append(_desde_campos(iid, reserva, res, res["estado_terminal"] if res else "pendiente"))
    for n, linea in enumerate(libro.legado, 1):
        # La línea heredada es a la vez identidad y resultado. Su id solo es estable en esta lectura.
        salida.append(_desde_campos(f"legado-{n}", linea, linea, _estado_heredado(linea.get("estado"))))
    salida.sort(key=lambda i: (i.fecha or datetime.min.replace(tzinfo=timezone.utc), i.intento_id))
    return salida


# --- filtros y periodos ---------------------------------------------------------------------------------------------


class ParametroInvalido(ValueError):
    pass


def parsear_fecha(valor: str | None, nombre: str) -> date | None:
    if valor in (None, ""):
        return None
    try:
        return date.fromisoformat(valor)
    except ValueError:
        raise ParametroInvalido(f"«{nombre}» debe ser una fecha AAAA-MM-DD (UTC).") from None


def filtrar(intentos: list[Intento], desde: date | None = None, hasta: date | None = None, modelo: str | None = None,
            rol: str | None = None, razonamiento: str | None = None) -> list[Intento]:
    """`hasta` es inclusivo (día UTC completo). Con intervalo, los intentos sin fecha válida quedan fuera."""
    if desde and hasta and desde > hasta:
        raise ParametroInvalido("«desde» no puede ser posterior a «hasta».")
    ini = datetime.combine(desde, datetime.min.time(), timezone.utc) if desde else None
    fin = datetime.combine(hasta + timedelta(days=1), datetime.min.time(), timezone.utc) if hasta else None
    salida = []
    for i in intentos:
        if (ini or fin) and i.fecha is None:
            continue
        if (ini and i.fecha < ini) or (fin and i.fecha >= fin):
            continue
        if (modelo and i.modelo != modelo) or (rol and i.rol != rol) or (razonamiento and i.razonamiento != razonamiento):
            continue
        salida.append(i)
    return salida


def clave_periodo(f: datetime | None, periodo: str) -> str:
    if periodo not in PERIODOS:
        raise ParametroInvalido("«periodo» debe ser dia, semana, mes o todo.")
    if periodo == "todo":
        return "todo"
    if f is None:
        return "sin_fecha"
    if periodo == "dia":
        return f.date().isoformat()
    if periodo == "semana":
        return (f.date() - timedelta(days=f.weekday())).isoformat()  # lunes UTC
    return f"{f.year:04d}-{f.month:02d}"


# --- agregación -----------------------------------------------------------------------------------------------------


def p95(valores: list[int]) -> int | None:
    """Percentil 95 por rango más cercano (con una sola muestra es esa muestra)."""
    if not valores:
        return None
    ordenados = sorted(valores)
    return ordenados[max(1, math.ceil(0.95 * len(ordenados))) - 1]


def _txt(d: Decimal) -> str:
    return format(d, "f")


def agregar(intentos: list[Intento]) -> dict:
    n = lambda est: sum(1 for i in intentos if i.estado == est)  # noqa: E731
    exitosos = [i for i in intentos if i.estado == "exitoso"]
    con_costo = [i for i in exitosos if i.costo_conocido is not None]
    reportado = sum((i.costo_reportado for i in intentos if i.costo_reportado is not None), Decimal(0))
    estimado = sum((i.costo_estimado for i in intentos if i.costo_reportado is None and i.costo_estimado is not None), Decimal(0))
    lat = [i.latencia_ms for i in exitosos if i.latencia_ms is not None]

    def suma(campo: str) -> int:
        return sum(getattr(i, campo) for i in intentos if getattr(i, campo) is not None)

    def total(i: Intento) -> int | None:
        if i.tokens_total is not None:
            return i.tokens_total
        return i.tokens_entrada + i.tokens_salida if i.tokens_entrada is not None and i.tokens_salida is not None else None

    fotos = {(i.cotizacion_id, i.evidencia_id) for i in intentos if i.evidencia_id}
    cotizaciones = {i.cotizacion_id for i in intentos}
    media = (sum((i.costo_conocido for i in con_costo), Decimal(0)) / len(con_costo)).quantize(DECIMALES_MEDIA) if con_costo else None
    return {
        "intentos_reservados": len(intentos),
        "analisis_exitosos": n("exitoso"), "intentos_fallidos": n("fallido"), "cancelaciones": n("cancelado"),
        "resultados_desconocidos": n("desconocido"),
        "reservas_pendientes": n("pendiente"),  # sin resultado: no prueba que la petición HTTP saliera
        "reintentos_tecnicos": sum(1 for i in intentos if i.reintento_tecnico),
        "tokens": {"entrada": suma("tokens_entrada"), "salida": suma("tokens_salida"),
                   "razonamiento_incluido_en_salida": suma("tokens_razonamiento"),
                   "total": sum(t for t in map(total, intentos) if t is not None),
                   "intentos_sin_tokens": sum(1 for i in intentos if total(i) is None)},
        "costo": {"reportado_usd": _txt(reportado), "estimado_usd": _txt(estimado),
                  "conocido_usd": _txt(reportado + estimado),
                  "intentos_con_costo_desconocido": sum(1 for i in intentos if i.costo_conocido is None),
                  "costo_completo": all(i.costo_conocido is not None for i in intentos)},
        "latencia_ms": {"muestra": len(lat), "promedio": round(sum(lat) / len(lat)) if lat else None,
                        "minima": min(lat) if lat else None, "maxima": max(lat) if lat else None, "p95": p95(lat)},
        "costo_medio_por_analisis_usd": _txt(media) if media is not None else None,
        "muestra_costo": len(con_costo),
        "exitosos_con_costo_reportado": sum(1 for i in exitosos if i.costo_reportado is not None),
        "exitosos_con_costo_estimado": sum(1 for i in exitosos if i.costo_reportado is None and i.costo_estimado is not None),
        "exitosos_sin_costo": len(exitosos) - len(con_costo),
        "cotizaciones_analizadas": len(cotizaciones),
        "cotizaciones_de_laboratorio": sum(1 for c in cotizaciones if c.startswith("COT-LAB-")),
        "fotografias_identificables": len(fotos),
        "intentos_sin_evidencia_id": sum(1 for i in intentos if not i.evidencia_id),
        "revisiones_de_fotografia": sum(1 for i in intentos if i.revision_misma_imagen),
    }


def _grupos(intentos: list[Intento], clave) -> dict[str, dict]:
    g: dict[str, list[Intento]] = defaultdict(list)
    for i in intentos:
        g[clave(i)].append(i)
    return {k: agregar(v) for k, v in sorted(g.items())}


def estadisticas(registro: RegistroUso, *, desde: date | None = None, hasta: date | None = None, periodo: str = "dia",
                 modelo: str | None = None, rol: str | None = None, razonamiento: str | None = None) -> dict:
    """Lee el libro (ErrorRegistro si es inconsistente) y agrega. Solo lectura."""
    clave_periodo(None, periodo)  # valida el periodo
    todos = intentos_desde_libro(registro.leer_libro(bloquear=False))
    sel = filtrar(todos, desde, hasta, modelo, rol, razonamiento)
    return {
        "tipo": "historico",  # consumo observado, no una proyección
        "filtros": {"desde": desde.isoformat() if desde else None, "hasta": hasta.isoformat() if hasta else None,
                    "periodo": periodo, "modelo": modelo, "rol": rol, "razonamiento": razonamiento},
        "resumen": agregar(sel),
        "por_modelo": _grupos(sel, lambda i: i.modelo),
        "por_rol": _grupos(sel, lambda i: i.rol),
        "por_razonamiento": _grupos(sel, lambda i: i.razonamiento),
        "por_periodo": _grupos(sel, lambda i: clave_periodo(i.fecha, periodo)),
        "no_disponible": ["clientes_unicos", "cotizaciones_emitidas"],  # viven en P2 (casos), no en este registro
    }


# --- proyección hipotética -------------------------------------------------------------------------------------------


def proyectar(registro: RegistroUso, *, cotizaciones: int, fotos_por_cotizacion: Decimal, modelo: str, revision_pct: Decimal,
              modelo_revision: str | None, desde: date | None = None, hasta: date | None = None,
              razonamiento: str | None = None) -> dict:
    """Proyección HIPOTÉTICA y deliberadamente simple. No llama a ningún proveedor.

    Supuesto: UNA llamada principal por fotografía + `revision_pct` % de fotografías con una llamada de revisión. No incluye
    reintentos técnicos ni llamadas fallidas facturadas (se avisa si el historial los tiene).
    llamada_principal = costo medio observado por llamada EXITOSA del modelo principal (solo las de costo conocido);
    revisión = costo medio observado del modelo de revisión × pct/100 (puede ser el mismo modelo);
    por fotografía = principal + revisión; por cotización = fotos × por fotografía; total = cotizaciones × por cotización;
    adicional = cotizaciones × fotos × revisión.
    """
    if not (1 <= cotizaciones <= 1_000_000):
        raise ParametroInvalido("«cotizaciones» debe estar entre 1 y 1 000 000.")
    if not (Decimal("0.1") <= fotos_por_cotizacion <= 50):
        raise ParametroInvalido("«fotos_por_cotizacion» debe estar entre 0,1 y 50.")
    if not (0 <= revision_pct <= 100):
        raise ParametroInvalido("«revision_pct» debe estar entre 0 y 100.")
    if revision_pct > 0 and not modelo_revision:
        raise ParametroInvalido("Con revisiones hay que indicar «modelo_revision».")
    sel = filtrar(intentos_desde_libro(registro.leer_libro(bloquear=False)), desde, hasta, None, None, razonamiento)
    usados = list(dict.fromkeys([modelo] + ([modelo_revision] if revision_pct > 0 else [])))
    modelos, muestras, medias, avisos, insuficientes = {}, {}, {}, [], []
    for m in usados:
        propios = [i for i in sel if i.modelo == m]
        a = agregar(propios)
        exitosos = a["analisis_exitosos"]
        modelos[m] = {
            "analisis_exitosos": exitosos, "exitosos_con_costo_conocido": a["muestra_costo"],
            "exitosos_con_costo_desconocido": a["exitosos_sin_costo"],
            "cobertura_costos_pct": round(100 * a["muestra_costo"] / exitosos, 1) if exitosos else None,
            "costos_reportados": a["exitosos_con_costo_reportado"], "costos_estimados": a["exitosos_con_costo_estimado"],
            "costo_medio_por_llamada_exitosa_usd": a["costo_medio_por_analisis_usd"],
            "reintentos_tecnicos_en_historial": a["reintentos_tecnicos"],
            "llamadas_no_exitosas_en_historial": a["intentos_fallidos"] + a["cancelaciones"] + a["resultados_desconocidos"],
        }
        muestras[m], medias[m] = a["muestra_costo"], a["costo_medio_por_analisis_usd"]
        if a["muestra_costo"] < MUESTRA_MINIMA:
            insuficientes.append(m)
            continue
        if a["muestra_costo"] < MUESTRA_PEQUENA:
            avisos.append(f"Muestra pequeña para {m} ({a['muestra_costo']} análisis con costo conocido; se recomiendan ≥ {MUESTRA_PEQUENA}): la proyección es orientativa.")
        if modelos[m]["exitosos_con_costo_desconocido"]:
            avisos.append(f"Cobertura de costos incompleta para {m} ({modelos[m]['cobertura_costos_pct']} %): "
                          f"el promedio excluye {modelos[m]['exitosos_con_costo_desconocido']} análisis exitosos sin costo.")
        if modelos[m]["costos_estimados"]:
            avisos.append(f"{modelos[m]['costos_estimados']} de los costos de {m} son estimados (no reportados por el proveedor).")
        if modelos[m]["reintentos_tecnicos_en_historial"] or modelos[m]["llamadas_no_exitosas_en_historial"]:
            avisos.append(f"El historial de {m} tiene {modelos[m]['reintentos_tecnicos_en_historial']} reintentos técnicos y "
                          f"{modelos[m]['llamadas_no_exitosas_en_historial']} llamadas no exitosas que podrían haberse facturado; "
                          "la proyección no los incluye.")
    base = {"tipo": "proyeccion_hipotetica", "entradas": {
        "cotizaciones": cotizaciones, "fotos_por_cotizacion": str(fotos_por_cotizacion), "modelo": modelo,
        "revision_pct": str(revision_pct), "modelo_revision": modelo_revision if revision_pct > 0 else None},
        "supuesto": "Una llamada principal por fotografía más el porcentaje de revisiones indicado. No incluye reintentos "
                    "técnicos ni llamadas fallidas facturadas.",
        "modelos": modelos, "muestras": muestras, "costo_medio_por_analisis_usd": medias,
        "aviso": "Proyección hipotética con costos medios observados; no es consumo real ni una tarifa."}
    if insuficientes:
        return {**base, "disponible": False, "avisos": [
            f"Datos insuficientes para {m}: {muestras[m]} análisis exitosos con costo conocido (mínimo {MUESTRA_MINIMA}). "
            "No se proyecta." for m in insuficientes]}
    llamada = Decimal(medias[modelo])
    rev = Decimal(medias[modelo_revision]) * revision_pct / 100 if revision_pct > 0 else Decimal(0)
    fotos_total = fotos_por_cotizacion * cotizaciones
    return {**base, "disponible": True, "avisos": avisos, "proyeccion": {
        "costo_promedio_por_llamada_exitosa_usd": _txt(llamada),  # observado, del modelo principal
        "costo_por_fotografia_usd": _txt(llamada + rev), "costo_principal_por_fotografia_usd": _txt(llamada),
        "costo_revision_por_fotografia_usd": _txt(rev),
        "costo_por_cotizacion_usd": _txt(fotos_por_cotizacion * (llamada + rev)),
        "costo_total_usd": _txt(fotos_total * (llamada + rev)),
        "costo_adicional_revisiones_usd": _txt(fotos_total * rev)}}


# --- CSV ------------------------------------------------------------------------------------------------------------


_FORMULA = ("=", "+", "-", "@")
_CATEGORIAS_PREFIJO = frozenset({"Zs", "Zl", "Zp", "Cc", "Cf"})  # separadores, control y formato (incl. invisibles)


def _es_prefijo_ignorable(c: str) -> bool:
    """Carácter que una hoja de cálculo puede ignorar o no mostrar delante de una fórmula. Se decide con las propiedades
    Unicode (no con una lista manual), así que cubre también variantes futuras de la misma familia."""
    return c.isspace() or unicodedata.category(c) in _CATEGORIAS_PREFIJO


def _seguro(v: Any) -> Any:
    """Neutraliza fórmulas en TEXTO no confiable (CSV injection): salta los prefijos ignorables y, si el primer carácter
    significativo es = + - @, antepone `'` al texto ORIGINAL completo (no se recorta ni se altera para detectar). También
    protege el inicio por tabulación o retorno de carro. Solo actúa sobre cadenas: los números no se tocan."""
    if not isinstance(v, str) or not v:
        return v
    if v[0] in "\t\r":
        return "'" + v
    for c in v:
        if _es_prefijo_ignorable(c):
            continue
        return "'" + v if c in _FORMULA else v
    return v


def csv_agregado(registro: RegistroUso, **filtros) -> str:
    """Una fila por (periodo, modelo). Solo agregados: sin fotos, prompts, respuestas, credenciales ni identificadores."""
    periodo = filtros.get("periodo", "dia")
    clave_periodo(None, periodo)
    f = {k: v for k, v in filtros.items() if k != "periodo"}
    sel = filtrar(intentos_desde_libro(registro.leer_libro(bloquear=False)), **f)
    grupos: dict[tuple[str, str], list[Intento]] = defaultdict(list)
    for i in sel:
        grupos[(clave_periodo(i.fecha, periodo), i.modelo)].append(i)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(CAMPOS_CSV)
    for (per, mod), g in sorted(grupos.items()):
        a = agregar(g)
        w.writerow([_seguro(per), _seguro(mod)] + list((
            a["intentos_reservados"], a["analisis_exitosos"], a["tokens"]["entrada"], a["tokens"]["salida"],
            a["tokens"]["razonamiento_incluido_en_salida"], a["tokens"]["total"], a["costo"]["reportado_usd"],
            a["costo"]["estimado_usd"], a["costo"]["intentos_con_costo_desconocido"], a["latencia_ms"]["promedio"] if a["latencia_ms"]["promedio"] is not None else "",
            a["latencia_ms"]["p95"] if a["latencia_ms"]["p95"] is not None else "")))
    return buf.getvalue()
