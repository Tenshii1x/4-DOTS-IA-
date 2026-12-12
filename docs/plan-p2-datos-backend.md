# Plan P2 — Datos y backend (Cotiza Carga)

Responsable: P2 · Stack: **Python 3.12 + FastAPI + PostgreSQL 16**, todo en Docker.
Base: contratos **CT-001 a CT-006** de P1 ("Cotiza Carga — Contratos MVP v0.1"), adoptados por P2.

## 1. Reparto entre P1 y P2

P1 analiza las fotos y orquesta el agente; **P2 guarda el estado y aplica las reglas de cálculo**; P3 presenta.
P1 y P2 comparten el mismo FastAPI, así que P1 llama a funciones Python de P2, no a HTTP.

| Contrato | Qué es | Dueño de la ruta | Funciones de P2 que usa P1 |
|---|---|---|---|
| CT-001 | Crear solicitud con el traslado | P2: `POST /api/cotizaciones` | `crear_cotizacion()` |
| CT-002 | Inventario, evidencia y acciones | P1: `POST /api/ai/cotizaciones/{id}/analizar` | `guardar_estado()`, `recuperar_estado()` |
| CT-003 | Catálogo de objetos y vehículos | P2: `GET /api/catalogo`, `GET /api/vehiculos` | `buscar_objeto(nombre, categoria, contenido)`, `listar_vehiculos()` |
| CT-004 | Responder preguntas y confirmar inventario | P1: `/api/ai/cotizaciones/{id}/responder` y `/confirmar` | `guardar_estado()` |
| CT-005 | Cálculo, PDF y caso | P2: `GET /api/cotizaciones/{id}`, `/pdf` | `calcular_cotizacion()`, `generar_pdf()`, `registrar_caso()` |
| CT-006 | Consumo de IA | P2: `GET /api/consumo-ia` | `registrar_consumo_ia(evento)` |

Los esquemas Pydantic de todos los contratos ya están en `backend/app/schemas/contrato.py`: P1 los puede importar para sus mocks.

## 2. Convenciones (de CT, acordadas)

- JSON en español y snake_case. Unidades: cm, m³, kg, km y ms; fechas UTC ISO 8601; moneda ISO 4217.
- `medidas_cm = [largo, ancho, alto]` por unidad. Peso unitario en rango `{min, estimado, max}`.
- Un dato desconocido es `null`, nunca `0`. `origen_medidas` y `origen_peso` valen `catalogo`, `estimacion_ia`, `usuario` o `desconocido`.
- Dinero en `Decimal` (columnas `NUMERIC`), sin redondear antes de tiempo.
- Estados: `awaiting_images`, `analyzing`, `awaiting_information`, `awaiting_confirmation`, `manual_review`, `calculating`, `completed`, `failed`.
- Errores: `{"error": {"codigo", "mensaje", "detalles"}}` con 422, 404, 409 (estado incompatible), 413, 429 y 503. Una pregunta de evidencia es un estado, no un error.
- Empresa: `demo` fija en el MVP; nunca se confía en un `empresa_id` que mande el cliente.

## 3. Docker: nadie instala nada más que Docker

`docker compose up -d --build db backend` levanta:

| Servicio | Puerto | Qué hace |
|---|---|---|
| `db` (postgres:16-alpine) | 127.0.0.1:5432 | Datos en el volumen `db_data` |
| `backend` (python:3.12-slim) | 8000 | `alembic upgrade head` → seed → `uvicorn --reload` |
| `frontend` (node:22-alpine) | 5173 | Recibe `VITE_API_URL` |
| `adminer` (perfil `tools`) | 127.0.0.1:8080 | Ver la BD en el navegador |

Dependencias: `requirements.txt` (P2, producción), `requirements-ai.txt` (P1, se instala si existe) y `requirements-dev.txt` (pytest, solo en local).

## 4. Modelo de datos (PostgreSQL)

