"""Integración del catálogo de P2 con el agente: dimensiones, pesos, rangos y origen de cada dato (AI-008).

NO es un segundo catálogo ni repite la lógica de P2: la BÚSQUEDA (pg_trgm) y la FUSIÓN de datos son de `app.services.catalogo`
(`buscar_objeto`, `enriquecer_objeto`, `listar_catalogo`). Aquí solo hay lo que P2 no decide:

1. POLÍTICA DE COINCIDENCIA (`evaluar`). P2 devuelve «la mejor» por similitud y la acepta desde 0,45; para el agente eso no basta:
   - exacta (mismo nombre), sinónimo (alias registrado por P2), aproximada (se acepta con revisión) o RECHAZADA;
   - «Sofá» sin variante es alias de «Sofá 3 plazas» en el catálogo, pero NO se clasifica como de tres plazas mientras existan
     otras variantes (2 plazas, seccionales…): `variante_ambigua`, sin dimensiones ni peso inventados;
   - una aproximación incompatible (otra familia, otra variante explícita, otro contenido, palabras que el catálogo no tiene:
     «Cama de perro» ≠ «Cama individual») se descarta: el objeto queda desconocido, nunca «el más cercano».
2. PROCEDENCIA. Se aplica `enriquecer_objeto` de P2 SOLO a coincidencias aceptadas: no pisa lo que fijó la persona
   (`origen_* = usuario`), la caja sin contenido conserva el peso desconocido, y los datos del catálogo llevan `origen = catalogo`.
3. DISPONIBILIDAD. «El catálogo no tiene coincidencia» (`None`) NO es «el catálogo no está disponible» (`CatalogoNoDisponible`).
   Ante un error de base de datos no se sustituye en silencio por el catálogo ficticio.

El adaptador `AdaptadorCatalogoP2` recibe una sesión de P2 (`db`) o una fábrica de sesiones; no hace commit, no abre
transacciones por su cuenta y no se comparte entre hilos. Pensado para llamarse DESPUÉS de la llamada de IA (que es externa y
lenta): con `fabrica` la sesión se abre, lee todo el lote y se cierra; nunca queda abierta durante la llamada al proveedor.
"""

import re
import threading
import unicodedata
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

from pydantic import Field

from app.ai_agents.evaluacion import _VACIAS, clave
from app.ai_agents.reconocimiento import analizar_nombre
from app.ai_agents.schemas.analisis import Coincidencia, ModeloInterno
from app.ai_agents.schemas.catalogo import ItemCatalogo
from app.ai_agents.schemas.contrato import ObjetoInventario, OrigenDato
from app.ai_agents.tools.base import BackendTools

ACEPTADAS = ("exacta", "sinonimo", "aproximada")
UMBRAL_SINONIMO = 0.9  # P2: un alias registrado puntúa ≈1; por debajo es solo parecido textual
# Adjetivos que no cambian la identidad del objeto: no impiden aceptar una aproximación.
_ADJETIVOS = {"gris", "negro", "blanco", "cafe", "marron", "azul", "rojo", "verde", "beige", "madera", "metal", "nuevo", "viejo", "usado",
              "grande", "chico", "pequeno", "mediano", "bonito", "moderno", "antiguo", "pesado", "ligero", "plegable"}
# Mismas «palabras vacías» que `app.services.texto.PALABRAS_VACIAS` de P2 (copia: este módulo no importa P2 al cargarse; la prueba de PostgreSQL vigila la deriva).
_PALABRAS_VACIAS_P2 = frozenset("a al con de del el en la las lo los o para por un una unas unos y".split())
_RUIDO = re.compile(r"\b(?:cerrad[ao]s?|sellad[ao]s?)\b")
# Cómo puede decir una persona el contenido de una caja → clave de contenido del catálogo (`ropa|libros|cocina|herramientas|varios`).
_CONTENIDOS = (
    ("ropa", r"\b(?:ropa|prendas|vestimenta|zapatos|calzado|textiles?|sabanas|cobijas)\b"),
    ("libros", r"\b(?:libros?|revistas?|cuadernos?|papeles|documentos|libreria)\b"),
    ("cocina", r"\b(?:cocina|utensilios?|trastes?|platos?|vajilla|cubiertos|ollas?|cazuelas?|vasos|tazas)\b"),
    ("herramientas", r"\b(?:herramientas?|tornillos|ferreteria)\b"),
    ("varios", r"\b(?:varios|varias|cosas varias|misceláneos?|miscelaneos?|diversos)\b"),
)


