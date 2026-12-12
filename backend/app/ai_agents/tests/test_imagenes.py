"""Procesamiento seguro de fotos (AI-004). Imágenes REALES generadas en memoria con Pillow; sin red ni disco."""

import asyncio
import io
import threading

import imagenes_prueba as gen
import pytest
from PIL import Image

from app.ai_agents import imagenes
from app.ai_agents.imagenes import ErrorImagen, procesar_imagen, procesar_imagen_async


def abrir(datos: bytes) -> Image.Image:
    return Image.open(io.BytesIO(datos))


def con_exif(orientacion=1, gps=False, ancho=64, alto=48, icc=False) -> bytes:
    img = gen.imagen_rgb(ancho, alto)
    exif = Image.Exif()
    exif[0x0112] = orientacion
    exif[0x010F] = "MarcaSecreta"  # Make
    exif[0x0131] = "SoftwareSecreto"
    if gps:
        g = exif.get_ifd(0x8825)
        g[1], g[2], g[3], g[4] = "N", (41.0, 23.0, 1.0), "E", (2.0, 10.0, 5.0)
    kw = {"exif": exif}
    if icc:
        kw["icc_profile"] = b"ICC_PROFILE_FALSO" + b"\x00" * 100
    b = io.BytesIO()
    img.save(b, "JPEG", **kw)
    return b.getvalue()


# --- formatos válidos ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("datos,formato", [(gen.jpeg(), "JPEG"), (gen.png(), "PNG"), (gen.webp(), "WEBP")])
def test_admite_jpeg_png_y_webp_y_devuelve_jpeg_rgb(datos, formato):
    r = procesar_imagen(datos)
    assert r.tipo_mime == "image/jpeg" and r.info.formato_original == formato and r.info.formato_final == "JPEG"
    salida = abrir(r.datos)
    assert salida.format == "JPEG" and salida.mode == "RGB" and salida.size == (64, 48)
    assert r.info.bytes_originales == len(datos) and r.info.bytes_finales == len(r.datos)
    assert (r.info.ancho_final, r.info.alto_final) == (64, 48) and r.info.tiempo_ms >= 0


def test_el_contenido_manda_no_la_extension_ni_el_mime():
    # un PNG "disfrazado" (el procesador solo ve bytes): se identifica como PNG
    assert procesar_imagen(gen.png()).info.formato_original == "PNG"


@pytest.mark.parametrize("datos", [b"", b"texto plano que no es imagen", b"GIF89a" + b"\x00" * 50,
                                   b"BM" + b"\x00" * 60, b"%PDF-1.4 " + b"\x00" * 50])
def test_formatos_no_admitidos(datos):
    with pytest.raises(ErrorImagen) as e:
        procesar_imagen(datos)
    assert e.value.codigo in {"imagen_vacia", "imagen_formato_no_admitido"}


def test_gif_real_no_se_admite():
    b = io.BytesIO()
    gen.imagen_rgb().save(b, "GIF")
    with pytest.raises(ErrorImagen) as e:
        procesar_imagen(b.getvalue())
    assert e.value.codigo == "imagen_formato_no_admitido"


def test_webp_animado_se_rechaza():
    b = io.BytesIO()
    gen.imagen_rgb().save(b, "WEBP", save_all=True, append_images=[gen.imagen_rgb(color=(0, 255, 0))], duration=50)
    with pytest.raises(ErrorImagen) as e:
        procesar_imagen(b.getvalue())
    assert e.value.codigo == "imagen_animada"


# --- corruptas y truncadas -------------------------------------------------------------------------------------


