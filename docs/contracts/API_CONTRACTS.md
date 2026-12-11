# Contratos compartidos — Cotiza Carga (MVP v0.1)

> **Estado: PROPUESTA pendiente de validación por P1, P2 y P3.** Este documento no sustituye ningún contrato acordado.

## 0. Fuentes y cotejo (COR-003)

| Fuente | Estado | Detalle |
|---|---|---|
| **Original**: `.local-ai/context/Cotiza_Carga_Contratos_MVP_v0.1.md` | **Disponible y leída completa** (208 líneas, sha256 `70bb7853…`) | Archivo privado, fuera de Git (`.local-ai/` ignorado). En AI-001 la primera inspección lo encontró ausente; se localizó después. Se cita por nombre, no se copia íntegro. |
| **Esquemas P2**: `origin/feature/p2-docker-backend` @ `8f08f28` | Leída con `git show` / `git grep`, sin cambiar de rama | `backend/app/schemas/contrato.py`, `routers/`, `errors.py`, `tests/`, `docs/plan-p2-datos-backend.md`. |
| Rama remota `origin/feature/p2-catalogo` @ `724683e` | Inspeccionada con `git show` / `git grep` / `git diff --stat`; sin cambiar de rama | `backend/app/schemas/catalogo.py`, `services/catalogo.py`, `routers/catalogo.py`, `database/seeds/`, `tests/test_catalogo.py`. Es **código disponible en una rama remota**, no integrado en `develop`; sus pruebas no fueron ejecutadas por P1. |

**Método y alcance del cotejo**: lectura comparada campo por campo (original ↔ esquemas P2 ↔ este documento). No se ejecutaron las pruebas de P2. **No se afirma compatibilidad total**: lo verificado como coincidente está en §8; las diferencias abiertas, en §9.

**Leyenda de estado** usada en todo el documento:

- `[PROPUESTO]` definido en el contrato original; aún no es una funcionalidad.
- `[ESQUEMA P2]` existe como modelo Pydantic en la rama de P2 (no integrada en `develop`).
- `[IMPLEMENTADO]` endpoint/función que realmente existe y responde. A fecha de este cotejo solo existen en la rama de P2: `GET /health` y `POST /api/contrato/validar`. **En esa rama no existe ninguna función de negocio de cotización (`crear_cotizacion`, `guardar_estado`, `recuperar_estado`, `calcular_cotizacion`, `generar_pdf`, `registrar_caso`, `registrar_consumo_ia`).** En `origin/feature/p2-catalogo` (rama aparte, **disponible pero no integrada ni probada por P1**) sí hay `buscar_objeto`, `enriquecer_objeto`, `listar_vehiculos` y los endpoints `GET /api/tipos-servicio`, `GET /api/catalogo`, `GET /api/catalogo/buscar`, `POST /api/catalogo/enriquecer` y `GET /api/vehiculos`. P1 no ha implementado nada.
- `[PROPUESTA P1]` nombre o estructura sugerida por P1 que **no** figura en el original (hay que acordarla).

## 1. Convenciones (original §1 · coinciden con P2)

- JSON en español, `snake_case`. cm, m³, kg, km, ms; fechas UTC ISO 8601; moneda ISO 4217; dinero en `Decimal`, sin redondeo prematuro.
- `medidas_cm = [largo, ancho, alto]` por unidad. Cantidad: entero positivo. Dimensión o peso desconocido: `null`, **nunca 0**. Cantidades con pesos distintos → líneas separadas.
- P1 analiza y orquesta; P2 conserva el estado y calcula; P3 presenta; P4 aporta datos de referencia.
- Máximo **2 tomas por grupo**; una segunda foto **actualiza** el inventario del grupo y **no suma** automáticamente objetos repetidos. Un fallo técnico de la API **no** es una toma; los reintentos técnicos se limitan y cuentan aparte.
- Una estimación visual no es una medición. No se confirman objetos ocultos, contenido de cajas cerradas ni pesos sin evidencia. Datos críticos desconocidos bloquean la recomendación definitiva.
- La cotización requiere inventario confirmado y datos de traslado; modificar después invalida la confirmación. Empresa `demo` fija; nunca se confía en `empresa_id` del cliente.
- Estados: `awaiting_images`, `analyzing`, `awaiting_information`, `awaiting_confirmation`, `manual_review`, `calculating`, `completed`, `failed`.
- HTTP propuestos: 422, 404, 409, 413, 429, 503. Una pregunta de evidencia es un estado, no un error. No exponer credenciales en mensajes ni logs.

