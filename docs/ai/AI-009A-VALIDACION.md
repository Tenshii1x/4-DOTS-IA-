# AI-009.A — Validación, configuración de OpenRouter y mensaje para P3

> Documento de coordinación. Sin credenciales: la clave solo vive en el entorno privado del backend.
>
> **Regla documental (DOC-001)**: las correcciones futuras PRESERVAN el histórico y solo añaden una sección nueva o actualizan la que corresponde; nunca se sustituye un documento completo. Las secciones 1–7 describen la entrega AI-009.A (histórico, marcadas donde el contrato posterior las supera); las secciones 8–11 son INT-002, COR-015, COR-015.1 y COR-016 (vigentes) y la 12 explica la restauración de este archivo.

## 1. Antes de probar (P2 / quien reinicie el backend)

> *Histórico (AI-009.A).* Tras INT-002 el head vigente es `b7e41c2d9f10` (unión con la migración de P2 `874901d0481d`): ver §8.1.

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

Esperado (histórico, AI-009.A): 1206 aprobadas y 1 omitida (aisladas); 121 de PostgreSQL sin omisiones (39 anteriores + 49 del endpoint + 33 de COR-014); comprobador 13/13 y código 0.

> **Vigente tras INT-002 … COR-016**: aislada 1207 aprobadas y 1 omitida; combinada PostgreSQL de P1 + `backend/tests` de P2: 502 (`app/ai_agents/tests_postgres tests`); comprobador 13/13. Procedimiento con base desechable en §9.

## 4. Activar OpenRouter más adelante (NO activado)

> *Histórico (AI-009.A).* «No activado» describe el estado de esa entrega. Posteriormente, sobre INT-002 y con la configuración de esta sección aplicada en el entorno privado del backend, se realizaron **tres análisis reales exitosos mediante OpenRouter** y se procesaron **dos aclaraciones** (`/responder`) también con éxito. La validación visual completa hasta el PDF sigue pendiente. El procedimiento y las variables de abajo siguen vigentes.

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

> *Histórico (AI-009.A).* Lo que contradiga las secciones 8–11 queda superado por ellas; en particular el punto 8 (ya no es cierto que la respuesta no incluya `request_id`: `AnalisisFoto` lo incluye, y puede ser `null`) y todo lo relativo a `/responder` y `/confirmar` (payloads exactos en §8.4, §9 y §10).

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

> *Histórico (AI-009.A).* Superado por INT-002: `/responder` y `/confirmar` ya existen (§8) y los fallos de seeds de P2 de la última viñeta se resolvieron al integrar los seeds nuevos.

- `/responder` y `/confirmar` (AI-009.B); el reintento del catálogo ya existe como función (`servicio.reenriquecer_pendientes`) pero aún no hay ruta que lo invoque.
- No hay endpoint de lectura del `EstadoGrupo` interno; el estado visible es el de P2 (`GET /api/cotizaciones/{id}/estado`).
- Un error de conexión previo al envío también se trata como resultado externo desconocido (conservador): la persona reintenta con clave nueva.
- No se probó contra el PostgreSQL de Docker ni contra OpenRouter real: se verificó con un PostgreSQL 16 desechable (puerto propio, fuera de Docker) y un doble sin red del proveedor.
- Fallos conocidos y ajenos a esta entrega en la suite de P2 (`backend/tests`): 8 pruebas de `test_catalogo.py` y `test_seed.py` esperan valores de seeds anteriores (p. ej. sofá 210×90×85 frente a 228×95×83; 3 vehículos frente a 4).

## 8. INT-002 — validar el flujo completo (foto → aclaración → confirmación) desde Docker

### 8.1 Preparación (la hace P1/P2; el Docker de trabajo no se tocó en esta tarea)

```bash
git switch feature/integracion-mvp                      # con el merge ya confirmado por P1
docker compose up -d --build backend                    # el `command` ejecuta `alembic upgrade head` (aplica 5a1d0a9e0009 → 874901d0481d → b7e41c2d9f10)
docker compose exec backend alembic heads               # → b7e41c2d9f10 (head)   (un único head)
docker compose exec backend alembic current             # → b7e41c2d9f10 (head)
docker compose exec backend python -m app.seed          # solo si el catálogo no está cargado (idempotente)
```

