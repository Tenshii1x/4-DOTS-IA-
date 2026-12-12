# Roadmap de features de P1 (AI-001 … AI-010)

Total: **570 min + 30 min de contingencia** (10 h). Una rama (`feature/ai-agent`), un commit por feature, sin avanzar sin revisión. Convención de commit: `tipo(ai): descripción`.

| ID | Feature | Min | Depende de |
|---|---|---|---|
| AI-001 | Contexto y arquitectura | 30 | — |
| AI-002 | Inicialización Python, contratos y Mocks | 60 | AI-001 |
| AI-003 | Laboratorio básico de pruebas | 30 | AI-002 |
| AI-004 | Procesamiento de imágenes y proveedor de IA | 60 | AI-002, clave API |
| AI-005 | Registro de consumo y costos | 30 | AI-004 |
| AI-006 | Reconocimiento y conteo | 60 | AI-004 |
| AI-007 | Evaluación de evidencia y segunda toma | 60 | AI-006 |
| AI-008 | Dimensiones, peso e inventario | 60 | AI-006, `buscar_objeto` (P2) |
| AI-009 | Orquestación e intervención humana | 90 | AI-007, AI-008 |
| AI-010 | Integración, pruebas y auditoría | 90 | todas, P2/P3 |

> Nota: el consumo básico se registra desde la **primera llamada real** (AI-004) aunque AI-005 no esté completa.

---

## AI-001 — Contexto y arquitectura (30 min) ✅
- **Objetivo**: documentar contexto, arquitectura MVP, roadmap, dependencias y contratos propuestos.
- **Alcance**: `docs/ai/*`, `docs/contracts/API_CONTRACTS.md`, `.local-ai/` en `.gitignore`. Sin código ni llamadas externas. Incluye las correcciones COR-001 a COR-006 de la auditoría.
- **Dependencias**: inspección de repo y ramas de P2/P4.
- **Aceptación**: documentos coherentes; arquitectura y roadmap definidos; privacidad contemplada; contratos cotejados con el original y con los esquemas de P2, con diferencias abiertas listadas (D-01…D-14) sin afirmar compatibilidad total; reglas de consolidación, segunda toma y rangos de peso documentadas; separación cliente/negocio; sin commits ni llamadas a IA.
- **Pruebas**: `git diff --check`; revisión manual de enlaces y consistencia.
- **Commit**: `docs(ai): define contexto, arquitectura y roadmap del agente de IA (AI-001)`

## AI-002 — Inicialización Python, contratos y Mocks (60 min)
- **Objetivo**: esqueleto del módulo, modelos Pydantic y proveedor Mock determinista.
- **Alcance**: `backend/app/ai_agents/{config,contracts,providers/base,providers/mock,tools}.py`, escenarios Mock, `requirements-ai*.txt`, estructura de pruebas. `BackendTools` con fake. Si la rama de P2 no está integrada, esquemas locales equivalentes marcados `TODO` para sustituir por `app.schemas.contrato`.
- **Dependencias**: AI-001; coordinación con P2 sobre `schemas/contrato.py`.
- **Aceptación**: modelos validan ejemplos CT-002/CT-006; Mock devuelve resultados válidos con `simulado=true`; `AI_PROVIDER` por defecto `mock`; `pytest` verde sin red.
- **Pruebas**: validación de esquemas (válidos/ inválidos: `0` en lugar de `null`, `repetir` sin motivo), determinismo del Mock, marcado simulado.
- **Commit**: `feat(ai): contratos Pydantic y proveedor Mock del agente (AI-002)`

## AI-003 — Laboratorio básico de pruebas (30 min)
- **Objetivo**: página móvil para subir fotos y ver el resultado del agente.
- **Alcance**: `experiments/ai/lab/server.py` + `static/index.html` (laboratorio independiente en el puerto 7860, no dentro del backend de P2), `capture="environment"`, recepción multipart, insignia MOCK/REAL, JSON, protección por `AI_LAB_TOKEN`, `AI_LAB_ENABLED=false` por defecto. Guía de Cloudflare Tunnel (manual).
- **Dependencias**: AI-002.
- **Aceptación**: desde el teléfono (túnel) se sube una foto y se ve la respuesta Mock; sin token → 401; deshabilitado → 404.
- **Pruebas**: `TestClient` (401/404/200, tamaño máximo), prueba manual móvil.
- **Commit**: `feat(ai): laboratorio web ligero para pruebas móviles (AI-003)`