@pytest.mark.parametrize("formato,datos", [("jpeg", gen.jpeg(400, 300)), ("png", gen.png(400, 300)), ("webp", gen.webp(400, 300))])
def test_truncada_se_rechaza(formato, datos):
    with pytest.raises(ErrorImagen) as e:
        procesar_imagen(datos[: len(datos) // 2])
    assert e.value.codigo == "imagen_corrupta"


def test_corrupta_con_cabecera_valida_se_rechaza():
    datos = bytearray(gen.png(200, 200))
    datos[60:120] = b"\xde\xad\xbe\xef" * 15  # corrompe datos de píxeles/CRC
    with pytest.raises(ErrorImagen) as e:
        procesar_imagen(bytes(datos))
    assert e.value.codigo == "imagen_corrupta"


def test_solo_cabecera_jpeg_no_basta():
    with pytest.raises(ErrorImagen):
        procesar_imagen(b"\xff\xd8\xff\xe0" + b"\x00" * 64)  # lo que antes pasaba la validación por firma


def test_no_se_completan_imagenes_truncadas_con_gris():
    assert imagenes.ImageFile.LOAD_TRUNCATED_IMAGES is False


# --- EXIF, GPS y metadatos -------------------------------------------------------------------------------------


@pytest.mark.parametrize("orientacion,dim", [(1, (64, 48)), (3, (64, 48)), (6, (48, 64)), (8, (48, 64))])
def test_orientacion_exif_se_corrige(orientacion, dim):
    r = procesar_imagen(con_exif(orientacion))
    assert (r.info.ancho_final, r.info.alto_final) == dim
    assert abrir(r.datos).size == dim
    assert r.info.orientacion_corregida is (orientacion != 1)


def test_rotacion_exif_mueve_los_pixeles():
    # orientación 6: la foto se ve girada 90° en sentido horario; el cuadrante azul (arriba-izquierda) pasa a arriba-derecha
    salida = abrir(procesar_imagen(con_exif(6)).datos).convert("RGB")
    azul = salida.getpixel((salida.width - 5, 5))
    assert azul[2] > 150 and azul[0] < 90


def test_se_eliminan_exif_gps_icc_y_otros_metadatos():
    original = con_exif(6, gps=True, icc=True)
    assert b"MarcaSecreta" in original and b"ICC_PROFILE_FALSO" in original  # el fixture SÍ los lleva
    assert len(abrir(original).getexif().get_ifd(0x8825)) > 0
    r = procesar_imagen(original)
    salida = abrir(r.datos)
    assert len(salida.getexif()) == 0 and len(salida.getexif().get_ifd(0x8825)) == 0
    assert "exif" not in salida.info and "icc_profile" not in salida.info
    for rastro in (b"Exif", b"MarcaSecreta", b"SoftwareSecreto", b"ICC_PROFILE", b"http://ns.adobe.com/xap"):
        assert rastro not in r.datos
    assert r.info.metadatos_eliminados is True


def test_png_con_metadatos_de_texto_se_limpia():
    from PIL.PngImagePlugin import PngInfo
    meta = PngInfo()
    meta.add_text("Author", "PersonaPrivada")
    b = io.BytesIO()
    gen.imagen_rgb().save(b, "PNG", pnginfo=meta)
    assert b"PersonaPrivada" in b.getvalue()
    assert b"PersonaPrivada" not in procesar_imagen(b.getvalue()).datos


# --- conversión a RGB ------------------------------------------------------------------------------------------


@pytest.mark.parametrize("modo", ["RGBA", "LA", "L", "P", "1"])
def test_convierte_a_rgb(modo):
    assert abrir(procesar_imagen(gen.png(modo=modo)).datos).mode == "RGB"


def test_transparencia_se_compone_sobre_blanco():
    img = Image.new("RGBA", (40, 40), (255, 0, 0, 0))  # totalmente transparente
    b = io.BytesIO()
    img.save(b, "PNG")
    r, g, bl = abrir(procesar_imagen(b.getvalue()).datos).getpixel((20, 20))
    assert min(r, g, bl) > 240


def test_cmyk_jpeg_se_convierte():
    b = io.BytesIO()
    gen.imagen_rgb().convert("CMYK").save(b, "JPEG")
    assert abrir(procesar_imagen(b.getvalue()).datos).mode == "RGB"


def test_png_de_16_bits_se_convierte():
    b = io.BytesIO()
    Image.new("I;16", (30, 30), 40000).save(b, "PNG")
    assert abrir(procesar_imagen(b.getvalue()).datos).mode == "RGB"


# --- límites de dimensiones y píxeles --------------------------------------------------------------------------


def test_lado_excesivo_se_rechaza_con_la_cabecera_sin_decodificar(monkeypatch):
    b = io.BytesIO()
    Image.new("L", (imagenes.MAX_LADO_ENTRADA_PX + 1, 1)).save(b, "PNG")
    cargadas = []
    monkeypatch.setattr(Image.Image, "load", lambda self: cargadas.append(1))  # si decodificara, se vería
    with pytest.raises(ErrorImagen) as e:
        procesar_imagen(b.getvalue())
    assert e.value.codigo == "imagen_dimensiones_excesivas" and not cargadas


def test_pixeles_excesivos_se_rechazan_antes_de_decodificar(monkeypatch):
    datos = gen.png(64, 48)  # se genera ANTES de espiar `load` (guardar una imagen también la carga)
    monkeypatch.setattr(imagenes, "MAX_PIXELES_ENTRADA", 1000)
    cargadas = []
    monkeypatch.setattr(Image.Image, "load", lambda self: cargadas.append(1))
    with pytest.raises(ErrorImagen) as e:
        procesar_imagen(datos)  # 3072 px > 1000
    assert e.value.codigo == "imagen_pixeles_excesivos" and not cargadas


@pytest.mark.filterwarnings("ignore::PIL.Image.DecompressionBombWarning")
def test_bomba_de_descompresion_pequena_pero_enorme_se_rechaza():
    b = io.BytesIO()
    Image.new("1", (12000, 4500)).save(b, "PNG")  # 54 MP en unos pocos KB comprimidos
    assert len(b.getvalue()) < 100_000
    with pytest.raises(ErrorImagen) as e:
        procesar_imagen(b.getvalue())
    assert e.value.codigo in {"imagen_pixeles_excesivos", "imagen_dimensiones_excesivas"}


def test_la_salvaguarda_global_de_pillow_esta_activa():
    assert Image.MAX_IMAGE_PIXELS == imagenes.MAX_PIXELES_ENTRADA


# --- redimensionado --------------------------------------------------------------------------------------------


def test_redimensiona_a_1600_conservando_la_proporcion():
    r = procesar_imagen(gen.jpeg(3200, 2400))
    assert (r.info.ancho_final, r.info.alto_final) == (1600, 1200) and r.info.redimensionada


def test_foto_vertical_y_panoramica():
    assert (procesar_imagen(gen.jpeg(2400, 3200)).info.ancho_final, procesar_imagen(gen.jpeg(2400, 3200)).info.alto_final) == (1200, 1600)
    r = procesar_imagen(gen.png(4000, 1000))
    assert (r.info.ancho_final, r.info.alto_final) == (1600, 400)


def test_nunca_amplia():
    r = procesar_imagen(gen.jpeg(320, 200))
    assert (r.info.ancho_final, r.info.alto_final) == (320, 200) and not r.info.redimensionada


def test_lado_y_calidad_configurables():
    chica = procesar_imagen(gen.jpeg(1000, 500), lado_max=400, calidad=40)
    grande = procesar_imagen(gen.jpeg(1000, 500), lado_max=400, calidad=95)
    assert (chica.info.ancho_final, chica.info.alto_final) == (400, 200)
    assert chica.info.calidad_jpeg == 40 and len(chica.datos) < len(grande.datos)


def test_exactamente_en_el_limite_no_se_toca():
    assert not procesar_imagen(gen.jpeg(1600, 900)).info.redimensionada


# --- ejecución y privacidad ------------------------------------------------------------------------------------


def test_se_ejecuta_en_un_hilo_aparte_sin_bloquear_el_bucle(monkeypatch):
    hilos = []
    real = imagenes.procesar_imagen

    def espia(*a, **kw):
        hilos.append(threading.get_ident())
        return real(*a, **kw)

    monkeypatch.setattr(imagenes, "procesar_imagen", espia)

    async def main():
        latidos = 0

        async def latido():
            nonlocal latidos
            while True:
                latidos += 1
                await asyncio.sleep(0)

        tarea = asyncio.create_task(latido())
        r = await procesar_imagen_async(gen.jpeg(3000, 2000))
        tarea.cancel()
        return r, latidos

    r, latidos = asyncio.run(main())
    assert hilos and hilos[0] != threading.get_ident()
    assert latidos > 1 and r.info.ancho_final == 1600  # el bucle siguió girando mientras se procesaba


def test_no_escribe_nada_en_disco(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    procesar_imagen(gen.jpeg(800, 600))
    assert list(tmp_path.iterdir()) == []


def test_repr_no_vuelca_bytes_y_el_log_no_trae_datos(caplog):
    caplog.set_level("INFO", logger="ai_lab.imagen")
    r = procesar_imagen(gen.jpeg())
    assert "\\x" not in repr(r) and "b'" not in repr(r)
    registro = " ".join(rec.getMessage() for rec in caplog.records)
    assert "64x48" in registro and "JPEG" in registro  # dimensiones, formato, bytes y tiempo SÍ
    assert "ms" in registro


def test_errores_no_filtran_contenido():
    with pytest.raises(ErrorImagen) as e:
        procesar_imagen(b"SECRETO-DE-LA-FOTO" * 10)
    assert "SECRETO" not in e.value.mensaje