### 8.2 Pruebas automáticas (sin red ni claves)

```bash
backend/.venv/bin/python -m pip check
timeout 120s backend/.venv/bin/python -m pytest -c experiments/ai/pytest.ini -q                           # aisladas de P1
docker compose exec backend python -m pytest app/ai_agents/tests_postgres -q -rs -p no:cacheprovider      # PostgreSQL de P1 (crean y borran sus cotizaciones)
docker compose exec backend python -m pytest tests -q -p no:cacheprovider                                  # suite de P2 (transacción que se revierte)
docker compose exec backend python -m app.ai_agents.verificar_catalogo ; echo "código $?"                  # comprobador funcional: 13/13
docker compose exec backend python -m app.ai_agents.verificar_catalogo --barrido                           # todos los nombres y alias
```

### 8.3 Recorrido manual (Mock; `AI_PROVIDER=mock`, no se llama a OpenRouter)

```bash
B=http://localhost:8000/api
COT=$(curl -s -X POST $B/cotizaciones -H 'Content-Type: application/json' -d '{"tipo_servicio":"mudanza","traslado":{"origen":"Origen","destino":"Destino","distancia_km":12,"piso_origen":0,"piso_destino":1,"elevador_origen":false,"elevador_destino":false,"acceso":"normal"}}' | python3 -c "import sys,json;print(json.load(sys.stdin)['cotizacion_id'])")

# 1. Analizar (P1): 4 líneas (sofá, mesa de comedor ambigua, televisor, 5 cajas cerradas) y 2 preguntas
curl -s -X POST $B/ai/cotizaciones/$COT/analizar -H "Idempotency-Key: int-foto-0001" -F grupo_id=sala -F imagen=@foto1.jpg | python3 -m json.tool

# 2. Responder (P2 + lógica de P1): reparto de cajas (el total sigue en 5) — usa el id de la acción confirmar_contenido (act-001)
curl -s -X POST $B/ai/cotizaciones/$COT/responder -H 'Content-Type: application/json' -H "Idempotency-Key: int-resp-0001" \
  -d '{"accion_id":"act-001","metodo":"descripcion","descripcion":"2 de ropa, 2 de libros y 1 de utensilios de cocina"}' | python3 -m json.tool
# 3. Variante de la mesa (acción confirmar_peso sobre la mesa, act-002)
curl -s -X POST $B/ai/cotizaciones/$COT/responder -H 'Content-Type: application/json' -H "Idempotency-Key: int-resp-0002" \
  -d '{"accion_id":"act-002","metodo":"descripcion","descripcion":"de 6 personas"}' > estado.json
# 4. Confirmar con el inventario COMPLETO tal cual lo devolvió el servidor
python3 -c "import json;d=json.load(open('estado.json'));print(json.dumps({'inventario':d['inventario'],'confirmado':True}))" > conf.json
curl -s -X POST $B/ai/cotizaciones/$COT/confirmar -H 'Content-Type: application/json' -H "Idempotency-Key: int-conf-0001" -d @conf.json | python3 -m json.tool | head -20
# 5. Resultado, PDF y seguimiento
curl -s $B/cotizaciones/$COT | python3 -m json.tool | head -40
curl -s -o cotizacion.pdf -w "%{http_code}\n" $B/cotizaciones/$COT/pdf
# 6. Repetir (misma clave) → 200 + Idempotent-Replayed: true, sin efectos nuevos
curl -si -X POST $B/ai/cotizaciones/$COT/confirmar -H 'Content-Type: application/json' -H "Idempotency-Key: int-conf-0001" -d @conf.json | head -5
```

### 8.4 Payloads exactos para P3