class CatalogoNoDisponible(Exception):
    """El catálogo real no se pudo consultar (base de datos caída, sesión inválida…). Distinto de «sin coincidencias»."""


def _norm(texto: str) -> str:
    return clave(_RUIDO.sub(" ", texto)) if texto else ""


_NEGACION = re.compile(r"\b(?:no|nunca|ni|sin|tampoco|jamas)\b")
_DESCONOCIDO = re.compile(r"\bno\s+(?:se|lo\s+se|recuerdo|tengo\s+idea|estoy\s+segur[oa])\b|\bni\s+idea\b|\bdesconozco\b")
_INCERTIDUMBRE = re.compile(r"\b(?:creo|supongo|imagino|quiza|quizas|tal\s+vez|a\s+lo\s+mejor|puede\s+que|parece|parecen|probablemente|posiblemente|seguramente|"
                            r"dudo|casi|aproximadamente|mas\s+o\s+menos|algunas?|algunos?|unas\s+pocas|unos\s+pocos)\b")
# Etiqueta con la que se guarda un contenido afirmado sin ambigüedad (la que usa el catálogo para esa clave).
ETIQUETA_CONTENIDO = {"ropa": "ropa", "libros": "libros", "cocina": "utensilios de cocina", "herramientas": "herramientas", "varios": "cosas varias"}


def _plano(texto: str) -> str:
    t = unicodedata.normalize("NFKD", texto.lower())
    return " ".join("".join(c for c in t if not unicodedata.combining(c)).split())


def interpretar_contenido(contenido: str | None) -> tuple[str, str | None]:
    """COR-017: lectura DETERMINISTA y conservadora de lo que dice una persona sobre el contenido de una caja. Devuelve `(estado, clave)`:

    - `afirmativo` + clave del catálogo (`ropa|libros|cocina|herramientas|varios`): una sola categoría, sin negación ni duda;
    - `desconocido` («no sé qué contienen»), `negado` («no contienen libros»), `incierto` («creo que tienen ropa», «algunas tienen libros»),
      `mixto` («ropa y libros»: sin reparto explícito no se elige ninguna) → clave None;
    - `sin_referencia`: no menciona ninguna categoría del catálogo («juguetes»); el texto se conserva tal cual, sin variante.
    Una mención de categoría nunca se convierte en afirmación si hay negación, duda o mezcla.
    """
    if not contenido or not contenido.strip():
        return "sin_referencia", None
    t = _plano(contenido)
    if _DESCONOCIDO.search(t):
        return "desconocido", None
    if _NEGACION.search(t):
        return "negado", None
    if _INCERTIDUMBRE.search(t):
        return "incierto", None
    hallados = {c for c, patron in _CONTENIDOS if re.search(patron, t) or re.search(patron, contenido.lower())}
    if len(hallados) > 1:
        return "mixto", None
    if hallados:
        return "afirmativo", hallados.pop()
    return "sin_referencia", None


def contenido_canonico(contenido: str | None) -> str | None:
    """Clave de contenido del catálogo para un texto libre, o None si no hay referencia (p. ej. «juguetes»), si es una mezcla, una negación o una duda."""
    estado, clave_ = interpretar_contenido(contenido)
    return clave_ if estado == "afirmativo" else None


def _tokens(texto: str) -> set[str]:
    return set(_norm(texto).split())


def _cabeza(nombre: str) -> str:
    """Sustantivo principal: la primera palabra con contenido («Mueble de TV» → mueble; «Televisión 55 pulgadas» → television)."""
    for palabra in re.findall(r"[a-záéíóúñü0-9]+", _RUIDO.sub(" ", nombre.lower())):
        if palabra not in _VACIAS:
            return clave(palabra)
    return ""


def _limpio(nombre: str) -> str:
    """Nombre para BUSCAR: sin «cerrada/sellada» (no cambia lo que el objeto es y confunde la similitud). El nombre original no se toca."""
    return " ".join(_RUIDO.sub(" ", nombre).split()) or nombre


