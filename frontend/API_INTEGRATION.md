# Integración frontend/backend

El frontend usa `src/api.ts` y trabaja en modo API por defecto. Configuración local en `frontend/.env` o Docker Compose:

```env
VITE_API_BASE_URL=http://localhost:8000/api
VITE_API_MODE=api
```

No colocar `OPENROUTER_API_KEY` ni `PANEL_TOKEN` en variables `VITE_*`. La primera solo la necesita el backend. El frontend valida el token compartido del panel contra el endpoint protegido y lo conserva en `sessionStorage` hasta cerrar la pestaña.

## Endpoints existentes conectados

| Método | Ruta relativa a `/api` | Uso en frontend |
| --- | --- | --- |
| `GET` | `/tipos-servicio` | Opciones reales de servicio. |
| `GET` | `/catalogo?tipo_servicio=...` | Artículos para el inventario y panel de catálogo. |
| `GET` | `/vehiculos` | Vehículos del panel. |
| `POST` | `/cotizaciones` | Crea cotización con `tipo_servicio` y objeto `traslado` (`origen`, `destino`). |
| `GET` | `/cotizaciones/{id}/estado` | Estado e inventario persistidos. |
| `GET` | `/cotizaciones/{id}` | Resultado de cálculo (volumen, peso, vehículo, precio, PDF y caso). |
| `GET` | `/cotizaciones/{id}/pdf` | Descarga el PDF generado. |
| `POST` | `/cotizaciones/{id}/caso` | Registra o recupera el caso de una cotización completada. |
| `GET` | `/cotizaciones?limite=200` | Solicitudes del panel; requiere `X-Panel-Token`. |
| `GET` | `/consumo-ia` | Costos, tokens e intentos sin costo; requiere `X-Panel-Token`. |

## Rutas HTTP que faltan en el backend

La aplicación FastAPI de este checkout **no registra** estas rutas aunque los módulos del agente y los esquemas existen:

- `POST /ai/cotizaciones/{id}/analizar` para recibir fotos y persistir el análisis.
- `POST /ai/cotizaciones/{id}/responder` para resolver las acciones pendientes.
- `POST /ai/cotizaciones/{id}/confirmar` para guardar y confirmar el inventario.

El frontend permite varias habitaciones/áreas y varias imágenes por área. Envía cada foto al endpoint de análisis con un identificador de grupo distinto para conservar la procedencia. Para una aclaración por foto, la interfaz limita la carga a una imagen, según el contrato de una foto por solicitud. Se verificó la lista publicada por `/openapi.json`; sin estas rutas no se puede completar desde el navegador fotografía → reconocimiento → aclaraciones → confirmación → cálculo. Si responde 404, el frontend identifica la ruta que falta. No hay datos de sustitución en el frontend.

El esquema backend de confirmación es `{ "inventario": [...], "confirmado": true }`. Cada objeto sigue CT-002, con `medidas_cm`, origen de medidas/peso y `requiere_revision`. Responder aclaraciones usa `RespuestaAccion` (`accion_id`, `metodo`, `descripcion` o `peso_unitario_kg`). El análisis debe guardar grupos, resultados y eventos de consumo en los servicios persistentes existentes. El frontend no debe fingir una respuesta exitosa si el endpoint falta.

## Límites actuales del panel

El backend provee listado, consumo, catálogos y vehículos, pero no ofrece ruta para editar preferencias, ni dashboard con series históricas o métricas comparativas. El panel muestra los datos que sí entrega la API y deja los campos no disponibles como desconocidos; no presenta valores de demostración.

Las rutas del panel protegidas usan `X-Panel-Token`. El frontend ofrece una pantalla de acceso y valida el token contra la API. El backend actual usa una clave compartida (`PANEL_TOKEN`), no ofrece registro de cuentas ni recuperación de contraseña. Si no se define `PANEL_TOKEN`, el backend responde 503 y el frontend explica cómo habilitarlo. Para registro e identidades individuales, el backend debe implementar autenticación y persistencia de usuarios.