**`POST /api/ai/cotizaciones/{id}/analizar`** — `multipart/form-data`: `imagen` (archivo; el alias `fotos` se acepta pero ya no hace falta), `grupo_id` (1–60 caracteres), `accion_id` (opcional: la acción `otra_fotografia` a la que responde la foto). Cabeceras: `Idempotency-Key` y `X-Client-Action-ID` con el MISMO valor (8–128 caracteres `A-Za-z0-9._:-`). Respuesta 200 (`AnalisisFoto`; los valores numéricos son ilustrativos, salen del catálogo):

```json
{"cotizacion_id":"COT-…","grupo_id":"sala","intento":1,"estado":"awaiting_information","calidad":"ok","motivo":"",
 "objetos":[{"id":"obj-001","grupo_id":"sala","catalogo_id":"sofa-3-plazas","nombre":"Sofá de tres plazas","categoria":"sala","cantidad":1,
             "medidas_cm":[210,90,85],"origen_medidas":"catalogo","contenido":null,"peso_unitario_kg":{"min":45,"estimado":60,"max":80},"origen_peso":"catalogo","requiere_revision":false}],
 "acciones_requeridas":[{"id":"act-001","objeto_id":"obj-004","grupo_id":"sala","tipo":"confirmar_contenido","pregunta":"¿Qué contienen las 5 cajas cerradas?",
                         "metodos_permitidos":["descripcion","fotografia","peso_manual","desconocido"],"bloquea_cotizacion":true}],
 "request_id":"ai-…-1","simulado":true,"proveedor":"mock","modelo":"mock-v1"}
```
Cabeceras: `X-Simulado`, `X-Fotos-Usadas`, `X-Fotos-Restantes`, `Idempotent-Replayed: true` en repeticiones. `request_id` puede ser `null`. Errores `{"error":{"codigo","mensaje","detalles"}}`: 409 `grupo_ocupado`/`operacion_en_curso` (+`Retry-After`: esperar y repetir con la MISMA clave), 409 `limite_de_fotos` (3.ª del grupo), 409 `limite_fotos_cotizacion` (7.ª), 409 `resultado_desconocido` (clave nueva si la persona quiere reintentar), 413 `cuerpo_demasiado_grande`/`imagen_demasiado_grande`, 408 `tiempo_de_recepcion_agotado`, 422 imagen/clave inválida, 429 `limite_llamadas_cotizacion`/`reintentos_agotados`.

**`POST /api/ai/cotizaciones/{id}/responder`** — JSON; cabecera `Idempotency-Key` (una clave NUEVA por respuesta; se reutiliza solo al reenviar el mismo cuerpo):
```json
{"accion_id":"act-001","metodo":"descripcion","descripcion":"2 de ropa, 2 de libros y 1 de utensilios de cocina"}
{"accion_id":"act-001","metodo":"peso_manual","peso_unitario_kg":12.5}
{"accion_id":"act-001","metodo":"desconocido"}
```
`metodo` ∈ `descripcion` (exige `descripcion`), `peso_manual` (exige `peso_unitario_kg` por unidad), `desconocido`; la fotografía NO va aquí (usar `/analizar`). Respuesta 200: `EstadoCotizacion` (`inventario` completo de todos los grupos, `acciones_pendientes`, `grupos`, `estado`, `motivo`). Tras responder hay que sustituir el inventario y las acciones locales por los del servidor (los ids de cajas repartidas son nuevos). Errores: 404 `accion_no_encontrada`, 409 `accion_resuelta` / `grupo_ocupado` / `estado_incompatible`, 422 `metodo_no_permitido` / `respuesta_invalida`.

**`POST /api/ai/cotizaciones/{id}/confirmar`** — JSON; `Idempotency-Key`:
```json
{"inventario":[ <ObjetoInventario completo, tal como lo devolvió el servidor, con las ediciones deliberadas de la persona> ],"confirmado":true}
```
Cada objeto: `id` (el `obj-NNN` del servidor; sin id = línea nueva), `grupo_id`, `catalogo_id`, `nombre`, `categoria`, `cantidad`, `medidas_cm`, `origen_medidas`, `contenido`, `peso_unitario_kg` `{min,estimado,max}`, `origen_peso`, `requiere_revision`. Respuesta 200: `EstadoCotizacion` con `estado` = `completed` (precio, PDF y caso listos: `GET /api/cotizaciones/{id}`) o `manual_review` (+`motivo`, sin precio). 409 `grupo_ocupado` si hay una foto en análisis; 409 `estado_incompatible` si ya está completada o falló un análisis.