## 2. Resumen de contratos y estado

| ID | Contrato | Ruta / función | Propuesto | Esquema P2 | Implementado |
|---|---|---|---|---|---|
| CT-001a | Crear solicitud | `POST /api/cotizaciones` (JSON) | Sí | `SolicitudCotizacion`, `Traslado`, `CotizacionCreada` | No |
| CT-001b | Capturar fotografía | `POST /api/ai/cotizaciones/{id}/analizar` (multipart) | Sí | **No hay** | No |
| CT-002 | Inventario y evidencia | respuesta de CT-001b y CT-004 | Sí | `ResultadoAnalisis`, `ObjetoInventario`, `PesoRango`, `AccionRequerida` | No (solo `POST /api/contrato/validar`) |
| CT-003 | Catálogo | `buscar_objeto(db, nombre, categoria, contenido, tipo_servicio)`, `enriquecer_objeto(db, objeto, tipo_servicio)` | Sí | En `p2-catalogo`: `ItemCatalogo`, `VehiculoCatalogo`, `SolicitudEnriquecer`, `RespuestaEnriquecer` | Disponible en `p2-catalogo`; no integrado en `develop` |
| CT-004a | Responder acción | `POST /api/ai/cotizaciones/{id}/responder` (JSON) | Sí | **No hay** | No |
| CT-004b | Confirmar inventario | `POST /api/ai/cotizaciones/{id}/confirmar` (JSON) | Sí | **No hay** | No |
| CT-005 | Cálculo y entrega | `GET /api/cotizaciones/{id}`; `calcular_cotizacion`, `generar_pdf`, `registrar_caso`, `guardar_estado`, `recuperar_estado` | Sí | `ResultadoCotizacion`, `VehiculoResumen`, `PrecioRango` | No |
| CT-006 | Consumo de IA | `registrar_consumo_ia(evento)` | Sí | `EventoConsumoIA` | No |

## 3. CT-001 — Solicitud, grupo y captura de fotografías

### 3.1 Crear solicitud — `POST /api/cotizaciones` `[PROPUESTO]` `[ESQUEMA P2]`

Entrada (`SolicitudCotizacion`): `tipo_servicio` (def. `"mudanza"`) y `traslado`:

| Campo de `traslado` | Tipo | Regla |
|---|---|---|
| `origen`, `destino` | string | obligatorios |
| `distancia_km` | número o `null` | puede quedar pendiente; no se inventa |
| `piso_origen`, `piso_destino` | entero | 0 = planta baja |
| `elevador_origen`, `elevador_destino` | booleano | |
| `acceso` | string | p. ej. `"normal"` |

Respuesta (`CotizacionCreada`): `{"cotizacion_id": "COT-001", "estado": "awaiting_images"}`. Identifica la **solicitud**; todas las fotos y grupos cuelgan de ese `cotizacion_id`. Se crea **una sola vez**: una segunda toma nunca crea otra cotización.

### 3.2 Identificación del grupo

No existe un endpoint para crear grupos: `grupo_id` es una **cadena opaca elegida por el cliente** (p. ej. `"sala-01"`) y el grupo existe desde su primera fotografía. Cada fotografía pertenece a una solicitud y a **un** grupo. `[PROPUESTO]`. Pendiente: quién genera el `grupo_id` (P3 o servidor) y su formato (§9, D-01).

