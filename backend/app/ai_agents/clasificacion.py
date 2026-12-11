"""Clasificación determinista de contenedores (AJ-003).

Motivo: en la primera prueba real, Qwen marcó como «caja cerrada» una torre de computadora y un archivador, y el agente
generó la pregunta `confirmar_contenido` (pensada para cajas de mudanza). Un modelo puede equivocarse al decidir
`caja_cerrada`; esta regla local, independiente del modelo, decide si la pregunta de contenido tiene sentido.
Solo mira el NOMBRE/categoría del objeto (texto); no interpreta imágenes. Es deliberadamente conservadora: ante la duda
NO pregunta (preguntar de más es peor que dejar la incertidumbre a la persona usuaria al confirmar el inventario).
"""

import re
import unicodedata
from enum import Enum


class ClaseContenedor(str, Enum):
    CAJA_MUDANZA = "caja_mudanza"            # cajas de cartón/plástico cerradas: SÍ se pregunta su contenido
    MUEBLE_CON_GAVETAS = "mueble_con_gavetas"  # archivador, cómoda, cajonera…: sus gavetas no son «cajas cerradas»
    EQUIPO_ELECTRONICO = "equipo_electronico"  # torre de PC, TV, monitor…: no es un contenedor de objetos
    OTRO_CONTENEDOR = "otro_contenedor"      # maleta, baúl, caja de herramientas…: no usa esta pregunta
    NO_CONTENEDOR = "no_contenedor"


def _normal(texto: str) -> str:
    sin_tildes = "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")
    return sin_tildes.lower()


def _patron(palabras: list[str]) -> re.Pattern[str]:
    return re.compile(r"\b(?:" + "|".join(palabras) + r")\b")


# Orden de evaluación: electrónico → mueble → otro contenedor → caja de mudanza (lo más específico primero).
_ELECTRONICO = _patron([
    r"torres?(?: de (?:computador\w*|ordenador\w*|pc))?", r"computador\w*", r"ordenador\w*", r"pcs?", r"cpus?",
    r"monitor\w*", r"laptops?", r"portatil\w*", r"impresor\w*", r"televis\w*", r"tvs?", r"consolas?", r"servidor\w*",
    r"routers?", r"modems?", r"pantallas?", r"parlantes?", r"bocinas?", r"equipos? de (?:sonido|computo|musica)",
    r"microondas", r"lavadoras?", r"refrigerador\w*", r"neveras?", r"heladeras?", r"estufas?", r"hornos?",
])
_MUEBLE = _patron([
    r"archivador\w*", r"archivero\w*", r"cajoneras?", r"gaveteros?", r"gavetas?", r"comodas?", r"cajones", r"cajon",
    r"mesas? de noche", r"mesitas? de noche", r"burós?", r"buro", r"armarios?", r"roperos?", r"closets?", r"escritorios?",
    r"aparadores?", r"muebles?", r"libreros?", r"estantes?", r"estanterias?", r"vitrinas?", r"tocadores?", r"sinfoniers?",
    r"vestidores?", r"alacenas?",
])
_OTRO = _patron([
    r"maletas?", r"valijas?", r"baul(?:es)?", r"bolsos?", r"mochilas?", r"bolsas?", r"cestos?", r"canastas?", r"canastos?",
    r"contenedores?", r"cofres?", r"cajas? (?:de herramientas|registradora|de luz|de fusibles|de zapatos)",
    r"cajas? fuertes?", r"neveras? portatil\w*", r"hieleras?", r"tarimas?", r"barriles?", r"tambores?", r"bidones?",
])
_CAJA = _patron([r"cajas?"])


def clasificar(nombre: str, categoria: str | None = None) -> ClaseContenedor:
    """Clase del objeto según su nombre (la categoría solo desempata cuando el nombre no basta)."""
    n = _normal(nombre)
    # Una caja explícita («caja de cartón», «cajas de mudanza») gana a palabras sueltas como «cajón» o «equipo».
    if _CAJA.search(n) and not _OTRO.search(n) and not _ELECTRONICO.search(re.sub(r"\bcajas?\b", "", n)):
        return ClaseContenedor.CAJA_MUDANZA
    if _ELECTRONICO.search(n):
        return ClaseContenedor.EQUIPO_ELECTRONICO
    if _MUEBLE.search(n):
        return ClaseContenedor.MUEBLE_CON_GAVETAS
    if _OTRO.search(n):
        return ClaseContenedor.OTRO_CONTENEDOR
    if categoria and _CAJA.search(_normal(categoria)) and not n.strip():
        return ClaseContenedor.CAJA_MUDANZA
    return ClaseContenedor.NO_CONTENEDOR


def pregunta_contenido_procede(nombre: str, categoria: str | None = None) -> bool:
    """True solo para cajas de mudanza: es la única clase cuyo contenido tiene sentido preguntar."""
    return clasificar(nombre, categoria) is ClaseContenedor.CAJA_MUDANZA