## AI-004 — Procesamiento de imágenes e integración con OpenRouter (60 min) ✅ (pendiente de auditoría y de primera prueba real)
- **Objetivo**: procesar fotos con seguridad y conectar el laboratorio a OpenRouter (una API Key, varios modelos), con Mock por defecto.
- **Alcance implementado**: `imagenes.py` (Pillow); `providers/openrouter.py` (HTTPX asíncrono, JSON Schema estricto, prompt versionado, `require_parameters`, sin fallbacks); `config.py`, `controles.py`, `consumo.py` (registro `usage.jsonl` por intento con rol/reintento); selector de modelos, confirmación explícita, procesamiento, tokens, costo, latencia, incertidumbres y comparación manual en memoria en el laboratorio; plazo de recepción, límite global de solicitudes, concurrencia y llamadas por cotización.
- **COR-002/COR-003**: validación semántica del libro de consumo y aislamiento del entorno de las pruebas (ARCHITECTURE §13.5).
- **COR-001**: reserva persistente antes de cada llamada real y resultado asociado (ARCHITECTURE §13.5).
- **Anexo y ajustes AJ-001…AJ-006**: roles `AI_PRIMARY_MODEL=google/gemini-3.5-flash-lite` y `AI_REVIEW_MODEL=qwen/qwen3.8-flash` (configurables), razonamiento por modelo, clasificación de contenedores, evidencia derivada de la foto y atribución; `AI_CASCADE_ENABLED` reservada. Las reglas de escalamiento están documentadas (ARCHITECTURE §13.3), **no implementadas**.
- **Fuera de alcance (features posteriores)**: suficiencia de evidencia/segunda toma (AI-007), dimensiones/pesos/consolidación (AI-008), agregación y consulta de consumo (AI-005).
- **Pruebas**: todas con transporte simulado, sin red ni consumo. **La primera llamada real requiere autorización expresa de P1** (procedimiento en `experiments/ai/lab/README.md`).
- **Commit sugerido**: `feat(ai): procesamiento de imágenes e integración con OpenRouter (AI-004)`

## AI-005 — Estadísticas de consumo y adaptador CT-006 (30 min) ✅ (implementada y verificada con pruebas simuladas; pendiente de auditoría)
- **Objetivo**: explotar el libro de consumo ya validado (`usage.jsonl`, COR-001/002) con estadísticas de solo lectura, una proyección hipotética, exportación CSV y una transformación comprobable hacia el contrato CT-006 de P2.
- **Implementado**: `estadisticas.py` (agregación; endpoints `GET /consumo/estadisticas`, `/consumo/proyeccion`, `/consumo/estadisticas.csv` con el token del laboratorio; sección «Consumo IA» en la interfaz) y `ct006.py` (transformación + interfaz `DestinoCT006`; **no** sincroniza con PostgreSQL, no importa SQLAlchemy y no se ejecuta sola). `RegistroUso.leer_libro(bloquear=False)`: lectura bajo el cerrojo de escritura que nunca marca el registro como no fiable.
- **No implementado (deliberadamente)**: panel empresarial, facturación, sincronización real con P2, cambios al contrato de P2, el agente investigador del catálogo.
- **Propuesta posterior al MVP (no implementada)**: *agente investigador del catálogo*: ante un objeto desconocido, consulta fuentes públicas, propone dimensiones/peso con fuente y confianza y lo deja **pendiente de validación humana** (nunca sobrescribe datos validados). Requiere en P2 una tabla de objetos pendientes y un seed que no pise datos validados.
- **Aceptación**: reserva + resultado = un intento; costos en `Decimal`; desconocido ≠ 0; tokens de razonamiento no se suman dos veces; proyección solo con muestra suficiente; CSV sin datos sensibles; adaptador con ids estables e incompatibilidades explícitas.
- **Pruebas**: `tests/test_estadisticas.py` y `lab/tests/test_lab_consumo.py` (46 nuevas; suite total 522).
- **Commit sugerido**: `feat(ai): estadísticas de consumo y adaptador preliminar CT-006 (AI-005)`

