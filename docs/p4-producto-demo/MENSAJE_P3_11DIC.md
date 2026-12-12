# Mensaje para P3 (frontend) · 11/12 · listo para copiar

Hola, soy P4. Grabé el recorrido del video con su app real (rama `feature/frontend`), respondiendo las rutas del backend con los datos de muestra de los 3 casos, porque las rutas `/ai/.../analizar`, `/responder` y `/confirmar` aún no están publicadas. Se ve muy bien. Encontré 2 detalles:

1. **La pantalla de aclaración siempre dice «cajas cerradas».** En `src/App.tsx` líneas 279–280 el texto está fijo («Detectamos cajas cerradas… cuéntanos qué hay dentro» y «Tomar otra foto · Muestra el contenido de las cajas»). En el caso 2 (foto oscura del dormitorio, falta la mesa lateral) el agente pide **otra toma**, pero la app dice «cajas cerradas».
   Propuesta: armar el título y el texto con el motivo que manda el agente (por ejemplo, el `motivo` de la acción o la calidad `repetir`) y dejar «cajas cerradas» solo cuando el objeto sea una caja.
2. **«1 personas»** en Ayudantes (pantalla de cotización). Debería decir «1 persona» cuando es uno.

Si lo corrigen hoy, vuelvo a grabar en 5 minutos (`docs/p4-producto-demo/grabacion/app_real`, comando `npm run grabar`). ¡Gracias!
