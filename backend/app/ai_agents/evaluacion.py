"""Evaluación reproducible del reconocimiento (AI-006): compara un resultado con una referencia. Sin dependencias nuevas.

Qué se puede afirmar depende de TRES ejes que nunca se mezclan:
- PROCEDENCIA del resultado, que se DEDUCE de sus metadatos (`meta`), nunca del argumento del llamador: `simulado` (Mock: valida el
  mecanismo, NO mide ningún modelo) | `real` (respuesta de un proveedor) | `desconocido` (metadatos ausentes, inválidos o
  incoherentes). El `origen` que pase el llamador es solo una DECLARACIÓN: si contradice los metadatos se rechaza
  (`ProcedenciaContradictoria`) y declarar «real» no basta para que cuente como real.
  LÍMITE: son metadatos locales de un archivo JSON; quien edite el archivo puede falsificarlos. Esto evita errores y atajos
  accidentales, NO es una certificación independiente de autenticidad.
- `nivel` de la referencia: `ilustrativa` (inventario que alguien anotó mirando la foto, sin verificación independiente: p. ej. los
  de P4, cuyos datos son «estimado») | `verificada` (revisada y firmada por una persona: `verificada_por` y `fecha`).
- Solo con procedencia `real` (deducida) Y nivel `verificada` se calculan precisión, recall y exactitud de conteo. En cualquier otro caso se
  devuelve la comparación (qué coincide, qué falta, qué sobra) SIN métricas y con la razón. Nunca se presenta un resultado
  simulado como precisión real.

Formato de referencia (JSON):
{"id": "...", "nivel": "ilustrativa|verificada", "verificada_por": "...", "fuente": "...", "licencia": {"..."},
 "objetos": [{"nombre": "Sofá de tres plazas", "categoria": "sala", "cantidad": 1, "alias": ["sofa 3 plazas"], "ambiguo": false}]}
`ambiguo: true` marca objetos cuya duda está justificada (una incertidumbre sobre ellos cuenta como justificada).
"""

import json
import re
from dataclasses import dataclass, field
from typing import Any

from app.ai_agents.clasificacion import _normal
from app.ai_agents.reconocimiento import analizar_nombre

AVISO_PROCEDENCIA = ("La procedencia se deduce de metadatos locales del resultado; no es una certificación independiente de autenticidad "
                     "(quien edite el archivo puede alterarlos).")
NIVELES = ("ilustrativa", "verificada")
ORIGENES = ("simulado", "real")
_VACIAS = {"de", "del", "la", "el", "los", "las", "con", "en", "un", "una", "y", "para"}
_NUM = {"1": "una", "2": "dos", "3": "tres", "4": "cuatro", "5": "cinco", "6": "seis"}
_NUMEROS = frozenset({"una", "dos", "tres", "cuatro", "cinco", "seis"})
_SINONIMOS = {"refrigeradora": "refrigerador", "nevera": "refrigerador", "heladera": "refrigerador", "refri": "refrigerador",
              "televisor": "television", "televisión": "television", "tv": "television", "pantalla": "television",
              "estufa": "cocina", "sillon": "sofa", "couch": "sofa", "valija": "maleta", "cpu": "torre", "cesto": "cesta",
              "canasta": "cesta", "cesta": "cesta", "closet": "ropero", "armario": "ropero", "plantas": "planta", "mesita": "mesa"}


class ReferenciaInvalida(ValueError):
    pass


class ProcedenciaContradictoria(ValueError):
    """El `origen` declarado contradice los metadatos del resultado."""


def procedencia_de(resultado: dict) -> tuple[str, str]:
    """(`simulado`|`real`|`desconocido`, explicación) a partir de `resultado["meta"]` (la respuesta del agente/laboratorio).

    Real exige evidencia positiva y coherente: `simulado` es exactamente False, proveedor `openrouter`, un modelo, un request_id
    y ningún escenario Mock. Cualquier otra combinación es `desconocido`; `simulado=True` es siempre `simulado`.
    """
    meta = resultado.get("meta") if isinstance(resultado, dict) else None
    if not isinstance(meta, dict) or type(meta.get("simulado")) is not bool:
        return "desconocido", "El resultado no trae `meta.simulado` (booleano): no se puede saber de dónde viene."
    texto = lambda k: isinstance(meta.get(k), str) and bool(meta[k].strip())  # noqa: E731
    proveedor = str(meta.get("proveedor", "")).strip().lower()
    if meta["simulado"]:
        if proveedor and proveedor != "mock":
            return "desconocido", f"Incoherente: `simulado=true` con proveedor «{proveedor}»."
        return "simulado", "`meta.simulado=true` (Mock)."
    if proveedor != "openrouter" or not texto("modelo") or not texto("request_id"):
        return "desconocido", "`simulado=false` pero sin proveedor `openrouter`, modelo y request_id completos."
    if meta.get("escenario") is not None or str(meta["modelo"]).strip().lower().startswith("mock"):
        return "desconocido", "Incoherente: `simulado=false` con escenario o modelo del Mock."
    return "real", "`meta.simulado=false`, proveedor openrouter, modelo y request_id presentes (metadatos locales, no certificados)."