## AI-006 — Reconocimiento, clasificación y conteo (✅ implementada; verificada solo con simulación)
- **Objetivo**: nombres específicos con variante cuando la imagen lo permite, conteo por unidad (sin doble conteo), cajas distinguidas de muebles y equipos, y dudas tipificadas, sin inventar marcas, medidas ni pesos.
- **Implementado**: prompt `vision-v3` (antes `vision-v2`; cambio de contenido ⇒ nueva versión, visible en cada reserva/evento de consumo); campo `tipo_incertidumbre` en el esquema estricto (`clasificacion`, `cantidad`, `visibilidad_parcial`, `variante`, `contenido`, `duplicado`); reglas locales deterministas `reconocimiento.py` (familias y variantes de sofás, lámparas, plantas, mesas, torres/monitores y cajas; descarte con motivo y solo con evidencia explícita (COR-008: instalaciones fijas, reflejos, partes de mueble y contenido de caja; ante la duda se conserva y se registra la incertidumbre); marcas de duda sin tocar cantidades); evaluación `evaluacion.py` + `experiments/ai/evaluacion/{preparar_p4,evaluar}.py`; escenarios Mock `reco_variantes|reco_oficina|reco_cajas` (**ficticios**: ejercitan reglas, no miden modelos); el laboratorio muestra tipo de duda, origen (modelo/regla local) y «No contados como objetos propios».
- **Contratos**: sin cambios en CT-002/CT-004. Las dudas tipificadas y los descartes viven solo en `RespuestaAgente` (interno); `ResultadoAnalisis` no recibe campos nuevos. La réplica provisional se alineó con `origin/feature/backend` @ `cfdf0ec` (`confirmar_cantidad`, límites nombre ≤120, categoría ≤60, `catalogo_id` ≤80, `grupo_id` ≤60, 1–500 por objeto, ≤200 objetos). AI-006 **no genera** `confirmar_cantidad` (AI-007): solo garantiza que el esquema lo acepta y registra la duda de cantidad.
- **Qué NO hace**: no corrige cantidades (las dudosas se registran), no asigna variantes de catálogo (`catalogo_id`, AI-008), no fusiona filas, no estima tamaño de cajas sin evidencia, no pide segunda foto.
- **Referencias de evaluación (P4)**: `origin/feature/productodemo` @ `a0d5d1c` (`docs/p4-producto-demo/casos_demo/`: 7 fotos Pexels, `escenarios.json`, `esperados/`, `inventario_referencia.csv`) y catálogo `origin/feature/p4-seeds` @ `41e1927` (66 objetos). **Todos sus inventarios son ilustrativos** (datos «estimado», sin verificación independiente); `i2` de c1/c3 son recortes de la toma 1, la foto mala de c2 es simulada y el contenido de las cajas de c3·i2 se declara, no se ve. Discrepancias: c3 cuenta 6 cajas (Mock `sala_cajas`, 5); la foto de c3 incluye una mochila no listada y un objeto blanco que P4 dice no contar; las referencias usan nombres/`catalogo_id` de catálogo («Sofá 3 plazas») que el modelo no produce literalmente (el emparejamiento tolera sinónimos/numerales); categorías mezcladas (escritorio en `recamara`).
- **Niveles de evaluación**: *simulada* (Mock) → solo valida mecanismo; *ilustrativa* → comparación informativa (identificados/omitidos/adicionales, cantidades), sin precisión ni recall; *verificada + resultado real (procedencia deducida de los metadatos, no del argumento; COR-008.3)* → precisión y recall por unidades, exactitud de conteo y de clasificación. Hoy **no existe ninguna referencia verificada** ni resultado real medido: ninguna cifra de precisión.
- **Limitaciones**: las reglas miran solo el texto de las detecciones; un modelo que escribe «Sofá» y cuenta 3 queda registrado como duda, no corregido; los motivos de descarte usan listas de palabras en español; sin llamadas reales no hay medición de Gemini/Qwen (comandos en `experiments/ai/lab/README.md`).
- **Pruebas**: 112 nuevas (`test_reconocimiento.py`, `test_evaluacion.py`, `lab/tests/test_evaluacion_cli.py`, una en `test_lab_api.py`); suite total 814. Dos expectativas previas se ajustaron por motivo justificado: `PROMPT_VERSION == "vision-v3"` y las incertidumbres de un caso del laboratorio que ahora incluyen la duda de variante.
- **Commit sugerido**: `feat(ai): reconocimiento, clasificación y conteo de objetos (AI-006)`