_ADJETIVOS_CLAVE = {clave(a) for a in _ADJETIVOS}  # `clave` singulariza («gris» → «gri»): se compara en la misma forma


class EntradaCatalogo(ModeloInterno):
    """Nombre, contenido y alias de un artículo ACTIVO del catálogo de P2 (lectura; no es un catálogo paralelo)."""

    id: str
    nombre: str
    categoria: str | None = None
    contenido: str | None = None
    sinonimos: list[str] = Field(default_factory=list)
    datos: ItemCatalogo | None = Field(default=None, description="Dimensiones, peso y fuente del artículo (`ItemCatalogo.desde_modelo` de P2).")


def resolver_exacto(nombre: str, indice: list["EntradaCatalogo"]) -> list["EntradaCatalogo"]:
    """Artículos cuyo nombre o alias COMPLETO es `nombre` (sin «cerrada»). El nombre propio de un artículo gana a un alias compartido.
    Más de uno ⇒ alias realmente compartido: el agente no elige (`variante_ambigua`)."""
    q = _exacto(nombre)
    if not q:
        return []
    por_nombre = [e for e in indice if _exacto(_reparar(e.nombre, nombre)) == q]
    if len(por_nombre) == 1:
        return por_nombre
    return [e for e in indice if q in {_exacto(_reparar(a, nombre)) for a in (e.nombre, *e.sinonimos)}]


def _extra(consulta: set[str], item: set[str]) -> set[str]:
    return consulta - item - _ADJETIVOS_CLAVE


def _exacto(texto: str) -> str:
    """Forma para comparar NOMBRE O ALIAS COMPLETOS: minúsculas, sin tildes ni signos, sin «cerrada». NO ordena palabras ni aplica sinónimos
    (`clave` convierte «sillón» en «sofá» y sirve para parecidos, no para decidir que dos nombres son el mismo alias)."""
    t = unicodedata.normalize("NFKD", _RUIDO.sub(" ", texto.lower()))
    palabras = re.sub(r"[^a-z0-9]+", " ", "".join(c for c in t if not unicodedata.combining(c))).split()
    # INT-002: el seed de P2 guarda nombre y alias SIN palabras vacías (`texto.clave_busqueda`: «mesita de noche» → «mesita noche»); se compara en la misma forma.
    # Una forma que solo tuviera palabras vacías se conserva tal cual (como hace P2).
    return " ".join([p for p in palabras if p not in _PALABRAS_VACIAS_P2] or palabras)


def _reparar(texto_catalogo: str, consulta: str) -> str:
    """Las seeds actuales traen «?» donde iba una letra con tilde o eñe («Sof? seccional», «L?mpara de mesa»). Ese carácter se toma como UN
    comodín solo para compararlo con las palabras de la consulta; no se corrige nada en el catálogo."""
    palabras = _exacto(consulta).split()
    salida = []
    for tok in texto_catalogo.lower().split():
        if "?" in tok:
            patron = re.compile("^" + re.escape(tok).replace(r"\?", "[a-z]") + "$")
            tok = next((w for w in palabras if patron.match(w)), tok.replace("?", ""))
        salida.append(tok)
    return " ".join(salida)


def _es_alias(nombre: str, item: ItemCatalogo, sinonimos: list[str] | None) -> bool:
    """¿El nombre (completo) es el del artículo o UNO DE SUS ALIAS registrados? Sin la lista de alias no se puede afirmar: False."""
    if not sinonimos:
        return False
    buscado = _exacto(nombre)
    return bool(buscado) and buscado in {_exacto(_reparar(a, nombre)) for a in (item.nombre, *sinonimos)}