def clave(nombre: str) -> str:
    """Clave canónica de un nombre: sin tildes, números a palabras, sin artículos, singular y con sinónimos comunes."""
    palabras = []
    for w in re.sub(r"\s+", " ", _normal(nombre)).split():
        w = _NUM.get(w, w)
        if w in _VACIAS:
            continue
        w = _SINONIMOS.get(w, w)
        if w in _NUMEROS or w.isdigit():
            palabras.append(w)
            continue
        if len(w) > 4 and w.endswith("ces"):
            w = w[:-3] + "z"
        elif len(w) > 4 and w.endswith(("ores", "ones")):
            w = w[:-2]
        elif len(w) > 3 and w.endswith("s"):
            w = w[:-1]
        palabras.append(_SINONIMOS.get(w, w))
    return " ".join(sorted(palabras))


def cargar_referencia(datos: dict | str) -> dict:
    ref = json.loads(datos) if isinstance(datos, str) else datos
    if not isinstance(ref, dict) or ref.get("nivel") not in NIVELES or not isinstance(ref.get("objetos"), list) or not ref["objetos"]:
        raise ReferenciaInvalida("La referencia necesita `nivel` (ilustrativa|verificada) y una lista `objetos` no vacía.")
    for o in ref["objetos"]:
        if not isinstance(o, dict) or not isinstance(o.get("nombre"), str) or not isinstance(o.get("cantidad"), int) or o["cantidad"] < 1:
            raise ReferenciaInvalida("Cada objeto de la referencia necesita `nombre` y `cantidad` entera ≥ 1.")
    if ref["nivel"] == "verificada" and not (ref.get("verificada_por") and ref.get("fecha_verificacion")):
        raise ReferenciaInvalida("Una referencia `verificada` exige `verificada_por` y `fecha_verificacion`.")
    return ref


def objetos_de_resultado(resultado: dict) -> list[dict]:
    """Acepta la respuesta del laboratorio/agente (`resultado.objetos`) o directamente `objetos`."""
    cuerpo = resultado.get("resultado", resultado)
    objs = cuerpo.get("objetos")
    if not isinstance(objs, list):
        raise ReferenciaInvalida("El resultado no tiene la lista `objetos`.")
    return objs


def _iguales(a: dict, b: dict) -> bool:
    """¿Es el mismo tipo de objeto? Misma clave canónica (nombre/alias) o misma familia y variante conocidas."""
    claves_ref = {clave(a["nombre"]), *(clave(x) for x in a.get("alias", []))}
    if clave(b["nombre"]) in claves_ref:
        return True
    ia, ib = analizar_nombre(a["nombre"]), analizar_nombre(b["nombre"])
    return ia.familia is not None and ia.familia == ib.familia and ia.variante is not None and ia.variante == ib.variante


@dataclass
class Evaluacion:
    origen: str  # procedencia DEDUCIDA de los metadatos: simulado | real | desconocido
    nivel: str
    origen_declarado: str | None = None
    explicacion_procedencia: str = ""
    coincidencias: list[dict] = field(default_factory=list)
    omitidos: list[dict] = field(default_factory=list)
    adicionales: list[dict] = field(default_factory=list)
    metricas: dict | None = None
    razon_sin_metricas: str | None = None
    incertidumbres: dict = field(default_factory=dict)

    def como_dict(self) -> dict:
        return {"origen": self.origen, "origen_declarado": self.origen_declarado, "explicacion_procedencia": self.explicacion_procedencia,
                "aviso": AVISO_PROCEDENCIA, "nivel_referencia": self.nivel, "coincidencias": self.coincidencias, "omitidos": self.omitidos,
                "adicionales": self.adicionales, "metricas": self.metricas, "razon_sin_metricas": self.razon_sin_metricas,
                "incertidumbres": self.incertidumbres}


