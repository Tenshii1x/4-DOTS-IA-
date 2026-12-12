# Cotiza Carga · entrega de 98 segundos

Desde video_flow, en CMD, con Python 3, Pillow, Segoe UI, ffmpeg y ffprobe en PATH. Los archivos de texto son UTF-8. La exportación completa no necesita internet ni leer video_v2.

```bat
python montaje\exportar.py
```

Se regeneran out/cotiza-carga-flow.mp4 y ocho JPG de out/control. El MP4 anterior se sustituye al terminar. La caché se puede reconstruir con el comando completo.

## Sustituir el recorrido

Reemplazar únicamente montaje/recorrido.mp4. El comando anterior toma el caso 3 del provisional de 54 s. Si se conserva su cronología y encuadre vertical de 780 × 1688, el mismo comando sirve. Para una nueva grabación continua de 50 s ya editada con los tiempos de abajo, usar en cambio

```bat
python montaje\exportar.py --continuo
```

| Segundos del archivo continuo | Pantalla |
|---|---|
| 0–5 | Sala y foto |
| 5–11 | Análisis |
| 11–16 | Inventario ×6 |
| 16–22 | Pregunta de cajas |
| 22–26 | Descripción |
| 26–29 | Cantidades confirmadas |
| 29–35 | Volumen y peso finales |
| 35–40 | Vehículo y ayudante |
| 40–45 | Tarifa |
| 45–47 | Descargar PDF y solicitar |
| 47–50 | Código visible |

Cada ampliación toma una muestra al 60 % de su tramo en modo continuo. Si cambia el diseño, revisar las ampliaciones. En montaje/app.py, plan indica duración, inicio y fin de fuente, segundo de muestra, rectángulo (izquierda, arriba, derecha, abajo sobre 390 × 844), sección y título. Para otros tiempos editar esos valores y ejecutar sin --continuo. Mantener 50 s de duración total. El recorrido provisional muestra el botón de descarga, sin abrir el documento. La interfaz original dice «1 personas» y usa punto decimal. Se conservó intacta.

## Sustituir la voz

En montaje/voz sobrescribir los MP3 con los de ElevenLabs sin cambiar nombres. El primer número es la fila de narración de GUION_RECOMENDADO.md y el segundo la frase. Se usan 02–04, alt5-1, alt6-1, alt6-2 y 07–17. Los alt corresponden a la variante sin rechazo por luz del final del guion. Los originales 05 y 06 también están generados. Añadir --luz solo si el recorrido ya muestra el rechazo y se actualizan sus encuadres y títulos. Las voces 01 y 18 vienen de Flow y se conservan sincronizadas.

Para cambiar solo audio con la caché de video presente, ejecutar

```bat
python montaje\exportar.py --voz
```

El exportador recorta silencio exterior, nivela y ajusta el ritmo al espacio disponible. Revisar si imprime factores muy superiores a 1. Las guías son es-PE-CamilaNeural de Edge TTS. No hay música.

## Tomas de Flow

| Tiempo | Archivo identificado por prefijo |
|---|---|
| 00–08 | Woman_speaking_in_documentary_shot |
| 08–12 | Van_and_sofa_on_sidewalk |
| 12–16 | Woman_looking_at_phone |
| 16–22 | Woman_lowering_phone |
| 22–72 | recorrido.mp4 |
| 72–76 | Documentary_shot_of_parked_vehicles |
| 76–80 | Mover_aligning_carton_in_room |
| 80–84 | Documentary_shot_of_living_room |
| 84–88 | Woman_raising_eyes_and_smiling |
| 88–94 | Woman_speaking_to_camera |
| 94–98 | Logos de montaje/marca |

Mantener los nueve MP4 en clips sin añadir otros. El montaje usa su orden alfabético.