### 3.3 Capturar y enviar fotografía — `POST /api/ai/cotizaciones/{cotizacion_id}/analizar` `[PROPUESTO]`, ruta de P1, `multipart/form-data`

| Campo | Tipo | Descripción |
|---|---|---|
| `grupo_id` | string | Habitación o conjunto de objetos. |
| `imagen` | archivo | JPEG/PNG/WebP según soporte validado. |
| `accion_id` | string, opcional | Relaciona la foto con una pregunta previa (`AccionRequerida.id`). |

El servidor valida tamaño, formato, propiedad de la solicitud y número de tomas, y **asigna el número de intento** (el cliente no lo envía). Una foto adicional que responde una acción usa esta misma ruta y cuenta como toma. No se envían claves de IA desde el navegador. Respuesta: CT-002. **No existe esquema Pydantic para esta petición en P2** (es un formulario; se valida en la ruta).

## 4. CT-002 — Inventario y evidencia `[PROPUESTO]` `[ESQUEMA P2]`

`ResultadoAnalisis`: `cotizacion_id`, `grupo_id`, `intento` (1–2), `estado`, `calidad` (`ok` | `repetir`), `motivo` (obligatorio si `repetir`), `objetos[]`, `acciones_requeridas[]`.

`ObjetoInventario`: `id` (lo asigna el servidor a líneas nuevas), `grupo_id`, `catalogo_id`, `nombre`, `categoria`, `cantidad`, `medidas_cm`, `origen_medidas`, `contenido`, `peso_unitario_kg`, `origen_peso`, `requiere_revision`.
Invariantes (P2): `medidas_cm` es `null` ⇔ `origen_medidas = "desconocido"`; `peso_unitario_kg` es `null` ⇔ `origen_peso = "desconocido"`.

`AccionRequerida`: `id`, `objeto_id` (opcional; `otra_fotografia` es del grupo), `grupo_id`, `tipo` (`otra_fotografia` | `confirmar_contenido` | `confirmar_peso` | `confirmar_medidas`), `pregunta`, `metodos_permitidos` (`descripcion` | `fotografia` | `peso_manual` | `desconocido`), `bloquea_cotizacion`.

### 4.1 Calidad de la fotografía ≠ suficiencia de información (COR-005)

- `calidad` describe **solo** si la imagen es técnicamente utilizable (`ok` | `repetir`).
- `estado` y `acciones_requeridas` describen si **falta información** para cotizar.
- Ejemplo: cinco cajas cerradas en una foto nítida → `calidad="ok"`, `estado="awaiting_information"`, acción `confirmar_contenido` con `objeto_id` de las cajas, `bloquea_cotizacion=true`. La foto es adecuada; no revela contenido ni peso.
- Un `ResultadoAnalisis` con `calidad="ok"` **no implica** inventario suficiente, y `repetir` **no implica** que falte información de objetos.

### 4.2 Pesos: desconocido, estimado, confirmado (COR-006) — verificado contra `PesoRango` de P2

`peso_unitario_kg` es un rango **por unidad**, en kg:

| Campo | Regla (P2) |
|---|---|
| `estimado` | **Obligatorio** cuando existe peso; número `> 0`. |
| `min`, `max` | **Opcionales** (pueden ser `null`); si existen, `> 0`. |
| Coherencia | si hay `min`: `min ≤ estimado`; si hay `max`: `max ≥ estimado`. |
| Peso desconocido | `peso_unitario_kg = null` **y** `origen_peso = "desconocido"`. **Nunca `0`** ni `{estimado: 0}` (0 no cumple `> 0`). |

Estados del dato (según `origen_peso`; el contrato **no** tiene un campo "confirmado" por línea):

