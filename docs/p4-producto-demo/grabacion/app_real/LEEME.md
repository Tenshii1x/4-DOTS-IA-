# Recorrido de la app real

Desde esta carpeta, ejecutar `npm run grabar`. Requiere las dependencias Playwright instaladas en `grabacion/` y `ffmpeg` disponible en PATH. Inicia Vite en el frontend de P3, abre un único Chromium y guarda videos y capturas en `out/`.

## Qué se simula y qué es real

La UI, validaciones, pasos, formularios y acciones son el frontend real de P3, cargado desde `C:\Users\Usuario\Projects\4-DOTS-IA-frontend-demo\frontend`; el script no escribe ahí. Playwright intercepta las llamadas `/api` y responde con el contrato de `src/api.ts`. El contenido del inventario sale de `casos_demo/inventario_referencia.csv`; descripciones y flujo de fotos salen de `escenarios.json`. Se simulan una espera de ~0.9–1.4 s, el cálculo, el PDF de muestra y el identificador del caso. El PDF devuelto es un PDF mínimo de demostración, no el documento final del backend.

El cálculo de volumen y peso parte de las medidas y pesos estimados del CSV. Camión, ayudantes y rango de USD 250–330 se muestran como la referencia acordada para la voz de demo; las rutas/tiempos y el recorrido son simulados, no hay inferencia real del agente. La app de P3 siempre rotula como cajas una aclaración pendiente: en el caso 2 ese texto no describe la cama/foto oscura. Es una limitación visual del frontend.

## Backend real

Cuando el backend publique todas las rutas que consume `src/api.ts`, quitar `page.route(..., mockRoute)` en `run.mjs` y configurar `VITE_API_BASE_URL` para que apunte a la URL real (en el script, reemplazar `http://mock.local/api` al arrancar Vite). Mantener `page.route` eliminado para que las solicitudes lleguen al servidor real. Confirmar antes que estén disponibles `/tipos-servicio`, `/catalogo`, `/cotizaciones`, `/ai/cotizaciones/{id}/analizar`, `/responder`, `/confirmar`, `/cotizaciones/{id}`, `/pdf` y `/caso`.