def evaluar(objeto: ObjetoInventario, item: ItemCatalogo, candidatos: list[ItemCatalogo], fuente: str = "desconocido",
            sinonimos: list[str] | None = None) -> Coincidencia:
    """Decide si `item` (lo mejor que halló P2) es una coincidencia JUSTIFICADA para `objeto`. Pura: sin base de datos.

    El puntaje de P2 NO demuestra equivalencia: `word_similarity` da 1,0 a cualquier consulta que CONTENGA un alias como palabra
    («Cama de perro» contiene el alias «cama» de la cama matrimonial). Un `sinonimo` exige que el nombre completo sea el artículo o uno de
    sus alias (`sinonimos`, leídos del propio catálogo de P2); palabras de más que no son adjetivos ni variantes cambian lo que es el objeto.
    """
    base = dict(objeto_id=objeto.id, nombre=objeto.nombre, puntaje=item.coincidencia, fuente_catalogo=fuente)

    def rechazo(tipo: str, motivo: str, nombres: list[str] | None = None) -> Coincidencia:
        return Coincidencia(tipo=tipo, motivo=motivo, candidatos=nombres or [], **base)

    def acepto(tipo: str, motivo: str = "") -> Coincidencia:
        return Coincidencia(tipo=tipo, catalogo_id=item.id, nombre_catalogo=item.nombre, motivo=motivo, **base)

    nombre_item = _reparar(item.nombre, objeto.nombre)
    q, i = _tokens(objeto.nombre), _tokens(nombre_item)
    iq, ii = analizar_nombre(objeto.nombre), analizar_nombre(nombre_item)
    score = item.coincidencia if item.coincidencia is not None else 0.0
    alias = _es_alias(objeto.nombre, item, sinonimos)  # el catálogo lo registra así: manda sobre las heurísticas de familia/variante

    if alias:
        pass
    elif iq.familia and ii.familia and iq.familia != ii.familia:
        return rechazo("incompatible", f"«{objeto.nombre}» es de otra familia que «{item.nombre}» ({iq.familia} ≠ {ii.familia}).")
    if not alias and iq.variante and ii.variante and iq.variante != ii.variante:
        return rechazo("incompatible", f"La variante indicada ({iq.variante}) no es la de «{item.nombre}» ({ii.variante}).")

    if item.contenido:  # el catálogo describe una caja CON contenido: el objeto debe decir el mismo (no se inventa)
        dicho = contenido_canonico(objeto.contenido) or contenido_canonico(objeto.nombre)
        # Un alias del artículo («caja grande de juguetes» → varios, «de ollas» → cocina) ya implica su contenido.
        implicito = alias and not objeto.contenido  # el alias aporta el contenido solo si la persona no dijo otro
        if dicho != item.contenido and not implicito:
            return rechazo("incompatible", f"«{item.nombre}» supone contenido «{item.contenido}» y el objeto no lo indica.")
    elif objeto.contenido and ii.familia == "caja" and contenido_canonico(objeto.contenido) is not None:
        return rechazo("incompatible", "Hay una caja de ese contenido en el catálogo y no fue la hallada.")

    if ii.familia == "caja":
        if iq.familia != "caja" and not alias:
            return rechazo("incompatible", f"«{objeto.nombre}» no es una caja de mudanza.")
        nota = "" if iq.variante else f"Tamaño de caja no indicado: se usan las dimensiones de «{item.nombre}» del catálogo (aproximación)."
        # Sin tamaño dicho, las dimensiones/peso son los de la caja mediana: es una APROXIMACIÓN (queda a revisión).
        return acepto("aproximada" if not iq.variante else "exacta" if q - {"caja"} <= i else "sinonimo", nota)

    # Variante sin precisar: «Sofá», «Lámpara», «Mesa» aunque el catálogo tenga un alias para ellos.
    # Un alias de varias palabras («lámpara de noche», «mesa de sala») ya señala una variante concreta aunque P1 no la conozca; el genérico de una
    # sola palabra («sofá», «couch», «mesa», «cama») no.
    generico = len(q - _ADJETIVOS_CLAVE) <= 1
    if iq.familia and iq.familia == ii.familia and iq.variante_pendiente and ii.variante is not None and (generico or not alias):
        mismas = [c for c in candidatos if analizar_nombre(c.nombre).familia == iq.familia]
        if len({c.id for c in mismas} | {item.id}) >= 2:
            nombres = sorted({c.nombre for c in mismas} | {item.nombre})
            return rechazo("variante_ambigua", f"«{objeto.nombre}» no dice qué variante es; el catálogo tiene {len(nombres)}. No se asume «{item.nombre}».", nombres)

    if q == i:
        return acepto("exacta")
    if q < i:  # el nombre es un subconjunto del del catálogo: «Televisor» ⊂ «Televisión 55 pulgadas», «Refrigerador» ⊂ «Refrigerador 2 puertas»
        con_todo = [c for c in candidatos if q <= _tokens(c.nombre) and _cabeza(c.nombre) == _cabeza(objeto.nombre)]
        if len({c.id for c in con_todo} | {item.id}) >= 2:
            nombres = sorted({c.nombre for c in con_todo} | {item.nombre})
            return rechazo("variante_ambigua", f"«{objeto.nombre}» coincide con {len(nombres)} variantes; no se elige una por el usuario.", nombres)
        faltan = sorted(i - q)
        # Si al nombre le falta un dato de tamaño/variante del artículo (p. ej. «55 pulgadas»), las dimensiones y el peso son de ESE modelo:
        # es una aproximación (queda a revisión) aunque sea la única opción.
        asumido = any(t.isdigit() for t in faltan)
        tipo = "aproximada" if asumido or score < UMBRAL_SINONIMO else "sinonimo"
        return acepto(tipo, f"Única opción del catálogo; no se indicó {', '.join(faltan)}, así que sus dimensiones y peso son aproximados." if faltan else "")
    if _es_alias(objeto.nombre, item, sinonimos):
        return acepto("sinonimo", "Alias registrado en el catálogo.")
    if _extra(q, i):
        return rechazo("incompatible", f"«{' '.join(sorted(_extra(q, i)))}» no está en «{item.nombre}» ni es uno de sus alias: el parecido ({score:.2f}) "
                                       "viene de palabras sueltas, no de que sea el mismo objeto.")
    return acepto("aproximada", "Solo difiere en adjetivos; se acepta como aproximación.")