### 8.5 Cambios necesarios en `frontend/src/api.ts` (P3) — NO se modificó nada aquí

La confirmación actual del navegador (`confirmInventory`) **pierde datos**: envía `contenido: null`, `origen_medidas: 'catalogo'` (o `desconocido`), `origen_peso: 'catalogo'` (o `desconocido`), sin `categoria`, y `id: null` si el id no empieza por `obj-`. Con eso P2 guardaría el contenido de las cajas como vacío y los pesos o medidas dichos por la persona como «catálogo». P3 debe:
1. Conservar en el estado del cliente el objeto completo del servidor (`categoria`, `contenido`, `origen_medidas`, `origen_peso`, `peso_unitario_kg {min,estimado,max}`, `medidas_cm`, `catalogo_id`) y reenviarlo en `/confirmar`; cambiar solo lo que la persona edita (y en ese caso `origen_* = 'usuario'`).
2. Tras cada `/responder`, reemplazar el inventario y las acciones por los del servidor (no mezclar con el estado local).
3. Enviar `imagen` (no `fotos`) y el mismo `grupo_id` para la 2.ª fotografía de una habitación; `accion_id` si responde a una acción `otra_fotografia`.
4. Usar una clave nueva por acción del usuario y reutilizarla solo al reenviar lo mismo tras un corte; ante 409 `grupo_ocupado`/`operacion_en_curso` esperar `Retry-After`.
5. No esperar `intento_id`; `request_id` puede ser `null`. Mostrar `simulado`/`proveedor`/`modelo` si se desea.
6. No tratar `manual_review` como error: es un resultado válido de `/confirmar` (sin precio).
Hasta verificar estos ajustes no se debe asumir que la confirmación desde el navegador conserva todos los datos.

### 8.6 Límites conocidos de INT-002

- No se probó con el Docker de trabajo ni con el frontend real; se verificó con PostgreSQL 16 desechable, Mock y transporte HTTP simulado (sin llamadas reales).
- Un grupo cuya foto sigue en vuelo bloquea responder/confirmar hasta que termine o venza su plazo (`timeout + 30 s`); no hay cola.
- El mensaje de error de P2 `idempotency_key_reutilizada` (responder/confirmar, 422) y el de P1 `clave_reutilizada` (analizar, 409) siguen siendo distintos.
- `ai_estados_grupo.estado` refleja el estado confirmado de la cotización tras `/confirmar`, pero una operación posterior del agente lo recalcula con el del grupo de P2.

## 9. COR-015 — `/confirmar` rechaza inventarios que degraden datos

**Error nuevo**: `422` con `{"error":{"codigo":"confirmacion_degrada_datos","mensaje":"…","detalles":{"objetos":[{"objeto_id":"obj-004","nombre":"Caja cerrada","campo":"contenido","motivo":"se borraría el contenido registrado","valor_actual":"libros"}]}}}`. Campos posibles: `grupo_id`, `categoria`, `catalogo_id`, `contenido`, `medidas_cm`, `peso_unitario_kg`, `origen_medidas`, `origen_peso`. No hay efectos: ni inventario, ni acciones, ni estado, ni caso, ni PDF, ni consumo; la clave de idempotencia queda libre.

**Para P3**: (1) `confirmInventory` debe reenviar cada objeto tal como lo devolvió el servidor: `contenido`, `categoria`, `origen_medidas`, `origen_peso`, `peso_unitario_kg`, `medidas_cm`, `catalogo_id`, `grupo_id` e `id` sin modificar (no fijar `contenido: null` ni `origen_* = 'catalogo'`); (2) solo si la persona edita peso o medidas se envía el valor nuevo con `origen_* = 'usuario'`; (3) objeto nuevo = sin `id`; (4) mostrar `detalles.objetos` si llega este 422 y volver a cargar el estado del servidor. El payload actual del frontend se rechaza (prueba `test_cor015_el_payload_defectuoso_del_frontend_actual…`).