## AI-007 — Calidad de evidencia y segunda fotografía (✅ implementada; verificada solo con Mock)
- **Objetivo**: decidir si la evidencia basta, preguntar lo que falta y integrar una segunda fotografía (máx. 2 por grupo) sin perder ni duplicar nada.
- **Implementado** (`evidencia.py`, lógica pura sobre el agente de una toma; sin endpoints de producción ni persistencia → AI-009): niveles de evidencia (`invalida_tecnica` —la rechaza `imagenes.py` antes del agente y no consume foto—, `insuficiente_visual`, `insuficiente_semantica`, `incompleta`, `suficiente`); acciones del contrato real de P2 (`otra_fotografia`, `confirmar_contenido`, `confirmar_cantidad`, `confirmar_peso`, `confirmar_medidas`) sin repetir ni preguntar lo ya contestado; `EstadoGrupo` serializable; `incorporar_toma`, `responder`, `registrar_fallo_tecnico`; estados `awaiting_information`, `awaiting_confirmation`, `manual_review`, `failed` (nunca `completed`/`calculating`).
- **Reglas**: una caja cerrada es foto `ok` → `confirmar_contenido` (nunca `otra_fotografia`); foto nítida sin objetos → insuficiencia semántica; **la 2.ª toma no suma** (coincidente = una vez, previo ausente = se conserva, nuevo = se añade, cantidad distinta = se conserva la previa y se pregunta, «Sofá» ~ «Sofá de tres plazas» = posible duplicado); cajas con contenido en la 2.ª foto **no** se suman a las cerradas de la 1.ª (8 objetos, no 13); lo que la persona dijo no se pisa; una tercera foto o repetir la misma imagen se rechazan (409) sin llamar al proveedor; un fallo técnico no consume foto ni toca el inventario y sigue a P2 (`services/cotizaciones.py`: `failed` antes del umbral; al 3.º fallo acumulado → `manual_review` con motivo y no se aceptan más análisis); 2.ª foto insuficiente → se conserva el inventario y se permiten aclaraciones manuales; dos fotos insuficientes o un dato indispensable desconocido tras las dos fotos → `manual_review` con motivo.
- **Laboratorio**: casilla «Modo grupo»; muestra calidad de la evidencia, objetos, preguntas con su control de respuesta, fotos usadas/restantes, comparación 1.ª/2.ª, inventario consolidado, estado y motivo de revisión; **solo Mock hasta AI-009** (COR-009.1: el navegador controla el estado, los ids y los contadores, así que `/grupo/analizar` rechaza con 403 `grupo_solo_mock` cualquier análisis real antes de reservar consumo; el análisis individual conserva todos sus controles); alertas visibles de calidad insuficiente, insuficiencia semántica, caja cerrada, revisión manual y fallo técnico, contador permanente de fotos, distintivo simulada/real y botón «Probar el rechazo de una 3.ª foto» (COR-009.3). Instrucciones en `experiments/ai/lab/README.md`.
- **Qué NO hace** (otras features): estimar pesos/medidas ni refinar el reparto de contenido de cajas (AI-008), persistir el grupo, exponer `/ai/cotizaciones/...` ni tocar el frontend (AI-009), otro prompt (sigue `vision-v3`; la segunda toma se analiza con el mismo prompt y se *concilia* después, para no sesgar al modelo).
- **Compatibilidad / hallazgos para AI-009** (lectura de `frontend/src/api.ts`, sin modificarlo): `responder()` acepta los campos de `RespuestaAccion` (`accion_id`, `metodo`, `descripcion`, `peso_unitario_kg`) y el frontend ya envía `descripcion|peso_manual|desconocido`. Pendientes de coordinar con P3: (1) `analyzePhotos` crea un grupo distinto por foto (`zona-N`) y no envía `accion_id` al responder con foto; (2) solo enlaza acciones que traen `objeto_id`: `otra_fotografia` y la `confirmar_cantidad` general van sin `objeto_id` y no se verían; (3) no lee `calidad`/`motivo`; (4) al confirmar manda `contenido: null` y `origen_peso: "catalogo"` siempre, lo que borraría el contenido/peso que dio la persona.
- **Pruebas**: `test_evidencia.py` (62) y `lab/tests/test_lab_grupo.py` (20); suite total 972 aprobadas, 1 omitida.
- **Commit sugerido**: `feat(ai): calidad de evidencia, aclaraciones y segunda fotografía (AI-007)`