def fusionar(objeto: ObjetoInventario, item: ItemCatalogo) -> ObjetoInventario:
    """Aplica los datos de un artículo ya IDENTIFICADO por nombre o alias exacto. Mismas reglas que `enriquecer_objeto` de P2 (cfdf0ec) y, como él,
    no pisa lo que fijó la persona (`origen = usuario`); la caja sin contenido conserva el peso desconocido. P2 no ofrece «aplicar por
    identificador» (su `enriquecer_objeto` siempre vuelve a BUSCAR por similitud, que es justo lo que no debe decidir aquí): una prueba
    contra P2 real (`tests_postgres`) garantiza que esta fusión y la suya no se separen."""
    cambios: dict[str, Any] = {"catalogo_id": item.id}
    if objeto.categoria is None:
        cambios["categoria"] = item.categoria
    if objeto.origen_medidas is not OrigenDato.USUARIO:
        cambios.update(medidas_cm=item.medidas_cm, origen_medidas=OrigenDato.CATALOGO)
    if item.categoria == "cajas" and item.contenido is None:
        cambios["requiere_revision"] = True
        if objeto.origen_peso is not OrigenDato.USUARIO:
            cambios.update(peso_unitario_kg=None, origen_peso=OrigenDato.DESCONOCIDO)
    elif objeto.origen_peso is not OrigenDato.USUARIO:
        cambios.update(peso_unitario_kg=item.peso_unitario_kg, origen_peso=OrigenDato.CATALOGO)
    return ObjetoInventario.model_validate({**objeto.model_dump(), **cambios})


