# AI-009.A — Validación, configuración de OpenRouter y mensaje para P3

> Documento de coordinación. Sin credenciales: la clave solo vive en el entorno privado del backend.

## 1. Antes de probar (P2 / quien reinicie el backend)

La migración `5a1d0a9e0009` crea dos tablas (`ai_estados_grupo`, `ai_operaciones`); no toca tablas de P2. Hay **un solo head** de Alembic.

El `command` del backend en `docker-compose.yml` ya ejecuta `alembic upgrade head` al arrancar, así que **basta reiniciar solo el backend** (con `--reload` también recarga el código):

```bash
docker compose restart backend
docker compose exec backend alembic heads            # → 5a1d0a9e0009 (head)  (comprobación opcional)
docker compose exec backend alembic current          # → 5a1d0a9e0009 (head)
```

No cambian el compose, el Dockerfile ni los seeds (`python-multipart`, `Pillow` y `httpx` ya están en `requirements-ai.txt`).

## 2. Recorrido con curl (equivale a Postman: `POST` form-data con `grupo_id` y `imagen`)

```bash
B=http://localhost:8000/api
# 1. Crear una cotización
COT=$(curl -s -X POST $B/cotizaciones -H 'Content-Type: application/json' \
  -d '{"tipo_servicio":"mudanza","traslado":{"origen":"Origen","destino":"Destino","piso_origen":0,"piso_destino":1,"elevador_origen":false,"elevador_destino":false,"acceso":"normal"}}' \
  | python3 -c "import sys,json;print(json.load(sys.stdin)['cotizacion_id'])"); echo $COT

# 2. Primera fotografía (cualquier JPEG/PNG/WebP; con Mock el contenido no importa, pero cada foto debe ser DISTINTA)
curl -i -X POST $B/ai/cotizaciones/$COT/analizar -H "Idempotency-Key: foto-0001-abcd" -H "X-Client-Action-ID: foto-0001-abcd" \
  -F grupo_id=sala-01 -F imagen=@foto1.jpg

# 3. Estado persistido (inventario, acciones, intentos del grupo)
curl -s $B/cotizaciones/$COT/estado | python3 -m json.tool | head -60

# 4. Segunda fotografía del MISMO grupo (otra imagen y otra clave)
curl -i -X POST $B/ai/cotizaciones/$COT/analizar -H "Idempotency-Key: foto-0002-abcd" -F grupo_id=sala-01 -F imagen=@foto2.jpg

# 5. La tercera se rechaza (409 limite_de_fotos) sin llamar al proveedor
curl -i -X POST $B/ai/cotizaciones/$COT/analizar -H "Idempotency-Key: foto-0003-abcd" -F grupo_id=sala-01 -F imagen=@foto3.jpg

# 6. Repetir una solicitud con la misma clave: 200 con la cabecera «Idempotent-Replayed: true» y sin efectos
curl -i -X POST $B/ai/cotizaciones/$COT/analizar -H "Idempotency-Key: foto-0001-abcd" -F grupo_id=sala-01 -F imagen=@foto1.jpg

# 7. Consumo simulado (requiere el token del panel: PANEL_TOKEN del .env, en la cabecera X-Panel-Token)
curl -s "$B/consumo-ia/eventos?cotizacion_id=$COT" -H "X-Panel-Token: $PANEL_TOKEN" | python3 -m json.tool
curl -s "$B/consumo-ia?cotizacion_id=$COT" -H "X-Panel-Token: $PANEL_TOKEN"
```

Resultados esperados con Mock: paso 2 → `200`, `X-Simulado: true`, `X-Fotos-Usadas: 1`, `X-Fotos-Restantes: 1`, estado `awaiting_information` (cuatro líneas; las cajas cerradas con peso `null` y una pregunta de contenido); paso 4 → `X-Fotos-Usadas: 2` y el inventario consolidado del grupo; paso 5 → `409 limite_de_fotos`; paso 6 → `200` + `Idempotent-Replayed: true`; paso 7 → dos eventos `simulado: true`, `proveedor: mock`, `estado: ok` y `real.llamadas = 0`.

Otros: foto corrupta o no imagen → `422` (`imagen_corrupta`, `imagen_formato_no_admitido`); cotización inexistente → `404`; cotización calculada o completada → `409 estado_incompatible`; misma clave con otra foto → `409 clave_reutilizada`; séptima foto de la cotización → `409 limite_fotos_cotizacion`.

