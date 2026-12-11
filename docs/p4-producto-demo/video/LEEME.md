# Video de presentación — Cotiza Carga (4 DOTS IA)

Plantilla del video de 2:00 para el Deskathon de Pasho (entrega sábado 13/12).
Hecho con Remotion (React) + 3D. 1920×1080, 30 fps.

| Tiempo | Bloque | Qué se ve |
|---|---|---|
| 0:00–0:18 | Problema | Título, 3 dolores, casa y camión en 3D (o `clips/problema.mp4`) |
| 0:18–0:35 | Solución | Frase de pitch, 6 pasos como chips, muebles volando al camión (o `clips/solucion.mp4`) |
| 0:35–1:35 | Recorrido | Celular 3D con `recorrido.mp4` en la pantalla + rótulos (los de decisión dicen «El agente decidió») |
| 1:35–1:50 | Impacto | 3 productos y quién paga + «También como panel en Deska» |
| 1:50–2:00 | Cierre | Cotiza Carga, frase de pitch, 4 DOTS IA |

Los tiempos salen del archivo de textos, no del código.

## A. Poner los archivos (lo único obligatorio es `recorrido.mp4`)

1. Copia la grabación del sistema a `public/recorrido.mp4` (60 segundos; vertical u horizontal).
2. Opcional: `public/clips/problema.mp4` y `public/clips/solucion.mp4` (fondos de los primeros bloques).
3. Opcional: `public/voz.mp3` (voz en off) y `public/musica.mp3` (música, suena bajito).
4. Corre `npm run preparar`. Te muestra `[OK]` o `[falta]` para cada archivo.

Si falta `recorrido.mp4`, el celular muestra el aviso «Aquí va el recorrido del sistema (60 s)». Así sabes que falta.

## B. Cambiar los textos

1. El equipo de textos escribe `docs/p4-producto-demo/textos/rotulos.json`.
2. Corre `npm run sync-textos`. Lo copia a `src/contenido/rotulos.json` (si el JSON está roto o le falta un bloque, avisa y no copia nada).
3. También puedes editar a mano `src/contenido/rotulos.json`:
   - `bloques[].inicio_s` / `fin_s`: cuándo empieza y termina cada bloque (en segundos).
   - `rotulos_recorrido`: tarjetas del recorrido. Sus tiempos cuentan **desde el inicio del recorrido** (0 = 0:35 del video). `"tipo": "decision"` lleva el distintivo naranja «El agente decidió»; `"paso"`, el verde.
   - `subtitulos_voz`: subtítulos de abajo, con tiempos **desde 0:00**. Deben coincidir con `voz.mp3`.
   - Los textos de ejemplo (por ejemplo «11.8 m³») son de muestra: cámbialos por los del caso real.

## C. Ver el video (vista previa)

1. Abre una terminal en esta carpeta (`docs/p4-producto-demo/video`).
2. Solo la primera vez: `npm install`.
3. Corre `npm run studio`. Se abre el navegador en http://localhost:3000.
4. Elige `CotizaCarga` (el video completo) o uno de la carpeta `Bloques`.
5. En el panel derecho puedes apagar los subtítulos (`mostrarSubtitulos`) y subir o bajar la música (`volumenMusica`).

## D. Sacar el MP4

1. Prueba rápida (mitad de tamaño, para revisar): `npm run render:prueba` → `out/cotiza-carga-prueba.mp4`.
2. Versión final: `npm run render` → `out/cotiza-carga.mp4`.
3. La PC tiene 7.6 GB de RAM: cierra Chrome y otros programas pesados antes de la versión final. Los scripts ya usan solo 2 procesos (`--concurrency=2`). Puede tardar 15–30 minutos.
4. Para sacar una foto de un momento: `npx remotion still CotizaCarga out/foto.png --frame=1305` (frame = segundo × 30).

## Notas

- Necesita internet al renderizar (descarga las fuentes Space Grotesk e Inter de Google Fonts).
- El video del celular va sin sonido: el audio del video sale solo de `voz.mp3` y `musica.mp3`.
- Si el recorrido dura más de 60 s se corta; si dura menos, se queda en el último cuadro.
- Duración máxima: 2:00 (3600 frames). Si `duracion_total_s` es mayor, se corta en 2:00.
- `.gitignore` deja fuera `node_modules/`, `out/` y los MP4 de render. Los clips de `public/` sí se pueden subir, pero pesan: mejor compartirlos por Drive.