| Estado | Condición |
|---|---|
| **Desconocido** | `null` + `origen_peso="desconocido"` |
| **Estimado** | `origen_peso` = `catalogo` o `estimacion_ia` (con `estimado`, y `min`/`max` si se conocen) |
| **Confirmado** | `origen_peso="usuario"` (peso manual del cliente) |

Las mismas reglas valen para `medidas_cm` / `origen_medidas`. "Inventario confirmado" (CT-004b) significa que el cliente aprobó la lista, no que cada peso sea una medición.

### 4.3 Consolidación entre fotografías del mismo grupo (COR-002)

Reglas contractuales (original §1 y CT-004):

1. Cada fotografía pertenece a una solicitud y a un grupo identificado.
2. La segunda fotografía **complementa o actualiza** el inventario del mismo grupo; la respuesta es el **inventario consolidado del grupo**, no el delta.
3. **No se suman** automáticamente cantidades de fotos distintas del mismo grupo.
4. Los objetos ya identificados/confirmados que **no aparecen** en la segunda foto **se mantienen**.
5. Si hay nueva evidencia sobre un objeto existente, **se actualizan** sus características (contenido, medidas, peso) conservando su `id`.
6. Si no se puede determinar si un objeto es nuevo o repetido: **confirmación humana** (`requiere_revision=true` + acción). Ver D-03 sobre el `tipo` de acción.
7. La segunda toma **no crea otra cotización**; mismo `cotizacion_id`, `intento=2`.
8. El contenido de una caja **no es carga independiente**: es el atributo `contenido` de su línea.

**Escenario de referencia** (grupo `sala-01`):

| | Foto 1 (`intento=1`) | Foto 2 (`intento=2`) | Inventario consolidado |
|---|---|---|---|
| Sofá | 1 | — | **1** (se mantiene) |
| Mesa | 1 | — | **1** (se mantiene) |
| Televisor | 1 | — | **1** (se mantiene) |
| Cajas cerradas (contenido desconocido) | 5 | — | se **reemplaza** por las 3 líneas siguientes |
| Cajas con ropa | — | 2 | **2** |
| Cajas con libros | — | 2 | **2** |
| Cajas con utensilios | — | 1 | **1** |

**Total consolidado = 3 + 2 + 2 + 1 = 8 objetos (suma de `cantidad`), no 13.** Las 5 cajas de la foto 1 y las 5 de la foto 2 son las mismas cajas con contenido ahora conocido. Se llegó sin pedir confirmación porque 2+2+1 = 5 coincide con las cajas de contenido desconocido; si no coincidiera (p. ej. 6 vs 5), se pide confirmación humana (regla 6).

## 5. CT-003 — Catálogo `[PROPUESTO]` `[ESQUEMA P2]` (rama `p2-catalogo`)

Propuesto en el original: `buscar_objeto(nombre, categoria, contenido=None) -> CatalogItem | None`, función Python (mismo backend, no HTTP), con resultado `id`, `nombre`, `categoria`, `medidas_cm`, `peso_unitario_kg {min, estimado, max}`, `fuente`.

**Disponible en `origin/feature/p2-catalogo` @ `724683e` (código de la rama; no integrado en `develop`, sin ejecutar por P1):** `buscar_objeto(db, nombre, categoria=None, contenido=None, tipo_servicio="mudanza") -> ItemCatalogo | None` y `enriquecer_objeto(db, objeto: ObjetoInventario, tipo_servicio="mudanza") -> ObjetoInventario`, ambas con sesión SQLAlchemy. `ItemCatalogo` = `id`, `nombre`, `categoria`, `contenido`, `medidas_cm`, `volumen_m3`, `peso_unitario_kg` (`PesoRango`), `requiere_2_personas`, `fuente`, `coincidencia`. `enriquecer_objeto` no pisa datos de origen `usuario`; sin coincidencia deja el objeto igual y marca `requiere_revision` si faltan medidas o peso; en una caja sin contenido completa medidas pero deja el peso desconocido y `requiere_revision=true`. Sin coincidencia → `None`; el agente marca desconocido o estimado justificado y pide revisión. Las cajas distinguen contenido (ropa, libros, herramientas…). P4 aporta 15–20 objetos y 3 vehículos; vehículo: ID, nombre, dimensiones interiores, capacidad m³, carga útil kg, referencia tarifaria (no confundir con peso bruto vehicular). `VehiculoCatalogo` incluye `dimensiones_interiores_cm`, `capacidad_m3`, `carga_util_kg`, tarifas y `ayudantes_base`. Pendientes en D-10.