def enriquecer(objeto: ObjetoInventario, herramientas: BackendTools, tipo_servicio: str = "mudanza") -> tuple[ObjetoInventario, Coincidencia]:
    """Enriquece UN objeto con la política de arriba. Lanza `CatalogoNoDisponible` si el catálogo falla (no se oculta).

    Orden: 1) nombre o alias COMPLETO exacto en el catálogo (se prioriza antes de cualquier aproximación; si el alias lo comparten varios
    artículos → `variante_ambigua`); 2) búsqueda de P2 + política de compatibilidad (`evaluar`); 3) fusión de P2 solo si se aceptó.
    """
    fuente = getattr(herramientas, "ORIGEN", "desconocido")
    canonico = contenido_canonico(objeto.contenido)
    leer_indice = getattr(herramientas, "indice_catalogo", None)
    indice = leer_indice(tipo_servicio) if callable(leer_indice) else None
    exactos = resolver_exacto(objeto.nombre, indice) if indice is not None else []
    if exactos and len(exactos) == 1 and objeto.contenido and exactos[0].contenido is None:
        exactos = []  # «Caja» + contenido «ropa»: el nombre genérico no fija el artículo; manda el contenido (P2 premia la caja de ese contenido)
    if len(exactos) > 1:
        nombres = sorted(e.nombre for e in exactos)
        c = Coincidencia(objeto_id=objeto.id, nombre=objeto.nombre, tipo="variante_ambigua", fuente_catalogo=fuente, candidatos=nombres,
                         motivo=f"«{objeto.nombre}» es alias de {len(nombres)} artículos del catálogo ({', '.join(nombres)}); no se elige uno.")
        return objeto.model_copy(update={"requiere_revision": True}), c
    sin_datos = objeto.medidas_cm is None or objeto.peso_unitario_kg is None
    candidatos = [e.datos for e in indice if e.datos is not None] if indice is not None else []
    if exactos and exactos[0].datos is not None:
        # Nombre o alias COMPLETO de un único artículo: se recupera directamente (los datos vienen del índice leído de P2), sin volver a depender
        # de una búsqueda difusa que puede devolver otro artículo (p. ej. «mesa de cocina» → una caja de cocina).
        item = exactos[0].datos.model_copy(update={"coincidencia": 1.0})
        c = evaluar(objeto, item, candidatos, fuente, exactos[0].sinonimos)
        if c.tipo not in ACEPTADAS:
            return objeto.model_copy(update={"requiere_revision": True}), c
        nuevo = fusionar(objeto, item)
        return (nuevo.model_copy(update={"requiere_revision": True}) if c.tipo == "aproximada" else nuevo), c
    # Sin coincidencia completa fiable: búsqueda de P2 (difusa) + política de compatibilidad. En cajas, el contenido que va en el NOMBRE
    # («caja chica con cosas varias») se pasa como clave, porque P2 solo lo premia si su texto aparece como palabra.
    contenido_busqueda = canonico if objeto.contenido else None
    if contenido_busqueda is None and not objeto.contenido and analizar_nombre(objeto.nombre).familia == "caja":
        contenido_busqueda = contenido_canonico(objeto.nombre)
    nombre_busqueda = _limpio(objeto.nombre)
    iq_busqueda = analizar_nombre(objeto.nombre)
    if contenido_busqueda and iq_busqueda.familia == "caja":
        # COR-017: en una caja con contenido afirmado, las palabras de más del nombre («caja de mudanza») no deben alejar la búsqueda de la variante con
        # ese contenido: se busca «caja [tamaño]» + contenido. `evaluar` sigue juzgando contra el nombre ORIGINAL.
        nombre_busqueda = "caja" + (f" {iq_busqueda.variante}" if iq_busqueda.variante else "")
    busqueda = objeto.model_copy(update={"nombre": nombre_busqueda[:120], "contenido": contenido_busqueda})
    item = herramientas.buscar_objeto(busqueda.nombre, busqueda.categoria, busqueda.contenido, tipo_servicio)
    if item is None:
        c = Coincidencia(objeto_id=objeto.id, nombre=objeto.nombre, tipo="sin_coincidencia", fuente_catalogo=fuente,
                         motivo="El catálogo no tiene una coincidencia confiable: dimensiones y peso quedan desconocidos.")
        return objeto.model_copy(update={"requiere_revision": objeto.requiere_revision or sin_datos}), c
    if indice is None:
        buscar = getattr(herramientas, "buscar_candidatos", None)
        candidatos = buscar(busqueda.nombre, busqueda.categoria, tipo_servicio) if callable(buscar) else []
        leer = getattr(herramientas, "sinonimos_de", None)
        sinonimos = leer(item.id, tipo_servicio) if callable(leer) else None
    else:
        sinonimos = next((e.sinonimos for e in indice if e.id == item.id), None)
    c = evaluar(objeto, item, candidatos, fuente, sinonimos)
    if c.tipo not in ACEPTADAS:
        # Rechazada: ninguna dimensión ni peso del candidato; lo que el objeto ya traía (p. ej. lo dicho por la persona) no se toca.
        return objeto.model_copy(update={"requiere_revision": True}), c
    enriquecido = herramientas.enriquecer_objeto(busqueda, tipo_servicio)
    if enriquecido.catalogo_id != item.id:  # la fusión de P2 eligió otro: no se acepta nada a medias
        c = c.model_copy(update={"tipo": "incompatible", "catalogo_id": None, "nombre_catalogo": None,
                                 "motivo": "La búsqueda y la fusión del catálogo no coincidieron; no se aplicó ningún dato."})
        return objeto.model_copy(update={"requiere_revision": True}), c
    cambios: dict[str, Any] = {"nombre": objeto.nombre, "contenido": objeto.contenido}  # se conservan el nombre y el texto originales
    if c.tipo == "aproximada":
        cambios["requiere_revision"] = True
    return enriquecido.model_copy(update=cambios), c