```
tipos_servicio    (codigo, nombre, modo_tarifa 'volumen'|'peso', activo)
catalogo_items    (codigo = id en la API, nombre, categoria, contenido NULL, sinonimos[],
                   largo_cm, ancho_cm, alto_cm, volumen_m3 calculado,
                   peso_min_kg, peso_estimado_kg, peso_max_kg, fuente)
vehiculos         (codigo, nombre, largo/ancho/alto_interior_cm, capacidad_m3, carga_util_kg,
                   tarifa_base, tarifa_km, ayudantes_base, orden, fuente)
tarifas           (por tipo_servicio: costo_ayudante, costo_piso_sin_elevador, tarifa_kg,
                   factores_acceso, margen_volumen 0.15, rango_bajo, rango_alto, moneda)
cotizaciones      (codigo aleatorio 'COT-' + 26 car., empresa_id, tipo_servicio, estado, traslado,
                   confirmado_en, resultado del cálculo, motivo, version)
grupos            (cotizacion, grupo_id, intentos_usuario ≤ 2, reintentos_tecnicos, estado, motivo)
inventario_items  (id 'obj-…', cotizacion, grupo_id, campos de ObjetoInventario)
acciones          (id 'act-…', cotizacion, grupo_id, objeto_id, tipo, pregunta, metodos, bloquea, resuelta)
casos             (codigo 'CASO-000123', cotizacion UNIQUE, token_seguimiento, estado) + caso_eventos
consumo_ia        (request_id UNIQUE, cotizacion, empresa_id, proveedor, modelo, tokens…,
                   costo_estimado_usd NULL, costo_reportado_usd NULL, latencia_ms, estado,
                   simulado, fecha, grupo_id NULL, metadatos JSONB NULL)
```

Decisiones clave:
- **Cajas por contenido**: `caja-mediana` + `contenido` (ropa, libros, herramientas…) cambia el peso.
- **Match por similitud** (`pg_trgm` + sinónimos normalizados) dentro de `buscar_objeto()`; sin coincidencia devuelve `None`.
- **`casos.cotizacion` UNIQUE**: reintentar la confirmación no duplica el caso.
- **`version` en cotizaciones**: modificar el inventario invalida la confirmación previa.
- **`token_seguimiento` aleatorio**: el enlace público no deja adivinar casos ajenos.
- **`cotizacion_id` aleatorio de 128 bits** (`COT-` + 26 caracteres): sin login, quien tiene el ID es quien creó la cotización. El consecutivo queda como `folio` para el PDF y el caso, nunca para buscar.
- **Panel del negocio con `PANEL_TOKEN`** (encabezado `X-Panel-Token`); sin token configurado, el panel queda cerrado.
- **Seeds en `database/seeds/*.json`**: P4 edita medidas, pesos y vehículos sin tocar código.

## 5. Reglas de cálculo (CT-005, funciones puras con pruebas)

Código: `app/services/calculo.py` (sin BD, con `Decimal`). Corre solo al confirmar el inventario; `calcular_cotizacion()` recalcula si P4 cambia tarifas.

1. Volumen = Σ cantidad × largo × ancho × alto; **margen de 15 % una sola vez**.
2. Peso estimado y máximo solo si todos los pesos se conocen (si no, `null`). Para elegir vehículo se usa el **peso conservador**: el máximo de cada objeto y, si un peso es desconocido, el máximo del catálogo para ese objeto (p. ej. caja cerrada → 30 kg). Sin esa cota → `manual_review`.
3. Vehículo = el más chico que cumple volumen con margen, peso conservador y en el que **cabe cada objeto** por las dimensiones interiores (se permite girarlo).
4. Ayudantes = los del vehículo; mínimo 2 si hay una pieza de dos personas (catálogo o ≥ 50 kg); +1 con 3 o más pisos sin elevador en total; tope 6.
5. Precio = (base del vehículo + km × tarifa_km + ayudantes × costo + pisos sin elevador × costo + kg × tarifa_kg) × factor de servicio × factor de acceso; rango `[×(1−bajo), ×(1+alto)]` redondeado hacia afuera al múltiplo de `redondeo`.
6. **`manual_review` con motivo** si: falta la distancia, faltan medidas, un peso no se puede acotar, un objeto no cabe, ningún vehículo alcanza, el acceso no tiene tarifa o el inventario está vacío. El precio queda `null`.
7. El resultado se guarda con la versión del inventario: si después cambia algo, `GET /api/cotizaciones/{id}` ya no lo muestra.

## 6. Orden de trabajo

