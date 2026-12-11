# Grabación del recorrido (60 s) para el video

Hace el video que va dentro del **celular 3D** del video final. Hay dos formas: grabar la **app real** (cuando exista) o la **maqueta de respaldo** (ya funciona hoy).

## Una sola vez (ya está hecho en esta carpeta)

```
cd docs/p4-producto-demo/grabacion
npm i -D playwright
npx playwright install chromium
```
Necesitas también `ffmpeg` en el PATH (ya está).

## 1. Grabar la MAQUETA (plan B)

```
node maqueta/sincronizar.mjs      # copia los datos reales (casos, camiones, tarifas, fotos)
node grabar.mjs --maqueta         # graba ~60 s  →  out/recorrido_maqueta.mp4
node grabar.mjs --maqueta --copiar   # además lo copia a video/public/recorrido.mp4
```
- Corre `sincronizar.mjs` **cada vez que cambien** los casos, las fotos o los seeds.
- Para verla tú, con clics: abre `maqueta/index.html` (doble clic). Con `?auto=1` avanza sola.
- Si aún no hay fotos en `casos_demo/fotos/`, muestra recuadros grises con el nombre. Cuando lleguen las fotos, vuelve a correr `sincronizar.mjs` y se ven solas.

## 2. Grabar la APP REAL

1. Levanta la app (ejemplo: `npm run dev`, queda en `http://localhost:5173`).
2. Abre `guion_recorrido.json` y **cambia los selectores** (todo lo marcado como ejemplo). Es una lista de pasos, uno por línea:

| Paso | Qué hace | Ejemplo |
|---|---|---|
| `goto` | abre una dirección | `{"accion":"goto","url":"/"}` |
| `click` | toca un botón (el círculo azul se mueve hasta él) | `{"accion":"click","selector":"button:has-text('Analizar')"}` |
| `fill` | escribe despacio en un campo | `{"accion":"fill","selector":"textarea","texto":"2 de ropa…"}` |
| `subir` | sube fotos al `<input type=file>` | `{"accion":"subir","selector":"input[type=file]","archivos":["docs/.../foto.jpg"]}` |
| `pausa` | espera (milisegundos) | `{"accion":"pausa","ms":3000}` |
| `scroll` | baja la pantalla | `{"accion":"scroll","y":400}` |
| `esperar` | espera a que aparezca un texto o botón (para esperar a la IA) | `{"accion":"esperar","selector":"text=Descargar PDF"}` |
| `marca_inicio` / `marca_fin` | lo que está entre las dos marcas es lo que queda en el MP4 | |

   - Cómo sacar un selector: en Chrome, clic derecho sobre el botón > Inspeccionar. Lo más fácil es el texto: `text=Confirmar` o `button:has-text('Confirmar')`.
   - Las rutas de fotos se leen desde la raíz del repo.
   - Meta: entre `marca_inicio` y `marca_fin` deben quedar **unos 60 s**. Ajusta las `pausa`.
3. Graba: `node grabar.mjs --url http://localhost:5173`
   - Para **ver** el navegador mientras graba: agrega `--headed`. Más lento y suave: `--lento 120`.
   - Si un paso falla, dice cuál (por ejemplo, un selector que no existe) y el MP4 queda cortado en ese punto.
4. Resultado: `out/recorrido.mp4`.

## 3. Llevarlo al video

```
node grabar.mjs --url http://localhost:5173 --copiar     # (o --maqueta --copiar)
```
Copia el MP4 a `docs/p4-producto-demo/video/public/recorrido.mp4`. Luego, en la carpeta `video/`: `npm run preparar` (debe decir `[OK]`) y renderiza. Si el MP4 dura más de 60 s, el video lo corta.

El MP4 sale vertical **780 × 1688** (celular a 2x), H.264, sin audio. Se captura a unos 18 cuadros reales por segundo y se entrega a 30 duplicando cuadros.

## Notas honestas
- **Cálculo de la maqueta:** en `docs/p4-producto-demo/verificar/` no hay una fórmula de referencia todavía, así que la maqueta calcula simple con los seeds: volumen = suma de medidas × cantidad + 15 % de margen; camión = el más chico donde caben volumen y peso; ayudantes = los base del camión; precio = tarifa base + 12 km × tarifa/km + ayudantes × 90 + piso sin elevador 30, con rango −10 % / +15 % redondeado a 10. **Si la app real da otro número, el de la app manda**: cambia la función `cotizar()` en `maqueta/index.html` o `SUPUESTOS` (km, piso).
- El código de seguimiento de la maqueta (`CC-7K4M92`) es de mentira. Todos los datos de objetos son de **referencia** (catálogo), no medidos.
- La carpeta `node_modules/` no se sube a git (tiene su `.gitignore`). `out/` sí se puede subir si quieres guardar el MP4.