def enriquecer_lote(objetos: list[ObjetoInventario], herramientas: BackendTools, tipo_servicio: str = "mudanza") -> tuple[list[ObjetoInventario], list[Coincidencia], bool]:
    """Enriquece varios objetos en UNA sesión. Devuelve (objetos, coincidencias, catálogo_disponible).

    Si el catálogo falla, el resto queda SIN enriquecer (datos desconocidos y a revisión): no se reintenta objeto por objeto ni
    se cambia a otro catálogo.
    """
    fuente = getattr(herramientas, "ORIGEN", "desconocido")
    salida: list[ObjetoInventario] = []
    coincidencias: list[Coincidencia] = []
    disponible = True
    lote = getattr(herramientas, "lote", None)
    with (lote() if callable(lote) else _nulo()):
        for o in objetos:
            if disponible:
                try:
                    nuevo, c = enriquecer(o, herramientas, tipo_servicio)
                except CatalogoNoDisponible:
                    disponible = False
            if not disponible:
                nuevo = o.model_copy(update={"requiere_revision": True})
                c = Coincidencia(objeto_id=o.id, nombre=o.nombre, tipo="catalogo_no_disponible", fuente_catalogo=fuente,
                                 motivo="El catálogo no está disponible: dimensiones y peso quedan pendientes (no se usó otro catálogo).")
            salida.append(nuevo)
            coincidencias.append(c)
    return salida, coincidencias, disponible


@contextmanager
def _nulo() -> Iterator[None]:
    yield


def _errores_de_base_de_datos() -> tuple[type[BaseException], ...]:
    """Errores de SQLAlchemy (perezoso: el agente aislado no tiene SQLAlchemy). Cualquiera de ellos = catálogo NO disponible."""
    try:
        from sqlalchemy.exc import SQLAlchemyError
    except ImportError:  # sin SQLAlchemy no hay base de datos que falle
        return ()
    return (SQLAlchemyError,)