En Postman: método POST, URL `{{base}}/api/ai/cotizaciones/{{cotizacion_id}}/analizar`, pestaña *Body → form-data* con `grupo_id` (Text) e `imagen` (File), y las cabeceras `Idempotency-Key` / `X-Client-Action-ID` con el mismo valor (≥ 8 caracteres).

## 3. Pruebas que debe ejecutar P1 (independientes)

```bash
# Suite aislada (entorno de IA, sin PostgreSQL)
backend/.venv/bin/python -m pip check
timeout 120s backend/.venv/bin/python -m pytest -c experiments/ai/pytest.ini -q
# PostgreSQL REAL, dentro del contenedor (crean y borran SOLO sus propias cotizaciones; sin red ni claves)
docker compose exec backend python -m pytest app/ai_agents/tests_postgres -q -rs -p no:cacheprovider
# solo COR-014 (recepción ASGI y una llamada real por operación; transporte HTTP simulado, sin red)
docker compose exec backend python -m pytest app/ai_agents/tests_postgres/test_cor014.py -q -rs -p no:cacheprovider
docker compose exec backend python -m app.ai_agents.verificar_catalogo ; echo "código $?"
```

Esperado: 1206 aprobadas y 1 omitida (aisladas); 121 de PostgreSQL sin omisiones (39 anteriores + 49 del endpoint + 33 de COR-014); comprobador 13/13 y código 0.

## 4. Activar OpenRouter más adelante (NO activado)

La clave se configura **solo** en el `.env` privado del backend (nunca en el navegador, en Git ni en este documento). Variables exactas:

| Variable | Valor | Para qué |
|---|---|---|
| `AI_PROVIDER` | `openrouter` | proveedor del endpoint (hoy `mock`) |
| `AI_LAB_REAL_ENABLED` | `true` | interruptor de llamadas reales (sin él: `503 modo_real_deshabilitado`) |
| `OPENROUTER_API_KEY` | _(clave privada)_ | sin ella: `503 credenciales_ausentes` (no hay respaldo a Mock) |
| `AI_PRIMARY_MODEL` | p. ej. el valor por defecto del compose | modelo que usa el endpoint; debe estar en `AI_ALLOWED_MODELS` |
| `AI_MAX_CALLS_PER_QUOTE`, `AI_MAX_CONCURRENT_REQUESTS`, `AI_MAX_REQUESTS_PER_MINUTE`, `AI_REQUEST_TIMEOUT_S` | ya existen en el compose | límites de AI-004 (el tope de 6 llamadas por cotización se aplica además en PostgreSQL) |
| `AI_MAX_IMAGE_MB`, `AI_MAX_BODY_MB`, `AI_UPLOAD_TIMEOUT_S` | ya existen en el compose | archivo máximo, cuerpo HTTP máximo (por defecto imagen + 1 MB) y plazo total de recepción (COR-014.1) |
| `AI_MAX_RETRIES` | sin efecto en este endpoint | COR-014.2: el endpoint NO hace reintentos automáticos (una llamada real por operación) aunque valga 1; solo lo usa el laboratorio. Fuera de 0–1 → 503 `configuracion_invalida` |

`docker compose up -d backend` (o `restart backend`) tras cambiar el `.env`. Tras la primera prueba real revisar `/api/consumo-ia` (los eventos reales llevan `simulado: false`). El libro local de AI-005 (`AI_USAGE_LOG`, volumen `ai_usage`) sigue registrando el detalle de cada llamada real. `AI_MOCK_SCENARIO` (opcional, solo servidor) no está en el compose; para fijar un escenario Mock hay que añadirlo al entorno del backend.

## 5. Mensaje técnico para P3 (frontend; no se modificó ningún archivo)

Revisado `frontend/src/api.ts`. Lo que ya es compatible: URL `/ai/cotizaciones/{id}/analizar`, `grupo_id`, `Idempotency-Key` + `X-Client-Action-ID` con un `crypto.randomUUID()` por acción, lectura de `objetos` y `acciones_requeridas`.

Ajustes recomendados (ninguno bloquea las pruebas en Mock):

