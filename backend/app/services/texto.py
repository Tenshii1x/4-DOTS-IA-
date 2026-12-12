import re
import unicodedata

_NO_ALFANUMERICO = re.compile(r"[^a-z0-9/]+")


def normalizar(texto: str) -> str:
    """Minúsculas, sin acentos y espacios simples: 'Sofá  3 Plazas' -> 'sofa 3 plazas'."""
    sin_acentos = "".join(
        caracter
        for caracter in unicodedata.normalize("NFKD", texto)
        if not unicodedata.combining(caracter)
    )
    return _NO_ALFANUMERICO.sub(" ", sin_acentos.lower()).strip()


# Palabras que no distinguen un objeto de otro. Si cuentan para la similitud, "piano de
# cola" se parece a "consola de comedor" solo por compartir "de co". No incluye letras que
# describen una forma ("sofa en l", "sofa en u").
PALABRAS_VACIAS = frozenset(
    "a al con de del el en la las lo los o para por un una unas unos y".split()
)

# Palabras que describen un objeto sin cambiar qué objeto es ('sofá de cuero negro' sigue
# siendo un sofá): no cuentan al medir qué parte del nombre explica el catálogo (ver
# catalogo._SQL_PUNTAJE). Ni tamaños ni partes ('grande', 'puerta', 'cajón', 'plegable',
# 'portátil'): esas sí distinguen objetos. Los números y medidas ('55', '4k', '120x80') también.
_NEUTRAS_BASE = """
    blanco blanca negro negra gris marron beige azul rojo roja verde amarillo amarilla dorado dorada
    plateado plateada color madera metal metalico metalica vidrio plastico plastica cuero piel mimbre
    marmol acero aluminio hierro inoxidable tapizado tapizada
    viejo vieja nuevo nueva usado usada antiguo antigua armado armada desarmado desarmada
    automatica automatico electrica electrico digital inteligente smart led reclinable giratoria giratorio
    redonda redondo cuadrada cuadrado rectangular ovalada ovalado moderna moderno clasica clasico
    estandar normal comun llena lleno vacia vacio cerrada cerrado abierta abierto
    dos tres cuatro cinco seis siete ocho nueve diez
    pulgadas pulgada pulg cm m metros kg kilos litros x
"""


def _con_plurales(palabras: list[str]) -> frozenset[str]:
    formas = set(palabras)
    for p in palabras:
        if p[-1] in "aeiou":
            formas.add(p + "s")
    return frozenset(formas)


PALABRAS_NEUTRAS = _con_plurales(_NEUTRAS_BASE.split())


def clave_busqueda(texto: str) -> str:
    """normalizar() sin palabras vacías, para comparar nombres: 'Caja de libros' -> 'caja libros'.

    Si el texto solo tiene palabras vacías, se queda como normalizar() (no se vacía).
    """
    normalizado = normalizar(texto)
    palabras = [p for p in normalizado.split() if p not in PALABRAS_VACIAS]
    return " ".join(palabras) or normalizado