def evaluar(resultado: dict, referencia: dict, *, origen: str | None = None, incertidumbres: list[dict] | None = None) -> Evaluacion:
    """Compara `resultado` con `referencia`. `incertidumbres` = `incertidumbres_detalle` de la respuesta (opcional).

    `origen` es opcional y solo DECLARATIVO: la procedencia se deduce de `resultado["meta"]` (`procedencia_de`). Si lo declarado
    contradice los metadatos → `ProcedenciaContradictoria`. Este control vive aquí (no solo en la CLI) para que ningún otro
    llamador pueda saltárselo.
    """
    if origen is not None and origen not in ORIGENES:
        raise ValueError("`origen` debe ser 'simulado' o 'real' (o no indicarse).")
    procedencia, explicacion = procedencia_de(resultado)
    if origen is not None and procedencia != "desconocido" and origen != procedencia:
        raise ProcedenciaContradictoria(f"Se declaró origen «{origen}» pero los metadatos del resultado indican «{procedencia}» ({explicacion})")
    ref = cargar_referencia(referencia)
    detectados = [dict(o) for o in objetos_de_resultado(resultado)]
    usados: set[int] = set()
    ev = Evaluacion(origen=procedencia, nivel=ref["nivel"], origen_declarado=origen, explicacion_procedencia=explicacion)
    for r in ref["objetos"]:
        i = next((k for k, d in enumerate(detectados) if k not in usados and _iguales(r, d)), None)
        if i is None:
            ev.omitidos.append({"nombre": r["nombre"], "cantidad": r["cantidad"]})
            continue
        usados.add(i)
        d = detectados[i]
        cat_ok = None if not (r.get("categoria") and d.get("categoria")) else clave(r["categoria"]) == clave(d["categoria"])
        ev.coincidencias.append({"referencia": r["nombre"], "detectado": d["nombre"], "cantidad_ref": r["cantidad"], "cantidad_det": d["cantidad"],
                                 "cantidad_correcta": r["cantidad"] == d["cantidad"], "categoria_correcta": cat_ok})
    ev.adicionales = [{"nombre": d["nombre"], "cantidad": d["cantidad"]} for k, d in enumerate(detectados) if k not in usados]

    ambiguos = {clave(o["nombre"]) for o in ref["objetos"] if o.get("ambiguo")}
    dudas = incertidumbres or []
    justificadas = [x for x in dudas if clave(x.get("objeto", "")) in ambiguos]
    ev.incertidumbres = {"total": len(dudas), "justificadas": len(justificadas), "sin_justificar": len(dudas) - len(justificadas),
                         "nota": "Una duda es «justificada» si recae sobre un objeto marcado `ambiguo` en la referencia."}

    if procedencia == "simulado":
        ev.razon_sin_metricas = "Resultado SIMULADO (Mock): valida el mecanismo, no mide la precisión de ningún modelo."
    elif procedencia == "desconocido":
        ev.razon_sin_metricas = ("Procedencia DESCONOCIDA: " + explicacion + " Sin evidencia suficiente de que sea real no se calculan métricas "
                                 "de rendimiento (declarar --origen real no basta).")
    elif ref["nivel"] != "verificada":
        ev.razon_sin_metricas = "Referencia ILUSTRATIVA (sin verificación independiente): se informa la comparación, no precisión ni recall."
    else:
        tp = sum(min(c["cantidad_ref"], c["cantidad_det"]) for c in ev.coincidencias)
        n_det = sum(d["cantidad"] for d in detectados)
        n_ref = sum(o["cantidad"] for o in ref["objetos"])
        cats = [c["categoria_correcta"] for c in ev.coincidencias if c["categoria_correcta"] is not None]
        ev.metricas = {
            "precision_unidades": round(tp / n_det, 4) if n_det else None,
            "recall_unidades": round(tp / n_ref, 4),
            "tipos": {"referencia": len(ref["objetos"]), "detectados": len(detectados), "coinciden": len(ev.coincidencias)},
            "exactitud_conteo": round(sum(c["cantidad_correcta"] for c in ev.coincidencias) / len(ev.coincidencias), 4) if ev.coincidencias else None,
            "exactitud_clasificacion": round(sum(cats) / len(cats), 4) if cats else None,
            "unidades": {"referencia": n_ref, "detectadas": n_det, "coincidentes": tp},
        }
    return ev
