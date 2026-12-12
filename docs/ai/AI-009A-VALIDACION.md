

## 10. COR-015.1 — identificadores y eliminación explícita

**Contrato de `POST /api/ai/cotizaciones/{id}/confirmar`** (cambio compatible hacia atrás salvo la eliminación por omisión):
```json
{"inventario":[ {"id":"obj-001", …objeto completo…}, {"nombre":"Pecera","cantidad":1,"grupo_id":"sala", …objeto nuevo SIN id (o id null)…} ],
 "ids_eliminados":["obj-004"],   // opcional, por defecto []
 "confirmado":true}
```
**Reglas**: `id` solo de objetos que el servidor ya devolvió para ESTA cotización; los nuevos, sin `id` (el servidor los asigna; no se inventan ids); un objeto que la persona quitó → fuera de `inventario` y su id en `ids_eliminados`; un objeto existente omitido sin listarlo se rechaza; el mismo id no puede estar a la vez en ambas listas ni repetirse. Quitar es posible aunque el objeto tenga datos del usuario.

**Errores (HTTP 422, formato `{"error":{"codigo","mensaje","detalles"}}`)**:
| código | cuándo | detalles |
|---|---|---|
| `identificadores_invalidos` | id desconocido/ajeno/vacío o duplicado en `inventario`; id desconocido o duplicado en `ids_eliminados`; id en ambos | `problemas[]: {tipo, id, nombre?, motivo}` con `tipo` = `id_desconocido` \| `id_duplicado` \| `id_eliminado_desconocido` \| `id_eliminado_duplicado` \| `id_en_inventario_y_eliminado` |
| `confirmacion_degrada_datos` | objeto existente omitido sin estar en `ids_eliminados` (campo `id`), o las reglas de datos de COR-015 | `objetos[]: {objeto_id, nombre, campo, motivo, valor_actual}` |

Sin efectos en ningún rechazo (inventario, acciones, estado, agente, consumo, PDF, caso) y la clave de idempotencia queda libre para reenviar el cuerpo corregido; `ids_eliminados` forma parte de la identidad de la solicitud.

**Para P3**: (1) enviar siempre todos los objetos existentes con su `id` del servidor; (2) si la persona borra una línea, quitarla de `inventario` y añadir su id a `ids_eliminados`; (3) las líneas nuevas van sin `id` (no generar ids `obj-…` en el cliente: se rechazan); (4) ante 422 recargar el estado del servidor y mostrar `detalles`.

**Validación**: igual que la sección 9 (el contador esperado de la suite combinada PostgreSQL es ahora **496**; aislada 1207 + 1 omitida; catálogo 13/13).
