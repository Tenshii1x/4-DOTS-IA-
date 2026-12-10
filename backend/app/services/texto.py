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
