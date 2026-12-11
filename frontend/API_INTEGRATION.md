# Integración del frontend con el backend

El frontend conserva modo demostración (`VITE_API_MODE=mock`) y un adaptador HTTP único en `src/api.ts`. Cambiar a `VITE_API_MODE=api` y configurar `VITE_API_BASE_URL` para conectar la API. El frontend no recibe ni almacena `OPENROUTER_API_KEY` ni otras claves de proveedores.

## Rutas de IA acordadas por el equipo

Las tres rutas confirmadas son relativas a la base `/api`:

| Método | Ruta | Uso |
| --- | --- | --- |
| `POST` | `/ai/cotizaciones/{id}/analizar` | Fotos iniciales y área. Respuesta con inventario detectado y datos del intento de IA. |
| `POST` | `/ai/cotizaciones/{id}/responder` | Información adicional: descripción, peso o fotos. Debe devolver el inventario completo consolidado. |
| `POST` | `/ai/cotizaciones/{id}/confirmar` | Confirmaciones del usuario; cada acción de cantidad usa `confirmar_cantidad`. |

En operaciones de IA el cliente manda `Idempotency-Key` y `X-Client-Action-ID` con el mismo UUID estable entre reintentos de la misma acción. El backend debe deduplicar o recuperar esa acción. El identificador de solicitud de cotización (`id`) es distinto de `request_id`/`intento_id` de 32 caracteres hexadecimales que registra el backend como intento de IA. La interfaz mantiene una acción ambigua en su paso actual para que el reintento reutilice la misma clave.

El contexto del equipo no especificó los nombres definitivos de todos los campos del body. La implementación propone `fotos`, `area`, `tipo_respuesta`, `descripcion`, `peso_aproximado_kg` y, para confirmar, `{ "acciones": [{ "accion": "confirmar_cantidad", "objeto_id": "…", "cantidad_confirmada": 2 }], "notas": "…" }`. Acordar esos nombres y el sobre exacto de respuesta con el responsable del backend antes de activar `api`.

## Contrato de inventario y consumo

El adaptador acepta nombres en español snake_case y aliases camelCase. Para cada objeto puede recibir referencia del catálogo, tipo de coincidencia, señal de aproximación, necesidad de revisión manual, confianza, grupo y evidencia. Una referencia aproximada o revisión manual se muestra al usuario y requiere aclaración antes del cálculo.

El endpoint `/responder` debe consolidar los objetos de las fotos anteriores y nuevas en servidor, preservar cantidades y confirmaciones previas y devolver el inventario completo. No sumar duplicados ni reemplazar el grupo con la última foto únicamente. La interfaz usa ese resultado completo.

El consumo de IA se muestra con procedencia: `costo_reportado_usd` es el costo reportado por el proveedor; `costo_estimado_usd` es un fallback estimado. Si no hay ninguno, queda `null` y la interfaz dice “Desconocido”; nunca se convierte en cero. `request_id` o `intento_id` identifica el intento del proveedor, no la cotización. La recuperación desde el registro JSONL y las reservas sin resultado son responsabilidad persistente del backend.

## Rutas restantes pendientes de confirmar

El contexto no define las rutas REST para crear solicitudes, cálculo, PDF, solicitud de servicio ni operaciones administrativas. El adaptador contiene una propuesta provisional para esas funciones: `POST /cotizaciones`, `GET /cotizaciones/{id}/calculo`, `GET /cotizaciones/{id}/pdf`, `POST /cotizaciones/{id}/solicitar-servicio`, `GET /admin/dashboard`, `GET /admin/solicitudes` y `PUT /admin/configuracion`. Confirmar o ajustar estas rutas y DTOs al integrar el backend. El acceso de administrador aún requiere protección de autenticación en esa fase final.

## Docker y configuración

`docker-compose.yml` arranca solo el servidor de desarrollo del frontend; no incorpora servicio backend. El backend debe mantener `OPENROUTER_API_KEY` únicamente en su entorno, configurar `AI_*` allí y montar un volumen persistente para `AI_USAGE_LOG`. No incluir credenciales en variables `VITE_*`, pues se exponen al navegador.

## Cierre de integración (pendiente para el final)

Recuperar las ramas del proyecto, coordinar el orden de integración con sus responsables y validar contrato/rutas con el backend. Después ejecutar el recorrido real foto → reconocimiento → confirmación → cálculo → PDF, y proteger el panel administrador con autenticación. Este checkout no contiene el código del backend ni esas ramas, por lo que esos pasos siguen expresamente pendientes.
