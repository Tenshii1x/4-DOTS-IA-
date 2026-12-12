# Cotiza Carga · Flow v2

La entrega es `out/cotiza-carga-flow.mp4`. Dura 84 segundos. La primera versión queda en `out/cotiza-carga-flow_v1.mp4`. No ejecutar el exportador antiguo de LEEME_v1.md sobre la v2.

Todos los comandos se ejecutan en CMD desde `docs\p4-producto-demo\video_flow`. Se necesitan Python 3, Pillow, Segoe UI, ffprobe y FFmpeg con vidstab. Los archivos son UTF-8. El montaje funciona sin internet con el material incluido.

## Cambiar la voz

1. Revisar [la referencia](voz_lucia_referencia.wav). Son 11,66 s de los clips 01 y 09 sin música añadida, con filtro de graves, reducción de ruido y nivelación. Se conservan las pausas de Lucía.
2. En ElevenLabs ir a Voices → + → Instant Voice Clone. Subir el WAV, nombrar la voz y confirmar derechos y consentimiento solo si se cuenta con ellos. Guardar. La [guía de ElevenLabs](https://elevenlabs.io/docs/eleven-creative/voices/voice-cloning/instant-voice-cloning) recomienda al menos un minuto. Si el parecido es insuficiente o no se puede usar el clon, elegir una voz latina parecida.
3. En Text to Speech generar las [17 frases](voz/FRASES_ELEVENLABS.md) por separado con la misma voz y el mismo modelo. Guardarlas en `montaje/voz/elevenlabs/` como 01.mp3 a 17.mp3. Revisar especialmente «Cotiza Carga», el precio y «pe de efe».
4. Ejecutar una sola vez

```bat
python montaje\v2.py --voz
```

Si falta una frase o exige acelerar más del 18 %, se conserva el MP4 anterior. Para forzar la narración provisional usar `python montaje\v2.py --guia`. El comando `--voz` reutiliza la imagen actual en caché. El comando normal detecta los MP3 de ElevenLabs y vuelve a montar la imagen.

La guía usa Camila de Perú en todas las escenas. Las tomas habladas 01 y 09 se reservaron para la referencia. La primera toma muestra a Lucía pensando y la última la muestra sonriendo. Para regenerar las guías ausentes se requiere Edge TTS e internet y se ejecuta `python montaje\guia_v2.py`. Si cambia un texto, retirar primero el MP3 correspondiente de voz/guia_v2.

## Reemplazar el recorrido

Sustituir `montaje/recorrido_v2.mp4` por un H.264 horizontal de 1920 × 1080, 30 fps constantes, 1500 cuadros, 50 s, sin audio. La entrada lleva ya la composición completa del recorrido. Conservar las siguientes marcas relativas al comienzo del archivo. La app entra en el segundo 14 del montaje.

| Segundos | Acción |
|---|---|
| 0–5 | Sala, foto y análisis |
| 5–11 | Sofá, lámpara y seis cajas |
| 11–17 | Pregunta sobre el contenido |
| 17–23 | Respuesta |
| 23–28 | Revisión de cantidades |
| 28–34 | Volumen y peso |
| 34–39 | Vehículo y ayudante |
| 39–44 | Rango de precio |
| 44–47 | Descargar PDF y solicitar |
| 47–50 | Confirmación con código |

Si cambian las cifras del despliegue, actualizar el guion y esas pistas. Al terminar ejecutar

```bat
python montaje\v2.py
```

## Reconstruir el ejemplo

El recorrido provisional muestra el frontend real de P3 con mock.mjs y datos de ejemplo. Se muestra la descarga y el pedido. El PDF de prueba solo es un marcador y no se abre. Las capturas PNG de 1170 × 2532 están en `../grabacion/app_real/out_flow3/control/`. Para repetir la captura local con Playwright y el frontend instalado se puede ejecutar `node ../grabacion/app_real/flow3.mjs`. No toca las capturas de la v1.

Para regenerar las tarjetas desde esos PNG y estabilizar los clips originales, ejecutar `python montaje\v2.py --todo --tarjetas`. Esto sobrescribe recorrido_v2.mp4. Guardar aparte cualquier recorrido desplegado antes de hacerlo. Los recortes se definen en tarjetas_v2.py.

## Verificación y música

Cada exportación comprueba el formato, decodifica todo el MP4 y genera diez JPG en out/control_v2 y un informe out/ffprobe_v2.json. [Crédito y licencia musical](MUSICA.md). La vista previa se comprime aparte y no se actualiza con el cambio de voz.