**Repetir las suites con una base desechable (sin tocar la de trabajo ni `usage.jsonl`)** — Mock, sin credenciales ni red:
```bash
docker run -d --rm --name pg-desechable -e POSTGRES_USER=cotiza -e POSTGRES_PASSWORD=desechable -e POSTGRES_DB=cotiza_test -p 55433:5432 postgres:16
until docker exec pg-desechable pg_isready -U cotiza -d cotiza_test; do sleep 1; done
export DATABASE_URL=postgresql+psycopg://cotiza:desechable@127.0.0.1:55433/cotiza_test SEEDS_DIR=$PWD/database/seeds AI_PROVIDER=mock
unset OPENROUTER_API_KEY
cd backend && python -m alembic upgrade head && python -m app.seed         # entorno virtual del backend con sus dependencias (psycopg, SQLAlchemy…)
python -m pytest app/ai_agents/tests_postgres tests -q -p no:cacheprovider      # P1 PostgreSQL + P2 (487)
python -m app.ai_agents.verificar_catalogo                                       # 13/13
cd .. && timeout 120s backend/.venv/bin/python -m pytest -c experiments/ai/pytest.ini -q   # aislada (1207 + 1 omitida)
docker stop pg-desechable                                                         # --rm lo borra
```
Los eventos de consumo de las pruebas van a la base desechable; no se escribe `.local-ai/logs/usage.jsonl`. Estos comandos Docker no se ejecutaron aquí (mi usuario no accede al socket); las suites se verificaron con un PostgreSQL 16 desechable local equivalente.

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

## 11. COR-016 — la revisión manual recupera las operaciones de P1 vencidas

`POST /api/cotizaciones/{id}/revision` (con `X-Panel-Token`) cierra primero, sin reenviar nada, las operaciones de análisis de P1 vencidas (`resultado_desconocido`, foto devuelta y un fallo técnico) y luego los grupos heredados de P2. Si una operación sigue vigente responde 409 `estado_incompatible` («Espera a que termine el análisis de la foto»; `detalles.grupos`): reintentar tras unos minutos. La recuperación queda guardada aunque la resolución sea rechazada. Sin cambios para P3 (esta ruta es del panel). Suites: igual que la sección 9; contador esperado de la suite combinada PostgreSQL: **502**.

## 12. DOC-001 — restauración documental (2026-12-12)

Al añadir COR-015.1 y COR-016 con un asistente de edición defectuoso (truncaba el archivo antes de leerlo) se perdieron el contenido histórico de este documento y de `ARCHITECTURE.md`; quedó publicado en el commit `2177080` un `AI-009A-VALIDACION.md` de 23 líneas y un `ARCHITECTURE.md` de 5. Se restauró desde `a85b9cf` (AI-009.A, con COR-014) y se volvieron a incorporar, en orden, §8 (INT-002), §9 (COR-015), §10 (COR-015.1) y §11 (COR-016), reconstruidas **literalmente** desde el registro de la sesión de trabajo que las escribió. No se modificó ningún código, prueba ni contrato. Regla: ver el encabezado de este documento.

## 13. COR-017 — descripciones naturales del contenido de las cajas

**Qué cambia para quien use `/responder`** (mismo contrato: `{"accion_id","metodo":"descripcion","descripcion":"…"}` sobre una acción `confirmar_contenido`):

