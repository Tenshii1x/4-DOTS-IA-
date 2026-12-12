# Recorrido de la app real

Desde esta carpeta, ejecuta `npm run grabar`. Requiere Playwright instalado desde `grabacion/` y `ffmpeg`/`ffprobe` en PATH. El comando inicia Vite en el frontend de P3, usa un solo Chromium y crea `out/recorrido_app_real_54s.mp4` y las capturas en `out/control/`.

## Qué se simula y qué es real

La UI, validaciones, pasos, formularios y acciones son el frontend real de P3 en `C:\Users\Usuario\Projects\4-DOTS-IA-frontend-demo\frontend`; este flujo no modifica sus fuentes. Por defecto Playwright intercepta `/api` con `mock.mjs`, que usa el inventario de `casos_demo/inventario_referencia.csv`, simula el análisis, las demoras, el cálculo tarifario, un PDF mínimo y el código del caso. Las rutas y tiempos del viaje no son una inferencia real del agente.

Cuando P1/P2/P3 terminen y la API esté lista, vuelve a grabar contra el backend real en un solo comando: `npm run grabar -- --api=https://URL-BASE/api`. El argumento configura `VITE_API_BASE_URL` y omite la intercepción del mock. Sustituye la URL por la base publicada, verifica que estén disponibles `/tipos-servicio`, `/catalogo`, `/cotizaciones`, `/ai/cotizaciones/{id}/analizar`, `/responder`, `/confirmar`, `/cotizaciones/{id}`, `/pdf` y `/caso`.

## Casos y limitaciones visibles

Cada caso calcula volumen/peso desde las medidas estimadas del CSV y aplica las tarifas de `grabacion/maqueta/datos`. La referencia acordada para los tres es camioneta de caja de 10 pies, 1 ayudante y USD 250–330. En el caso 3 se muestran 2,53 m³ y 197 kg. El caso 2 usa la foto oscura de la toma 1 y la foto clara de la toma 2.

La versión actual de P3 aún muestra “Detectamos cajas cerradas” como motivo fijo en el caso 2, aunque el mock devuelve la pregunta específica sobre la mesa lateral. `src/App.tsx` no lee ni presenta `motivo` o `pregunta` en ese estado; por eso el recorrido conserva el texto fijo. P3 debe conectar el motivo del análisis a esa pantalla.

El PDF generado por el mock es un archivo mínimo de demostración, no el documento final del backend. El MP4 es una pre-versión: se debe volver a grabar cuando P1/P2/P3 hayan terminado.