## AI-008 — Integración del catálogo, dimensiones y pesos (✅ implementada; verificada con doble de P2 y Mock, pendiente de comprobar en Docker)
- **Objetivo**: enriquecer cada objeto reconocido con dimensiones, peso (min/estimado/max), `catalogo_id` y el ORIGEN de cada dato, usando el catálogo real de P2 sin crear otro ni duplicar su lógica.
- **Implementado** (`enriquecimiento.py`, `verificar_catalogo.py`, ajustes en `agents/analisis.py`, `evidencia.py`, `tools/fake.py`):
  - **Adaptador `AdaptadorCatalogoP2`**: `BackendTools` real sobre `buscar_objeto`, `enriquecer_objeto` y `listar_catalogo` de P2. Recibe la sesión del llamador (atada a su hilo, sin commit) o una **fábrica** de sesiones (recomendada: una sesión por lote, `rollback` + `close`, nunca abierta durante la llamada de IA). Distingue «sin coincidencias» (`None`) de **`CatalogoNoDisponible`** (error de base de datos): ante un fallo los datos quedan desconocidos y a revisión, **sin sustituir por el catálogo ficticio**.
  - **Política de coincidencia** (`evaluar`): `exacta`, `sinonimo`, `aproximada` (se acepta con `requiere_revision`), `variante_ambigua`, `incompatible`, `sin_coincidencia`, `catalogo_no_disponible`. «Sofá» no es «Sofá 3 plazas» mientras haya otras variantes (2 plazas, seccionales…); «Cama de perro» no es «Cama individual»; una caja no hereda el contenido de otra; una variante dicha que contradice al candidato lo descarta. El nombre original se conserva.
  - **Procedencia**: solo las coincidencias aceptadas pasan por `enriquecer_objeto` de P2 → `origen = catalogo`; lo que fijó la persona (`origen = usuario`) no se pisa; sin datos: `null` + `desconocido`, nunca `0`; rangos `min ≤ estimado ≤ max` los valida el contrato.
  - **Cajas**: sin contenido conservan peso `null` (con las medidas de la caja del catálogo); el contenido dicho («ropa», «utensilios»→cocina…) vuelve a consultar el catálogo; una mezcla o un contenido sin referencia no inventa peso; **reparto explícito** («2 de ropa, 2 de libros y 1 de utensilios») separa en líneas y la suma debe ser exacta (si no, `respuesta_invalida` y no cambia nada); sin cifras no se reparte; el contenido nunca se cuenta como objeto aparte; el peso manual se conserva.
  - **Integración con AI-007**: las acciones se reevalúan tras enriquecer (con el catálogo real la lámpara de pie ya no pregunta el peso); solo se retiran las preguntas de peso/medidas resueltas; un nombre ambiguo pregunta la variante («descríbelo o indica el peso») y aclararla (`«de tres plazas»`) completa los datos; la 2.ª foto conserva ids, cantidades y datos de la persona y precisa la variante; `reenriquecer()` completa lo pendiente cuando el catálogo vuelve.
  - **Comprobación funcional**: `python -m app.ai_agents.verificar_catalogo` (13 casos con los componentes reales, proveedor de IA simulado, solo lectura). Ver `ARCHITECTURE.md` §13.10.
