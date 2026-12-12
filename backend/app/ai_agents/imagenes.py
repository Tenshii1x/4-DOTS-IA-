"""Procesamiento seguro de fotografías (AI-004). Módulo independiente: solo Pillow y la biblioteca estándar.

Entrada: bytes de una foto JPEG, PNG o WebP (ya limitados por el servidor a AI_MAX_IMAGE_MB).
Salida: un JPEG RGB sin metadatos, con el lado mayor <= `lado_max`, listo para enviarse al modelo.

Garantías:
- El formato se decide por el CONTENIDO (Pillow, con lista blanca de formatos), nunca por la extensión.
- Se decodifica TODO el archivo: corrupto o truncado => error (no se activa LOAD_TRUNCATED_IMAGES).
- Dimensiones y píxeles se comprueban con la cabecera ANTES de decodificar (anti bomba de descompresión).
- Se corrige la orientación EXIF y luego se eliminan EXIF, GPS, ICC y cualquier otro metadato.
- Se redimensiona conservando la proporción y NUNCA se amplía.
- Nada se guarda en disco. `procesar_imagen` es CPU-bound y síncrona: desde un endpoint se llama con
  `procesar_imagen_async` (hilo aparte) para no bloquear el bucle de eventos.
"""

import asyncio
import io
import logging
import time
from dataclasses import dataclass

from PIL import Image, ImageFile, ImageOps, UnidentifiedImageError

log = logging.getLogger("ai_lab.imagen")

FORMATOS_ADMITIDOS = ("JPEG", "PNG", "WEBP")
MAX_LADO_ENTRADA_PX = 12_000  # lado mayor de la foto original
MAX_PIXELES_ENTRADA = 50_000_000  # 50 MP: cubre los móviles actuales; decodificada ocupa < 200 MB (con draft, mucho menos)
LADO_MAX_DEFECTO = 1600
CALIDAD_JPEG_DEFECTO = 85

# Salvaguarda global de Pillow (avisa a 1x y falla a 2x este valor). Además se comprueba antes de decodificar.
Image.MAX_IMAGE_PIXELS = MAX_PIXELES_ENTRADA
ImageFile.LOAD_TRUNCATED_IMAGES = False  # una foto truncada debe rechazarse, no completarse con gris


class ErrorImagen(Exception):
    """Foto rechazada. `codigo` es estable (para la API y las pruebas); `mensaje` es seguro de mostrar."""

    def __init__(self, codigo: str, mensaje: str):
        super().__init__(mensaje)
        self.codigo = codigo
        self.mensaje = mensaje


@dataclass(frozen=True)
class InfoProcesamiento:
    formato_original: str
    ancho_original: int
    alto_original: int
    bytes_originales: int
    ancho_final: int
    alto_final: int
    bytes_finales: int
    formato_final: str
    orientacion_corregida: bool
    redimensionada: bool
    metadatos_eliminados: bool
    calidad_jpeg: int
    tiempo_ms: int

    def como_dict(self) -> dict:
        return dict(self.__dict__)


@dataclass(frozen=True)
class ImagenProcesada:
    datos: bytes
    tipo_mime: str
    info: InfoProcesamiento

    def __repr__(self) -> str:  # nunca vuelca los bytes en logs ni trazas
        return f"ImagenProcesada({self.tipo_mime}, {len(self.datos)} B)"


def _rechazar_por_tamano(ancho: int, alto: int) -> None:
    if max(ancho, alto) > MAX_LADO_ENTRADA_PX:
        raise ErrorImagen("imagen_dimensiones_excesivas",
                          f"La imagen supera {MAX_LADO_ENTRADA_PX} px por lado ({ancho}×{alto}).")
    if ancho * alto > MAX_PIXELES_ENTRADA:
        raise ErrorImagen("imagen_pixeles_excesivos",
                          f"La imagen supera {MAX_PIXELES_ENTRADA // 1_000_000} megapíxeles ({ancho}×{alto}).")


