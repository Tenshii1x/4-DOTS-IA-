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

## Rutas del agente (INT-004: ya publicadas y conectadas)

El frontend usa `POST /ai/cotizaciones/{id}/analizar` (multipart: `imagen`, `grupo_id`, `accion_id` opcional; una foto por llamada, máx. 2 por grupo y 6 por cotización), `POST /ai/cotizaciones/{id}/responder` (`accion_id`, `metodo`, `descripcion` o `peso_unitario_kg`), `POST /ai/cotizaciones/{id}/confirmar` (`inventario` completo devuelto por el servidor, `ids_eliminados`, `confirmado: true`), `GET /cotizaciones/{id}/estado` (fuente autoritativa del inventario, acciones y grupos) y `PUT /cotizaciones/{id}/traslado`. Cada operación nueva lleva una `Idempotency-Key` nueva; la misma solo se reutiliza para repetir exactamente la misma operación. Las respuestas por texto **no** envían fotos. Los mensajes al cliente salen de `error.codigo`. Detalle y límites: `docs/ai/INT-004-INTEGRACION-FRONTEND.md`. No hay datos de sustitución en el frontend: si el backend falla, se muestra el error.

## Límites actuales del panel

El backend provee listado, consumo, catálogos y vehículos, pero no ofrece ruta para editar preferencias, ni dashboard con series históricas o métricas comparativas. El panel muestra los datos que sí entrega la API y deja los campos no disponibles como desconocidos; no presenta valores de demostración.

Las rutas del panel protegidas usan `X-Panel-Token`. El frontend ofrece una pantalla de acceso y valida el token contra la API. El backend actual usa una clave compartida (`PANEL_TOKEN`), no ofrece registro de cuentas ni recuperación de contraseña. Si no se define `PANEL_TOKEN`, el backend responde 503 y el frontend explica cómo habilitarlo. Para registro e identidades individuales, el backend debe implementar autenticación y persistencia de usuarios.