- **Qué NO hace** (otras features): estimar con IA pesos de objetos fuera del catálogo (`estimacion_ia` queda disponible en el contrato pero no se usa), endpoints de producción y persistencia (AI-009), cambiar P2/P3/P4, seeds, tarifas o Docker. La consolidación entre tomas (§6.3) ya la hace `evidencia.py` (AI-007); AI-008 la alimenta con datos de catálogo.
- **Pruebas**: `test_enriquecimiento.py` (72, aisladas, con `doble_p2.py` sobre las 66 seeds reales) y `tests_postgres/test_catalogo_postgres.py` (9, solo lectura, solo en el contenedor). Suite aislada total: 1058 aprobadas, 1 omitida.
- **Límites conocidos**: la puntuación de `buscar_objeto` (pg_trgm) es de P2 y no se verificó aquí contra PostgreSQL; las seeds actuales tienen «?» en algunos nombres con tilde (p. ej. «Sof? seccional»); el laboratorio sigue con el catálogo ficticio (solo Mock).
- **COR-010 (coincidencias incompatibles)**: el puntaje de P2 no prueba equivalencia (`word_similarity` = 1,0 si la consulta contiene un alias: «Cama de perro» ⊃ «cama»). Un sinónimo exige que el nombre completo sea el artículo o un alias de P2 (leídos con `sinonimos_de`); palabras de más → `incompatible` sin datos, a revisión y con pregunta, sin llamar a la fusión de P2. «Televisor» genérico es `aproximada` (único modelo de 55″) y dar peso/cantidad/contenido no quita la revisión por medidas aproximadas. Comprobador con `--diagnostico`.
- **COR-011 (variantes de cajas y alias compartidos)**: se lee el índice de artículos activos con sus alias (una vez por lote) y se resuelve primero el nombre/alias completo: único dueño → su artículo (se guía a P2 con el contenido, que solo premia si su clave está en el texto); alias de varios artículos («aparador», «velador») → `variante_ambigua` sin elegir; el nombre propio gana a un alias compartido; un alias registrado manda sobre las heurísticas. `verificar_catalogo --barrido` comprueba todos los nombres y alias.
- **COR-012 (resolución exacta directa)**: un nombre o alias completo de un único artículo se aplica directamente desde el índice (datos con `ItemCatalogo.desde_modelo` de P2, fusión equivalente a `enriquecer_objeto` y protegida por una prueba de deriva contra P2 real); la búsqueda difusa solo se usa sin coincidencia completa («Mesa de cocina» ya no depende de que P2 no devuelva una caja).
- **COR-013 (sesiones)**: el índice del catálogo se materializa en modelos Pydantic dentro de la sesión activa (antes del rollback y cierre); ningún objeto ORM sale del contexto de consulta. El comprobador funcional con la fábrica real termina 13/13 y código 0.
- **Commit sugerido**: `feat(ai): integración del catálogo real, dimensiones y pesos (AI-008)`

## AI-009.A — Endpoint `/analizar` integrado con FastAPI y PostgreSQL (✅ implementado; verificado con Mock, doble de OpenRouter y PostgreSQL 16 desechable; pendiente de comprobar en Docker)
- **Objetivo**: que una fotografía enviada desde Postman o el frontend produzca un inventario reconocido, enriquecido con el catálogo real y persistido en PostgreSQL.
- **Endpoint**: `POST /api/ai/cotizaciones/{cotizacion_id}/analizar` (multipart: `imagen`, `grupo_id`, `accion_id` opcional; cabeceras `Idempotency-Key` / `X-Client-Action-ID`). Devuelve `ResultadoAnalisis` (contrato P2, sin campos extra); lo adicional va en cabeceras (`X-Simulado`, `X-Fotos-Usadas`, `X-Fotos-Restantes`, `Idempotent-Replayed`, `Retry-After`). Acepta `fotos` como alias de `imagen` (así lo manda hoy el frontend).
- **Servidor manda**: el intento, las fotografías usadas/restantes, el estado del grupo, el inventario previo y las acciones salen de PostgreSQL; el proveedor y el modelo salen del entorno del servidor (`AI_PROVIDER`…). Campos como `proveedor`, `modelo`, `escenario`, `intento` o `estado` enviados por el cliente se ignoran.
- **COR-014**: el cuerpo se recibe con tope de bytes acumulados (`AI_MAX_BODY_MB`) y plazo total (`AI_UPLOAD_TIMEOUT_S`) ANTES del analizador multipart (413 / 408), sin fiarse de `Content-Length`; y el endpoint hace **una sola llamada real por operación**: los reintentos automáticos internos de OpenRouter están desactivados aquí (`AI_MAX_RETRIES` no los reactiva).
- **Límites independientes**: 2 fotografías aceptadas por grupo, 6 por cotización (cambiar de `grupo_id` no reinicia), 3 fallos técnicos acumulados por grupo (el tercero → `manual_review`), 6 llamadas reales al proveedor por cotización (incluye reintentos), más tamaño, tasa, concurrencia y timeout de AI-004. Los fallos técnicos no consumen fotografía. Los rechazos ocurren antes de contactar al proveedor.
- **Idempotencia**: operación persistida (`ai_operaciones`: clave + huella del contenido). Repetir devuelve lo guardado sin proveedor, consumo, fotografía ni objetos nuevos; misma clave con otro contenido → 409; peticiones simultáneas → una sola ejecución; un resultado externo desconocido (reinicio o timeout) nunca se reenvía solo.
- **Persistencia**: tablas P2 (`inventario_items`, `acciones`, `grupos`, `consumo_ia`) vía los servicios de P2 + `ai_estados_grupo` y `ai_operaciones` (migración `5a1d0a9e0009`, solo P1). El estado del agente sobrevive a reinicios.
- **CT-006**: reserva `resultado_desconocido` confirmada antes de contactar al proveedor real, resultado idempotente con el mismo `request_id` (aleatorio, no derivado de un contador) y consumo simulado marcado como tal. Sin endpoints públicos de escritura.
- **Recuperación del catálogo**: los objetos que quedaron sin catálogo se guardan (`ai_estados_grupo.reenriquecer`); `servicio.reenriquecer_pendientes` reintenta SOLO esos objetos sin fotografía ni proveedor, y una segunda fotografía también los completa. El uso desde `/responder` es de AI-009.B.
- **No incluido (AI-009.B)**: `/responder` y `/confirmar`, el cálculo y la separación cliente/negocio.
- **Pruebas**: 41 aisladas (`tests/test_operacion.py`) + 19 (`tests/test_recepcion.py`) + 49 contra PostgreSQL real (`tests_postgres/test_endpoint_analizar.py`) + 33 de COR-014 (`tests_postgres/test_cor014.py`).
- **Commit sugerido**: `feat(ai): endpoint /analizar con persistencia, idempotencia y límites (AI-009.A)`