**Desde el 11/12/2026: un solo feature por persona.** Todo lo de P2 está en `feature/backend` (PR #10 → `develop`). La tabla de abajo es el historial: esas ramas y los PRs #1–#9 quedaron cerrados sin borrar.

| # | Rama | Contenido | Estado |
|---|---|---|---|
| 0 | `feature/p2-docker-backend` | Docker, esqueleto, contratos CT en Pydantic, requirements | PR #1 |
| 1 | `feature/p2-catalogo` | Esquema y seed de catálogo y vehículos, `buscar_objeto()`, `GET /api/catalogo`, `/vehiculos` | PR #2 |
| 2 | `feature/p2-cotizaciones` | `POST/GET /api/cotizaciones`, `guardar_estado()`/`recuperar_estado()`, grupos, intentos y acciones | PR #3 |
| 3 | `feature/p2-calculo` | `calcular_cotizacion()` con reglas y `manual_review` | PR #4 |
| 4 | `feature/p2-pdf-casos` | `generar_pdf()`, `registrar_caso()` idempotente, `GET /pdf`, seguimiento | PR #5 |
| 5 | `feature/p2-consumo-ia` | Tabla, `registrar_consumo_ia()` y resumen por cotización y acumulado | PR #7 |
| — | `feature/p2-correcciones-auditoria` | Correcciones de la auditoría independiente (ver abajo) | PR #8 |
| — | `feature/p2-integracion-p1` | CT-006 ampliado para el agente de P1 y variables de IA en Docker | PR #9 |
| — | `feature/p2-revision-manual` | El negocio resuelve la revisión manual desde el panel | En #10 |

Meta: bloques 1–4 antes de la **hora 20** (foto → PDF → caso). Si falta tiempo se recorta primero el seguimiento; el PDF no se recorta.
El alcance creció respecto a la tarjeta original (persistencia de estados y consumo de IA), por lo que el bloque 5 puede quedar mínimo.

### Cómo usa P1 la persistencia (bloque 2)

Todo en `app.services.cotizaciones`. Las funciones hacen flush; la ruta de P1 hace `db.commit()` al final.

| Momento del flujo | Función | Qué hace |
|---|---|---|
| Llega una foto | `registrar_intento(db, id, grupo_id)` | Devuelve 1 o 2; la 3.ª foto del grupo da 409 `intentos_agotados` |
| Falla el proveedor de IA | `anular_intento_por_fallo(db, id, grupo_id)` | La toma no cuenta (409 si el grupo no tenía un análisis en curso); al 3.er fallo el grupo pasa a `manual_review` y otra foto da 429 `reintentos_agotados` |
| Termina el análisis | `guardar_analisis(db, resultado)` | Guarda el CT-002 del grupo y lo devuelve con IDs `obj-NNN`/`act-NNN` del servidor |
| El usuario responde | `registrar_respuesta(db, id, respuesta)` | Valida acción y método; `peso_manual` se aplica al objeto |
| Tras interpretar una descripción | `guardar_estado(db, id, estado, inventario, acciones, grupo_id=...)` | Reemplaza el inventario y las preguntas del grupo |
| El usuario confirma | `confirmar_inventario(db, id, inventario)` | Calcula (CT-005): `completed` con caso y PDF registrados, o `manual_review` con motivo si quedan preguntas o falta un dato |
| Mostrar el resultado | `obtener_resultado(db, id)` | Volumen, peso, vehículo, ayudantes, precio, inventario, `caso_id`, `pdf_url` y `seguimiento_url` (CT-005) |
| Reanudar | `recuperar_estado(db, id)` | Inventario, preguntas pendientes, grupos, versión y si está confirmada |

Reglas que aplica P2: una segunda foto reemplaza el inventario del grupo (no suma repetidos); con 2 fotos usadas y aún falta evidencia, `manual_review`; cambiar inventario o traslado sube la `version` e invalida la confirmación; `calculating` y `completed` no aceptan cambios (tampoco un fallo técnico tardío).

**Estado por grupo.** Cada grupo guarda su estado (`grupos[].estado` y `motivo` en `recuperar_estado`). La cotización queda en el más urgente de sus grupos: `analyzing` > `manual_review` > `failed` > `awaiting_information`; si ninguno, en el que pidió el agente. Así la revisión manual de sala no se pierde porque cocina termine después. `confirmar_inventario` da 409 si un grupo está en análisis o su análisis falló, y deja la cotización en `manual_review` (sin precio) si algún grupo lo está.

### PDF, caso y seguimiento (bloque 4)

Al quedar `completed`, `confirmar_inventario` registra el caso (`CASO-000123`, uno por cotización) y genera el PDF. `pdf_url` solo aparece cuando el PDF existe de verdad: si WeasyPrint falla, el caso queda registrado sin PDF y se reintenta con `POST /api/cotizaciones/{id}/caso`.

| Ruta | Quién | Qué hace |
|---|---|---|
| `GET /api/cotizaciones/{id}/pdf` | P3 (cliente) | Descarga el PDF; 404 `pdf_no_disponible` antes de completar |
| `POST /api/cotizaciones/{id}/caso` | P3 o P1 | Idempotente: devuelve el mismo caso y genera el PDF si faltaba |
| `GET /api/seguimiento/{token}` | Público (enlace) | Estado e historial del caso, vehículo y precio; sin `cotizacion_id`, direcciones ni notas |
| `GET /api/casos`, `GET /api/casos/{caso_id}` | Panel (`X-Panel-Token`) | Casos con historial y notas internas |
| `PATCH /api/casos/{caso_id}/estado` | Panel (`X-Panel-Token`) | `registrado → contactado → programado → en_curso → completado` o `cancelado` (finales) |

Seguridad del PDF: el texto del inventario se escapa y WeasyPrint no descarga recursos externos (evita que un nombre con `<img src="http://...">` haga pedir URLs internas al servidor). PDF y seguimiento van con `Cache-Control: no-store`.

**Aviso al equipo:** `ResultadoCotizacion` (en `schemas/contrato.py`) suma el campo opcional `seguimiento_url`.

### Revisión manual desde el panel

Una cotización en `manual_review` ya no depende de P1 para salir: el negocio la resuelve con `POST /api/cotizaciones/{id}/revision` (`X-Panel-Token`). Para encontrarlas: `GET /api/cotizaciones?estado=manual_review`.

| `decision` | Cuándo | Resultado |
|---|---|---|
| `recalcular` | Faltaba un dato que el negocio puede corregir (distancia, medidas, peso, una pregunta sin responder) | Aplica `inventario` y/o `traslado` corregidos (opcionales) y corre las reglas: `completed` con caso y PDF, o sigue en `manual_review` con el motivo nuevo |
| `precio_manual` | Las reglas no pueden dar precio (nada cabe, ningún vehículo alcanza, acceso sin tarifa) | El negocio fija `vehiculo_id` (activo), `ayudantes`, `precio_min`/`precio_max` (de 1 a 10 000 000, máximo 2 decimales) y, si quiere, `moneda` (por defecto la de la tarifa): `completed` con caso y PDF. Exige al menos un objeto en el inventario. El PDF dice que el precio lo definió el negocio |

- Siempre lleva `nota` (interna: no aparece en el PDF ni en las rutas públicas). Cada resolución queda en el historial `revisiones_manuales` (decisión, nota, fecha, motivo anterior, estado resultante y versión), que nunca se reescribe: `GET /api/cotizaciones/{id}/revisiones` (`X-Panel-Token`).
- Las preguntas pendientes quedan resueltas (`revision_manual`) y los grupos en `manual_review`, `failed` o `awaiting_information` pasan a `awaiting_confirmation`.
- 409 si la cotización no está en `manual_review` o tiene una foto en análisis; 422 `vehiculo_invalido`, `moneda_requerida` o `inventario_vacio` sin tocar la cotización.
- Migración `a9d05c6a97fa`: tabla `revisiones_manuales`.
- Para el panel (P3): redondea el precio antes de enviarlo (`Number(x.toFixed(2))`) o mándalo como texto (`"11020.00"`); un float de JS como `11020.000000000002` da 422.

### Consumo de IA (bloque 5, CT-006)

P1 registra cada intento real al proveedor (también los fallidos o reintentos que consumieron) llamando en Python a `app.services.consumo_ia.registrar_consumo_ia(db, evento)` y luego `db.commit()`. No hay ruta HTTP para registrar.

- `request_id` único (P1 usa su `intento_id` de 32 hex): reenviar el mismo evento no lo duplica; reenviarlo con otros datos da 409 `consumo_duplicado`. En `metadatos` cuenta también el tipo (`true` no es `1`).
- **Reserva → resultado:** una reserva (`estado="resultado_desconocido"`, sin costos) se puede completar **una vez** con el mismo `request_id` y su resultado final, que debe conservar cotización, empresa, grupo, `simulado`, proveedor y modelo (si no, 409) y trae sus `metadatos` completos (reemplazan a los de la reserva). Después rige la idempotencia normal. Una reserva que nunca se completa cuenta como llamada fallida y sin costo.
- **Dos costos:** `costo_reportado_usd` (lo informa OpenRouter) y `costo_estimado_usd` (lo calcula P1). El costo efectivo es el reportado si existe, si no el estimado; ninguno = desconocido. Ambos se guardan con 8 decimales (se redondean antes de comparar un reintento).
- Opcionales: `grupo_id` y `metadatos` (hasta 30 claves `snake_case`, solo valores escalares, textos ≤ 300, números dentro de ±10^15).
- Empresa fija `demo` (otra da 422); `cotizacion_id` puede ser `null` y, si viene, debe existir (404).
- Tokens o costo desconocidos quedan `null`, distinto de 0. Una fecha sin zona se toma como UTC.

| Ruta (panel, `X-Panel-Token`) | Qué devuelve |
|---|---|
| `GET /api/consumo-ia` | `real` (gasto), `simulado` (mocks, aparte) y `por_cotizacion` de mayor a menor costo. `costo_usd` = efectivo, desglosado en `costo_reportado_usd` + `costo_estimado_usd`. `llamadas_sin_costo` > 0 avisa que faltan registros de costo. Filtro opcional `cotizacion_id` |
| `GET /api/consumo-ia/eventos` | Llamadas recientes primero; filtros `cotizacion_id`, `simulado` y `grupo_id` (este exige `cotizacion_id`) |

El agente dentro de Docker (variables, volumen del JSONL, dependencias): [`docs/ia-en-docker.md`](ia-en-docker.md).

### Correcciones de la auditoría independiente

| Hallazgo | Corrección |
|---|---|
| Un fallo técnico reabría una cotización `completed` y su PDF quedaba con el precio viejo | `anular_intento_por_fallo` respeta el bloqueo y exige un análisis en curso |
| La revisión manual de un grupo la tapaba otro grupo, y se podía confirmar con una foto en análisis | Estado por grupo (ver arriba) |
| Un costo de IA con más de 8 decimales hacía chocar el reintento (409) | Se redondea a 8 decimales antes de guardar y de comparar |
| Textos largos o pesos/medidas fuera de rango daban 500 | Límites en `schemas/contrato.py` iguales a las columnas (422) y red de seguridad: `DataError` → 422 `dato_fuera_de_rango` |
| Tras 3 fallos técnicos el grupo quedaba trabado para siempre | El grupo pasa a `manual_review` |
| El seed no podía retirar vehículos ni objetos | Lo que P4 quita del JSON queda `activo=false` (no se borra); si vuelve, se reactiva |
| (2.ª auditoría) Un grupo `failed` sin fotos restantes no tenía salida | Pasa a `manual_review` |
| (2.ª auditoría) Un grupo en `awaiting_information` sin preguntas tapaba el estado | Pasa a `awaiting_confirmation` al recalcular el estado |
| (2.ª auditoría) El seed aceptaba pesos que el contrato no puede devolver | Mismos rangos en el seed que en el contrato |

Pendiente de decidir con el equipo: el cálculo usa la cota del catálogo aunque el objeto tenga `requiere_revision` (p. ej. caja con contenido "desconocido").

### Revisión de la integración (`feature/backendRevision`, desde `feature/frontend`)

| Hallazgo de la prueba integrada | Corrección |
|---|---|
| "piano de cola" coincidía con la credenza (sinónimo "consola de comedor": compartían "de co") | La búsqueda ignora palabras vacías (`de`, `con`, `la`…) en la consulta y en los sinónimos (`clave_busqueda`) y compara palabras completas (`strict_word_similarity`). Un nombre ambiguo ("compu", "tele") ya no se asocia a un objeto equivocado: queda sin coincidencia y el agente lo marca para revisión |
| 8 pruebas fallaban con los seeds nuevos de P4 (4 vehículos, medidas reales) | Las pruebas leen lo esperado de los JSON del seed; P4 puede cambiar datos sin romperlas. Nueva prueba: cada objeto del catálogo se encuentra por su propio nombre |
| La API mostraba 3 vehículos y el seed tiene 4 | No era un error: el seed se aplica al arrancar el backend. Tras actualizar la rama: `docker compose up -d --build backend` |
| El panel responde 503 | Falta `PANEL_TOKEN` en el `.env` de quien lo prueba (es a propósito: sin token el panel queda cerrado) |
| `POST /api/ai/cotizaciones/{id}/analizar` daba 404 | Faltaban las rutas del agente. `/analizar` lo publica P1; `/responder` y `/confirmar`, P2 (`routers/ia.py` + `services/agente.py`), ver abajo |

#### Rutas del agente (`/api/ai/cotizaciones/{id}/...`)

Son las que llama `frontend/src/api.ts`. `/analizar` es de P1 (`app/ai_agents/router.py`, rama `feature/ai-agentRevision`):
guarda el inventario con los servicios de P2 (`registrar_intento`, `guardar_analisis`). P2 había publicado su propio
`/analizar` mientras faltaba el de P1; se quitó para no duplicar la ruta (acuerdo con P1 en la revisión de integración).

| Ruta | De | Entrada | Respuesta |
|---|---|---|---|
| `POST …/analizar` | P1 | multipart: `grupo_id` + una foto (`imagen` o `fotos`) | `ResultadoAnalisis` del grupo |
| `POST …/responder` | P2 | `RespuestaAccion` (`accion_id`, `metodo`, `descripcion` o `peso_unitario_kg`) | `EstadoCotizacion` (inventario y preguntas pendientes) |
| `POST …/confirmar` | P2 | `ConfirmacionInventario` (`inventario`, `confirmado: true`) | `EstadoCotizacion`; el precio se lee con `GET /api/cotizaciones/{id}` |

- **Caja cerrada:** si la descripción dice un contenido conocido ("libros", "trastes", "juguetes"), la caja toma medidas
  y peso de esa caja del catálogo; si no se reconoce o mezcla ("ropa y libros"), el peso no se inventa.
- **Idempotency-Key** (o `X-Client-Action-ID`) en `/responder` y `/confirmar`: la llave se reserva antes de actuar;
  repetir con la misma llave devuelve la misma respuesta (`Idempotent-Replayed: true`); si la primera sigue en curso,
  409 `solicitud_en_curso`. Tabla `solicitudes_idempotentes`.
- **Análisis que nunca terminó:** un grupo en `analyzing` más de 10 min (`grupos.analizando_desde`) se libera al confirmar,
  al registrar otra foto o al resolver la revisión (`liberar_analisis_vencidos`). Pendiente de alinear con el vencimiento propio de P1.
- **Pendiente con P1:** que una segunda foto no borre lo que el usuario respondió en `/responder` (P1 consolida el grupo desde
  `ai_estados_grupo`).
- **Falta en el front:** `createRequest` no envía `traslado.distancia_km`, y sin distancia la cotización termina en
  `manual_review` ("Falta la distancia del traslado"). Hay que pedirla en el formulario (y, si se puede, pisos y elevador).

## 7. Reglas para trabajar 4 personas a la vez

- Cada persona toca sus carpetas: P2 `backend/app` (salvo la carpeta del agente), `database/`, `docker-compose.yml`; P1 la carpeta del agente y `requirements-ai.txt`; P3 `frontend/`; P4 `docs/` y `database/seeds/`.
- Cambios en `docker-compose.yml`, `.env.example`, `Dockerfile`, `main.py` (registro de routers) o `schemas/contrato.py` se avisan antes del PR.
- Una rama por persona y por área: `feature/backend` (P2), `feature/frontend` (P3), `feature/agente` (P1), `feature/productoDemo` (P4). Cada uno abre un solo PR contra `develop` y sigue empujando a esa misma rama.
- Un commit por petición (Conventional Commits). Antes de empujar: `git fetch` y `git rebase origin/develop` (o merge de `develop`) si `develop` avanzó.
- Git-flow: cuando un feature está completo se hace su **finish**, el merge a `develop` por su PR, sin squash. Así se unen todos en `develop`. Lo que venga después va en un feature nuevo acordado con el equipo.

## 8. Pendientes por confirmar

- [ ] P1: ubicación del agente. Propuesta de P2: `backend/app/ai_agents/` con su router registrado en `main.py` bajo `/api/ai`.
- [ ] P1/P3: aprobar los esquemas de `schemas/contrato.py` (implementan CT v0.1 sin cambios de nombres).
- [ ] P4: 15–20 objetos con medidas y rangos de peso reales, cajas por contenido y los 3 vehículos con dimensiones interiores.
- [x] Moneda: **USD** (decidido por el equipo). Tarifas y vehículos del seed tomados de P4; `tarifas.moneda` tiene USD por defecto.
- [ ] Valores de `acceso` además de `normal` (p. ej. `restringido`, `dificil`) y su recargo.