def _a_rgb(img: Image.Image) -> Image.Image:
    """RGB con fondo blanco si había transparencia (un JPEG no la admite)."""
    if img.mode == "RGB":
        return img
    if img.mode in ("RGBA", "LA", "PA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        fondo = Image.new("RGB", rgba.size, (255, 255, 255))
        fondo.paste(rgba, mask=rgba.getchannel("A"))
        return fondo
    return img.convert("RGB")


def procesar_imagen(datos: bytes, *, lado_max: int = LADO_MAX_DEFECTO, calidad: int = CALIDAD_JPEG_DEFECTO) -> ImagenProcesada:
    inicio = time.perf_counter()
    # WeasyPrint (PDF de P2) activa LOAD_TRUNCATED_IMAGES al importarse, DESPUÉS de este módulo: dentro del backend la bandera del arranque no basta.
    ImageFile.LOAD_TRUNCATED_IMAGES = False
    if not datos:
        raise ErrorImagen("imagen_vacia", "La imagen está vacía.")
    try:
        with Image.open(io.BytesIO(datos), formats=list(FORMATOS_ADMITIDOS)) as img:
            formato = img.format or "?"
            ancho0, alto0 = img.size
            _rechazar_por_tamano(ancho0, alto0)  # con la cabecera, antes de decodificar
            if getattr(img, "n_frames", 1) > 1:
                raise ErrorImagen("imagen_animada", "No se admiten imágenes animadas ni con varios fotogramas.")
            orientacion = (img.getexif() or {}).get(0x0112, 1)
            if formato == "JPEG":  # decodificación reducida (IDCT escalada): menos memoria, sigue leyendo todo el archivo
                img.draft("RGB", (lado_max * 2, lado_max * 2))
            img.load()  # decodifica COMPLETO: lanza OSError si está truncada o corrupta
            transpuesta = ImageOps.exif_transpose(img)  # aplica la orientación EXIF (devuelve copia sin ese tag)
            rgb = _a_rgb(transpuesta)
            if max(rgb.size) > lado_max:  # solo reduce; nunca amplía
                escala = lado_max / max(rgb.size)
                rgb = rgb.resize((max(1, round(rgb.width * escala)), max(1, round(rgb.height * escala))),
                                 Image.Resampling.LANCZOS)
            redimensionada = max(ancho0, alto0) > lado_max
            salida = io.BytesIO()
            # Sin exif=, icc_profile= ni pnginfo=: la imagen guardada no lleva ningún metadato (EXIF, GPS, ICC, XMP).
            rgb.save(salida, format="JPEG", quality=calidad, optimize=True)
            final = rgb.size
    except ErrorImagen:
        raise
    except Image.DecompressionBombError as exc:
        raise ErrorImagen("imagen_pixeles_excesivos", "La imagen supera el límite de píxeles permitido.") from exc
    except UnidentifiedImageError as exc:
        raise ErrorImagen("imagen_formato_no_admitido",
                          "Formato no admitido: solo JPEG, PNG o WebP (se verifica el contenido).") from exc
    except (OSError, SyntaxError, ValueError, EOFError) as exc:  # truncada, corrupta o con estructura inválida
        raise ErrorImagen("imagen_corrupta", "La imagen está corrupta o incompleta y no se puede decodificar.") from exc

    datos_finales = salida.getvalue()
    info = InfoProcesamiento(
        formato_original=formato, ancho_original=ancho0, alto_original=alto0, bytes_originales=len(datos),
        ancho_final=final[0], alto_final=final[1], bytes_finales=len(datos_finales), formato_final="JPEG",
        orientacion_corregida=orientacion not in (0, 1), redimensionada=redimensionada, metadatos_eliminados=True,
        calidad_jpeg=calidad, tiempo_ms=round((time.perf_counter() - inicio) * 1000),
    )
    log.info("imagen procesada: %s %dx%d %dB -> JPEG %dx%d %dB en %d ms", info.formato_original, ancho0, alto0,
             info.bytes_originales, final[0], final[1], info.bytes_finales, info.tiempo_ms)
    return ImagenProcesada(datos_finales, "image/jpeg", info)


async def procesar_imagen_async(datos: bytes, *, lado_max: int = LADO_MAX_DEFECTO, calidad: int = CALIDAD_JPEG_DEFECTO
                                ) -> ImagenProcesada:
    """Ejecuta el procesamiento (CPU) en un hilo: el bucle de eventos sigue atendiendo otras peticiones."""
    return await asyncio.to_thread(procesar_imagen, datos, lado_max=lado_max, calidad=calidad)