1. **Campo del archivo**: el contrato dice `imagen`; el frontend envía `fotos`. El backend acepta ambos para no bloquear, pero conviene pasar a `imagen` (`body.append('imagen', photo)`) y exactamente **un archivo por petición** (ya lo hace).
2. **Segunda fotografía del mismo grupo**: hoy `analyzePhotos` genera `grupo_id = zona-índice` (cada foto, un grupo distinto) salvo que se pase `groupId`. Para consolidar, la segunda foto de una habitación debe reutilizar el **mismo `grupo_id`** (máximo 2 por grupo, 6 por cotización; cambiar de grupo no reinicia el límite).
3. **`accion_id`**: cuando la foto responde a una `AccionRequerida` de tipo `otra_fotografia` (o con método `fotografia`), enviar su `id` en `accion_id`. Se valida que sea de esa cotización y grupo y que esté pendiente.
4. **Acciones sin `objeto_id`**: `otra_fotografia` es del grupo (`objeto_id: null`). `analysisInventory` solo asocia acciones con `objeto_id`; no debe descartar las demás ni tratarlas como error.
5. **Estado y calidad**: `estado` (`awaiting_information`, `awaiting_confirmation`, `manual_review`…) y `calidad` (`ok`/`repetir`) son independientes; mostrar la cámara por `acciones_requeridas` (D-09), no por `calidad`. Un grupo en `manual_review` ya no admite más fotografías.
6. **Reintentos e idempotencia**: usar una clave **nueva** por intento deliberado del usuario y **la misma** al reenviar la misma petición tras un corte de red. Si responde `409 operacion_en_curso` o `grupo_ocupado`, esperar `Retry-After` y reintentar con la **misma** clave; `409 resultado_desconocido` exige una clave nueva (el usuario decide).
7. **Errores** (formato P2 `{"error":{"codigo","mensaje","detalles"}}`): `429 limite_llamadas_cotizacion`/`reintentos_agotados`, `409 limite_de_fotos`/`limite_fotos_cotizacion`/`foto_ya_analizada`, `503/504 proveedor_*` (la foto **no** se consumió; `detalles.fotos_restantes` lo indica), `413 imagen_demasiado_grande`.
8. **Identificadores de consumo**: la respuesta no incluye `request_id` ni `intento_id` (el contrato no los tiene); `usageFrom`/`requestId` quedarán vacíos. El consumo se lee en `/api/consumo-ia` (panel, con token).
9. Cabeceras informativas: `X-Fotos-Usadas`, `X-Fotos-Restantes`, `X-Simulado`.

## 6. Seguridad de recepción y reintentos (COR-014)

- El cuerpo de `/analizar` se limita mientras llega (413 `cuerpo_demasiado_grande` / 408 `tiempo_de_recepcion_agotado` / 400 `cliente_desconectado`), con o sin `Content-Length`. No se reserva nada ni se contacta al proveedor si falla. El frontend ya envía ≤ `AI_MAX_IMAGE_MB` por foto: no necesita cambios, solo mostrar estos errores.
- **Decisión temporal de MVP**: el endpoint no hace reintentos automáticos hacia OpenRouter (una llamada real por operación, una reserva CT-006 persistente por llamada). Tras un 502/503 o un timeout la persona decide reintentar y el frontend envía una **clave de idempotencia nueva**; el intento fallido cuenta en el tope de 6 llamadas por cotización. Se revisará cuando exista persistencia y registro CT-006 por cada llamada individual.

## 7. Limitaciones pendientes

- `/responder` y `/confirmar` (AI-009.B); el reintento del catálogo ya existe como función (`servicio.reenriquecer_pendientes`) pero aún no hay ruta que lo invoque.
- No hay endpoint de lectura del `EstadoGrupo` interno; el estado visible es el de P2 (`GET /api/cotizaciones/{id}/estado`).
- Un error de conexión previo al envío también se trata como resultado externo desconocido (conservador): la persona reintenta con clave nueva.
- No se probó contra el PostgreSQL de Docker ni contra OpenRouter real: se verificó con un PostgreSQL 16 desechable (puerto propio, fuera de Docker) y un doble sin red del proveedor.
- Fallos conocidos y ajenos a esta entrega en la suite de P2 (`backend/tests`): 8 pruebas de `test_catalogo.py` y `test_seed.py` esperan valores de seeds anteriores (p. ej. sofá 210×90×85 frente a 228×95×83; 3 vehículos frente a 4).