## AI-009 — Orquestación e intervención humana (90 min)
- **Objetivo**: máquina de estados completa con pausa/reanudación y revisión humana.
- **Alcance**: `orchestrator.py`, `router.py` (`/analizar`, `/responder`, `/confirmar`; esquemas de CT-001/CT-004 según `API_CONTRACTS.md`), persistencia vía `guardar_estado/recuperar_estado`, invalidación de confirmación al editar, paso a `calcular_cotizacion()`, aplicación de la consolidación de AI-008 en la 2.ª toma sobre el **mismo** `cotizacion_id`, y separación de lo que ve el cliente (flujo `/api/ai`) y el negocio.
- **Dependencias**: AI-007, AI-008; P2 estado y cálculo; P3 flujo.
- **Aceptación**: flujo foto → pregunta → respuesta → confirmación → cálculo; reanudación tras reinicio; transiciones inválidas → 409; errores del modelo → `manual_review`/`failed` sin perder datos; **la 2.ª foto del escenario de 8 objetos actualiza la misma cotización (sin cotización duplicada) y deja 8 objetos, no 13**; tras 2 tomas insuficientes no se pide una tercera (`manual_review` si falta algo indispensable); no se emiten recomendaciones logísticas definitivas con datos indispensables ausentes.
- **Pruebas**: recorridos completos con Mock (`sala_cajas_dos_tomas`) y `BackendTools` fake: foto 1 → `awaiting_information` (`calidad="ok"`, 5 cajas cerradas) → foto 2 → inventario consolidado de 8 objetos → `/confirmar` → una única llamada a `calcular_cotizacion()` y un único caso; reanudación tras reinicio; 409; idempotencia de `/confirmar`; 2.ª toma insuficiente → acciones manuales → `desconocido` → `manual_review`; `/analizar` con un 3.er intento rechazado.
- **Commit**: `feat(ai): orquestador con pausa, reanudación y revisión humana (AI-009)`

## AI-010 — Integración, pruebas y auditoría (90 min)
- **Objetivo**: integrar con P2/P3 y auditar costo, seguridad y calidad.
- **Alcance**: registro del router en `main.py` (coordinado), pruebas extremo a extremo, pruebas reales limitadas, revisión de logs/secretos (`git grep`, escaneo de `.env`), revisión del registro de consumo, README de P1, ensayo de demo móvil.
- **Dependencias**: todas; P2 y P3 listos.
- **Aceptación**: demo foto → PDF funcional; consumo total documentado; sin secretos en el repo; laboratorio desactivado por defecto; checklist de auditoría completa.
- **Pruebas**: suite completa verde sin red; prueba real controlada; revisión de Mock vs real.
- **Commit**: `test(ai): integración extremo a extremo y auditoría del agente (AI-010)`

---

## Contingencia (30 min)
Se reserva para: soporte HEIC, ajuste de prompts tras fotos reales de P4, latencia en demo o cambio de proveedor. Si se agota: recortar primero el laboratorio (usar Swagger `/docs`), después la consolidación avanzada; nunca el registro de consumo ni la privacidad.