class AdaptadorCatalogoP2:
    """`BackendTools` real sobre `app.services.catalogo` de P2 (PostgreSQL). Importa P2 de forma perezosa (el agente aislado no lo necesita).

    Dos formas de uso:
    - `AdaptadorCatalogoP2(db)`: una sesión que el llamador creó (p. ej. `Depends(get_db)`). Queda atada al hilo que lo creó y
      NO se usa desde otro. No hace commit/rollback ni abre transacciones (solo lecturas).
    - `AdaptadorCatalogoP2(fabrica=SessionLocal)`: recomendada con IA. Cada `lote()` (o cada llamada suelta) abre su sesión, lee y la
      cierra; así no hay transacción abierta durante la llamada al proveedor ni sesiones compartidas entre hilos.
    """

    SIMULADO = False
    ORIGEN = "postgresql"

    def __init__(self, db: Any | None = None, *, fabrica: Callable[[], Any] | None = None):
        if (db is None) == (fabrica is None):
            raise ValueError("Indica una sesión `db` o una `fabrica`, no ambas ni ninguna.")
        self._db, self._fabrica = db, fabrica
        self._hilo = threading.get_ident()
        self._lote_db: Any | None = None
        self._indices: dict[str, list[EntradaCatalogo]] = {}  # caché del lote en curso (se vacía al cerrarlo)

    @contextmanager
    def lote(self) -> Iterator[None]:
        """Reutiliza UNA sesión para varias consultas (un lote de objetos). Con `db` propia no abre nada nuevo."""
        if self._fabrica is None or self._lote_db is not None:
            yield
            return
        self._comprobar_hilo()
        sesion = self._fabrica()
        self._lote_db = sesion
        try:
            yield
        finally:
            self._lote_db = None
            self._indices = {}
            try:
                sesion.rollback()  # solo lecturas: no deja transacción abierta
            finally:
                sesion.close()

    def _comprobar_hilo(self) -> None:
        if threading.get_ident() != self._hilo:
            raise RuntimeError("AdaptadorCatalogoP2 no se comparte entre hilos: crea uno por hilo (o usa `fabrica`).")

    def _con_sesion(self, funcion: Callable[[Any], Any]) -> Any:
        self._comprobar_hilo()
        try:
            if self._db is not None:
                return funcion(self._db)
            if self._lote_db is not None:
                return funcion(self._lote_db)
            with self._fabrica() as sesion:  # type: ignore[misc]
                try:
                    return funcion(sesion)
                finally:
                    sesion.rollback()
        except _errores_de_base_de_datos() as exc:
            raise CatalogoNoDisponible(f"No se pudo consultar el catálogo: {type(exc).__name__}") from exc

    def buscar_objeto(self, nombre: str, categoria: str | None = None, contenido: str | None = None, tipo_servicio: str = "mudanza") -> ItemCatalogo | None:
        from app.services import catalogo as p2  # perezoso: depende de SQLAlchemy y de los modelos de P2

        item = self._con_sesion(lambda db: p2.buscar_objeto(db, nombre, categoria, contenido, tipo_servicio))
        return None if item is None else ItemCatalogo.model_validate(item.model_dump())

    def buscar_candidatos(self, nombre: str, categoria: str | None = None, tipo_servicio: str = "mudanza") -> list[ItemCatalogo]:
        """Otras variantes parecidas (`listar_catalogo` de P2, solo lectura). Sirve para detectar variantes ambiguas."""
        from app.services import catalogo as p2

        items = self._con_sesion(lambda db: p2.listar_catalogo(db, tipo_servicio, nombre, None, 25))
        return [ItemCatalogo.model_validate(i.model_dump()) for i in items]

    def indice_catalogo(self, tipo_servicio: str = "mudanza") -> list[EntradaCatalogo]:
        """Nombres, contenidos y alias de TODOS los artículos activos del tipo de servicio (una sola lectura por lote). Solo lectura."""
        if tipo_servicio in self._indices:
            return self._indices[tipo_servicio]
        from sqlalchemy import select  # perezoso
        from app.models import CatalogoItem, TipoServicio
        from app.schemas.catalogo import ItemCatalogo as ItemP2

        consulta = select(CatalogoItem).join(TipoServicio).where(TipoServicio.codigo == tipo_servicio, CatalogoItem.activo, TipoServicio.activo)

        def leer(db: Any) -> list[EntradaCatalogo]:
            # Todo se materializa DENTRO de la sesión activa: el rollback/cierre posterior expira los objetos ORM y leerlos fuera lanzaría
            # `DetachedInstanceError`. Lo que sale de aquí son modelos Pydantic independientes de la sesión.
            return [EntradaCatalogo(id=f.codigo, nombre=f.nombre, categoria=f.categoria, contenido=f.contenido, sinonimos=list(f.sinonimos or []),
                                    datos=ItemCatalogo.model_validate(ItemP2.desde_modelo(f).model_dump())) for f in db.scalars(consulta).all()]

        indice = self._con_sesion(leer)
        if self._lote_db is not None or self._db is not None:
            self._indices[tipo_servicio] = indice
        return indice

    def sinonimos_de(self, catalogo_id: str, tipo_servicio: str = "mudanza") -> list[str]:
        """Alias registrados del artículo (de `indice_catalogo`)."""
        return next((list(e.sinonimos) for e in self.indice_catalogo(tipo_servicio) if e.id == catalogo_id), [])

    def enriquecer_objeto(self, objeto: ObjetoInventario, tipo_servicio: str = "mudanza") -> ObjetoInventario:
        from app.services import catalogo as p2

        resultado = self._con_sesion(lambda db: p2.enriquecer_objeto(db, objeto, tipo_servicio))
        return ObjetoInventario.model_validate(resultado.model_dump())
