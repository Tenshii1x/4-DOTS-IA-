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


def clave_busqueda(texto: str) -> str:
    """normalizar() sin palabras vacías, para comparar nombres: 'Caja de libros' -> 'caja libros'.

    Si el texto solo tiene palabras vacías, se queda como normalizar() (no se vacía).
    """
    normalizado = normalizar(texto)
    palabras = [p for p in normalizado.split() if p not in PALABRAS_VACIAS]
    return " ".join(palabras) or normalizado
