"""Imágenes REALES (generadas con Pillow en memoria) para las pruebas. Nada se lee de disco ni de la red."""

import io

from PIL import Image


def _guardar(img: Image.Image, formato: str, **kw) -> bytes:
    b = io.BytesIO()
    img.save(b, format=formato, **kw)
    return b.getvalue()


def imagen_rgb(ancho=64, alto=48, color=(200, 30, 30)) -> Image.Image:
    img = Image.new("RGB", (ancho, alto), color)
    img.paste((20, 20, 220), (0, 0, ancho // 2, alto // 2))  # cuadrante distinto: permite detectar rotaciones
    return img


def jpeg(ancho=64, alto=48, **kw) -> bytes:
    return _guardar(imagen_rgb(ancho, alto), "JPEG", **kw)


def png(ancho=64, alto=48, modo="RGB") -> bytes:
    return _guardar(imagen_rgb(ancho, alto).convert(modo), "PNG")


def webp(ancho=64, alto=48) -> bytes:
    return _guardar(imagen_rgb(ancho, alto), "WEBP")


def jpeg_con_relleno(n: int) -> bytes:
    """JPEG válido de al menos `n` bytes: bytes sobrantes tras EOI (Pillow los ignora). Sirve para probar tamaños."""
    base = jpeg()
    return base + b"\x00" * max(0, n - len(base))


def lineas_libro(ruta) -> list[dict]:
    """Todas las líneas del libro de consumo (reservas y resultados)."""
    import json
    from pathlib import Path
    ruta = Path(ruta)
    return [json.loads(x) for x in ruta.read_text().splitlines()] if ruta.exists() else []


def resultados_libro(ruta) -> list[dict]:
    """Solo los eventos terminales (y las líneas heredadas): lo que antes era «un evento por intento»."""
    return [e for e in lineas_libro(ruta) if e.get("tipo", "resultado") == "resultado"]