## 6. CT-004 — Responder y confirmar `[PROPUESTO]`

> Los nombres de los modelos Pydantic (`RespuestaAccion`, `ConfirmacionInventario`) son `[PROPUESTA P1]`: el original define rutas y campos del JSON, no clases. P2 aún no tiene esquemas de CT-004.

### 6.1 Responder una solicitud de información — `POST /api/ai/cotizaciones/{cotizacion_id}/responder` (JSON)

| Campo | Tipo | Cuándo |
|---|---|---|
| `accion_id` | string | siempre; la acción a la que se responde |
| `metodo` | `descripcion` \| `peso_manual` \| `desconocido` | siempre (debe estar en `metodos_permitidos` de la acción) |
| `descripcion` | string | `metodo="descripcion"` |
| `peso_unitario_kg` | número `> 0` | `metodo="peso_manual"` (kg por unidad) |

- Ejemplo original: `{"accion_id":"act-001","metodo":"descripcion","descripcion":"Tres cajas contienen ropa y dos contienen libros."}`.
- `metodo="fotografia"` **no** se envía aquí: la fotografía complementaria usa CT-001b con `accion_id`.
- `peso_manual`: el original dice que "se especifican objetos/cantidades si no es un peso uniforme"; **no define el formato** → D-02. Interpretación P1 (a validar): un número positivo se guarda como `{min: null, estimado: valor, max: null}` con `origen_peso="usuario"`.
- `desconocido`: se registra tal cual; **no** se inventa peso ni contenido.
- Una descripción que diferencia contenidos **divide** la línea en líneas por contenido (ver escenario en §4.3).
- Respuesta: estructura CT-002 con el inventario consolidado del grupo y acciones pendientes actualizadas. Estados posibles: `awaiting_information` (quedan acciones), `awaiting_confirmation` (todo resuelto), `manual_review` (persiste un dato crítico), `failed`.

### 6.2 Confirmar inventario — `POST /api/ai/cotizaciones/{cotizacion_id}/confirmar` (JSON)

| Campo | Tipo | Descripción |
|---|---|---|
| `objetos` | lista de `ObjetoInventario` | **inventario completo editado**; el cliente puede agregar, corregir o eliminar líneas |
| `confirmado` | booleano | `true` |

El servidor asigna `id` a líneas nuevas, valida las existentes, persiste, verifica que no queden bloqueos y **solo entonces** ejecuta CT-005. Si un peso desconocido afecta la capacidad → `estado="manual_review"` con `motivo`; no cotiza definitivamente. Reintentar la confirmación **no duplica** el caso. Resultados por estado: `calculating` → `completed` (con `ResultadoCotizacion`), `manual_review`, `failed`; `409` si el estado no permite confirmar.

## 7. CT-005 y CT-006

### 7.1 CT-005 — Cálculo y entrega `[PROPUESTO]` `[ESQUEMA P2]`

Funciones propuestas para P2: `calcular_cotizacion(cotizacion_id, inventario_confirmado, traslado)`, `generar_pdf(cotizacion_id)`, `registrar_caso(cotizacion_id)`, `guardar_estado(cotizacion_id, estado, inventario, acciones)`, `recuperar_estado(cotizacion_id)`. P1 las invocará como funciones Python (mocks hasta que existan). Reglas: volumen = Σ cantidad × medidas, +15 % de margen **una sola vez**; peso total y máximo solo con todos los pesos conocidos; vehículo por volumen, peso conservador (máximo) y dimensiones; sin vehículo adecuado o datos críticos faltantes → revisión manual. Una recomendación preliminar no garantiza que todo quepa.