| La persona dice | Resultado |
|---|---|
| «libros», «las cajas contienen libros», «dentro hay libros», «están llenas de libros», «todas contienen libros» | `contenido = "libros"`, variante `caja-mediana-libros` (peso 32/40/51 kg por caja, del catálogo) |
| «ropa», «las cajas tienen ropa», «contienen prendas de vestir», «están llenas de ropa» | `contenido = "ropa"`, `caja-mediana-ropa` |
| «utensilios de cocina», «platos y vasos», «ollas y sartenes», «contienen trastes de cocina» | `contenido = "utensilios de cocina"`, `caja-mediana-cocina` |
| «2 de ropa, 2 de libros y 1 de utensilios de cocina» | reparto explícito (sin cambios): el total se conserva |
| «No contienen libros», «Algunas tienen libros», «Creo que tienen ropa» | NO se asigna contenido ni peso; se devuelve UNA acción nueva `confirmar_contenido` («No pude asegurar el contenido…»); si la segunda respuesta tampoco es clara se cierra como contenido desconocido (sin tercera pregunta) |
| «Ropa y libros» (sin reparto) | se conserva el texto, sin variante, cantidad intacta, peso desconocido (pregunta de peso no bloqueante) |
| «No sé qué contienen» | igual que el método `desconocido` |

Caso real: 13 «caja de mudanza» + «cajas contienen libros» → `caja-mediana-libros`, 13 cajas, 40 kg estimados por caja y 520 kg en total (referencias del catálogo, no mediciones). Un peso o medida del usuario nunca se pisa; la cantidad solo la cambia el reparto o `confirmar_cantidad`.

**Para P3**: tras `/responder` sustituir inventario y acciones por los del servidor; puede llegar una acción `confirmar_contenido` nueva (id distinto) cuando la respuesta fue ambigua: mostrarla igual que la original. No hay cambios de contrato.

**Pruebas**: aisladas 1238 + 1 omitida; combinadas PostgreSQL 524 (`app/ai_agents/tests_postgres tests`); `test_cor017_*` en `tests/test_enriquecimiento.py` (aisladas) y `tests_postgres/test_integracion_mvp.py`; catálogo 13/13; `verificar_catalogo --barrido`: 343 nombres/alias, 0 incorrectas.

## 14. AI-010 — cierre técnico (resumen; detalle en `AI-010-VALIDACION-FINAL.md`)

- **Validado en AI-010** (PostgreSQL desechable + Mock, sin red): aisladas 1238 + 1 omitida; combinadas 527; catálogo 13/13; barrido de 343 nombres/alias sin asignaciones incorrectas; Alembic `b7e41c2d9f10`. Escenarios A (cotización completa), B (dos fotos del mismo grupo), C (contenido de cajas, reutilizado) y D (revisión manual).
- **Sin cambios** para P2/P3: ningún contrato, ruta ni esquema se modificó.
- **Pendiente**: validación visual real con frontend y OpenRouter (P1) y la integración final de P2, P3 y P4 (ver §6 del documento de AI-010).
- **Alcance**: nivel 1 (reconocimiento visual + referencias de catálogo); los pesos y dimensiones no son mediciones físicas.

## 15. AI-010.A y AI-010.B — cierre del backend (resumen; detalle en `AI-010-VALIDACION-FINAL.md` §9–§14)

- **Evidencia independiente de P1** (📎): tres análisis reales con OpenRouter y el recorrido de la cotización `COT-BQPXSQWT2SN9XSR3HG4KMJUBR9` hasta el PDF (con las tarifas anteriores).
- **Ejecutado por Claude** (PostgreSQL desechable + Mock): aisladas 1244 + 1 omitida; combinadas 542; catálogo 13/13; barrido 343 sin asignaciones incorrectas.
- **Cambios que ven P2/P3**: nombre canónico del objeto tras aclarar una variante; aviso del PDF distinto para precio manual; seeds de vehículos y tarifas experimentales; sin cambios de contrato ni de rutas.
- **Para P3**: usar `error.codigo` (no `error.mensaje`), nueva `Idempotency-Key` cuando cambie la solicitud, enviar inventario completo e `ids_eliminados`, mostrar `simulado` y el motivo de `manual_review`.
- **Pendiente**: validación visual y móvil (P1), integración del frontend (P3), catálogo definitivo de P4.