`GET /api/cotizaciones/{cotizacion_id}` → `ResultadoCotizacion`: `cotizacion_id`, `estado`, `volumen_m3`, `volumen_con_margen_m3`, `peso_estimado_kg`, `peso_maximo_estimado_kg`, `vehiculo {id, nombre, capacidad_m3, carga_util_kg}`, `ayudantes`, `precio {min, max, moneda}`, `pdf_url`, `caso_id` (+ `motivo` e `inventario[]` en P2). PDF y caso solo se declaran listos si realmente se generaron.

**Visibilidad cliente / negocio** (decisión de producto; el esquema de P2 no la implementa, D-07):

| Cliente | Negocio |
|---|---|
| Captura fotos; responde solicitudes de información; revisa y confirma su inventario; recibe cotización, precio estimado y PDF | Inventario completo; volumen y peso; vehículo y ayudantes recomendados; alertas logísticas; consumo y costos de IA |

Las decisiones logísticas corresponden al negocio. No se emiten recomendaciones logísticas definitivas si faltan datos indispensables.

### 7.2 CT-006 — Consumo de IA `[PROPUESTO]` `[ESQUEMA P2]`

`registrar_consumo_ia(evento)` — una entrada por cada intento real al proveedor, incluidos fallidos/reintentos con consumo. `EventoConsumoIA`: `request_id` (único), `cotizacion_id`, `empresa_id`, `proveedor`, `modelo`, `tokens_entrada`, `tokens_salida`, `tokens_razonamiento`, `imagenes`, `costo_estimado_usd`, `version_tarifa`, `latencia_ms`, `estado`, `simulado`, `fecha`. Datos del proveedor, no del modelo generativo; desconocido = `null` (distinto de 0); no duplicar tokens de razonamiento ya incluidos; costo estimado con tarifa versionada. El panel del negocio muestra costo por cotización, acumulado y cantidad de imágenes/cotizaciones, excluye Mock del consumo real y **señala cuando faltan registros de costo**. Control financiero avanzado: fuera del MVP.

## 8. Cotejo: lo verificado como coincidente (original ↔ P2 ↔ este documento)

Por lectura de `contrato.py` @ `8f08f28`: valores de `Estado` (8), `Calidad`, `OrigenDato`, `TipoAccion`, `MetodoRespuesta`; campos de `Traslado`, `SolicitudCotizacion`, `CotizacionCreada`; campos e invariantes de `ObjetoInventario`, `AccionRequerida`, `ResultadoAnalisis` (incl. `motivo` obligatorio si `repetir`, `intento` 1–2); `PesoRango` (estimado obligatorio, min/max opcionales, coherencia); campos de `ResultadoCotizacion`, `VehiculoResumen`, `PrecioRango`; los 15 campos de `EventoConsumoIA`; envelope de error y códigos 404/409/422; empresa `demo`.

## 9. Diferencias y pendientes de coordinación

| ID | Con | Diferencia / hueco | Propuesta |
|---|---|---|---|
| D-01 | P2/P3 | CT-001b no tiene schema ni ruta en P2; no se define quién genera `grupo_id` ni límites de tamaño/formato (HEIC) | P3 genera `grupo_id` opaco; P1 valida el multipart en su ruta |
| D-02 | P1/P2/P3 | No hay esquemas de CT-004. El original no define el formato de `peso_manual` con objetos/cantidades no uniformes | Definir `RespuestaAccion` y `ConfirmacionInventario`; para peso no uniforme, lista `[{objeto_id, cantidad, peso_unitario_kg}]` |
| D-03 | P1/P2 | `TipoAccion` no cubre "¿es un objeto nuevo o repetido?" / conflicto de cantidades (regla 6 de §4.3) | Añadir `confirmar_cantidad`; interino: `requiere_revision=true` y resolución en CT-004b |
| D-04 | P1/P2 | P2 agrega límites que el original no tiene: `cantidad ≤ 500`, `objetos ≤ 200`, medidas `(0, 2000]` cm, `motivo`/`pregunta ≤ 500`, `nombre ≤ 120`, `contenido ≤ 200`, `request_id ≤ 100`, `Codigo = ^[a-z_]+$` (afecta `tipo_servicio`, `acceso`, `estado` de consumo) | Aceptar o documentarlos como contrato |
| D-05 | P1/P2/P3 | `extra="forbid"` en modelos de entrada/CT-002/CT-006: cualquier campo nuevo rompe a los otros roles | Cambios de esquema solo con aviso previo |
| D-06 | P1/P2 | Original: `mock` identifica datos de prueba "a nivel de ejecución"; `ResultadoAnalisis` no tiene campo `simulado` (solo CT-006) y `forbid` impide añadirlo | Añadir `simulado: bool = False` a `ResultadoAnalisis` o marcarlo en cabecera `X-Simulated`; requerido para no confundir Mock con real |
| D-07 | P2/P3 | `ResultadoCotizacion` expone vehículo, ayudantes y pesos sin distinguir cliente de negocio | Vistas/serializadores separados (cliente vs panel) |
| D-08 | P2 | `peso_maximo_estimado_kg` "si todos los pesos son conocidos": ¿qué ocurre si `max=null` pero `estimado` existe (p. ej. peso manual)? | Tratar `max=null` como "máximo desconocido" → `manual_review`, o usar `estimado` solo si es `usuario` |
| D-09 | P1/P3 | En `intento=2` con imagen inutilizable, `calidad="repetir"` sugiere otra foto pese al límite | P3 decide mostrar la cámara solo por `acciones_requeridas` (sin `otra_fotografia` ni método `fotografia` al agotar tomas), no por `calidad` |
| D-10 | P2/P4 | CT-003 ya tiene esquemas y funciones en `p2-catalogo` (`ItemCatalogo`, `VehiculoCatalogo`; BD con `largo/ancho/alto_cm`, API con `medidas_cm`). Quedan: (a) integración en `develop` y pruebas verificadas por P1; (b) las funciones exigen sesión SQLAlchemy y PostgreSQL (`pg_trgm`), por lo que P1 usa un adaptador y un fake hasta entonces; (c) el original llamaba `CatalogItem` al resultado y P2 `ItemCatalogo`, con campos extra (`volumen_m3`, `requiere_2_personas`, `coincidencia`); (d) ids/categorías de ejemplo difieren (`sofa-3` vs `sofa-3-plazas`; `muebles` vs `sala`) | Integrar, y confirmar nombres y ids definitivos del catálogo |
| D-11 | P2/P3 | Rutas del panel del negocio (listar, detalle) no definidas en el original; P2 propone `GET /api/consumo-ia` | Acordar rutas y filtro por empresa |
| D-12 | P2 | `errors.py` mapea 400/401/403/404/405/409/422/500; **faltan 413, 429, 503** del original | Añadirlos antes de AI-004 |
| D-13 | P2 | Firmas de `guardar_estado`/`recuperar_estado` solo conceptuales; el plan de P2 las lista sin parámetros | Fijar firmas en bloque 2 de P2 |
| D-14 | P2 | `p2-catalogo` @ `724683e` inspeccionada: aporta CT-003 y `enriquecer_objeto`, pero es una rama aparte (no en `develop`), **no probada por P1**, y su `main.py` registra solo el router del catálogo; el `Dockerfile`/`docker-compose.yml` de P2 también cambian (`docker-compose.yml`) | Esperar integración; reinspeccionar antes de conectar el adaptador real |
