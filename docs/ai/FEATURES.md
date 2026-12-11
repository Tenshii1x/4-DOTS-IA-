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
- **Fuera de alcance (features posteriores)**: optimización del reconocimiento (AI-006), suficiencia de evidencia/segunda toma (AI-007), dimensiones/pesos/consolidación (AI-008), agregación y consulta de consumo (AI-005).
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

## AI-006 — Reconocimiento y conteo (60 min)
- **Referencias de evaluación (preparación; sin implementar):** escenarios y esperados de `origin/feature/productodemo` @ `6c507bf` (`docs/p4-producto-demo/casos_demo/`: `escenarios.json`, `esperados/*.json`, `inventario_referencia.csv`, fotos de licencia libre) y catálogo de `origin/feature/p4-seeds` @ `41e1927` (66 objetos). Objetos nuevos de P4 que el reconocimiento debe distinguir: `sofa-seccional-l`, `sofa-seccional-u`, `lampara-mesa` (vs `lampara-pie`), `credenza`, `cesta-almacenamiento`, `torre-computadora` (no confundirla con caja ni monitor), `planta-pequena-maceta`/`planta-mediana-maceta`/`planta-grande`, y cajas por tamaño × contenido (18, con `-varios`). Categoría `recamara` (ya no `dormitorio`).
- **Diferencias a resolver al preparar los escenarios:** el caso 3 de P4 son **6 cajas** (2 ropa, 2 libros, 1 cocina, 1 varios) → «8 unidades en 6 filas» (sofá + lámpara + cajas agrupadas por contenido); nuestro Mock `sala_cajas` usa 5 cajas (8 objetos). El caso 2 pide `calidad="repetir"` → `awaiting_information` + acción `otra_fotografia` (aún no generada por el agente: AI-007). `esperados/*.json` usan el formato CT-002 con `catalogo_id`/IDs de P4.
- **Objetivo**: detectar objetos visibles y cantidades por grupo.
- **Alcance**: `recognition.py`, prompt versionado, salida JSON estructurada, normalización de nombres hacia el vocabulario del catálogo, tratamiento de texto del usuario como dato.
- **Dependencias**: AI-004.
- **Aceptación**: lista de objetos con cantidad y nivel de confianza; no se inventan objetos no visibles; salida inválida → un reintento y luego `calidad=repetir`/`manual_review`.
- **Pruebas**: escenarios Mock; fotos reales de referencia (manual); casos límite (0 objetos, 200 objetos).
- **Commit**: `feat(ai): reconocimiento y conteo de objetos (AI-006)`

## AI-007 — Evaluación de evidencia y segunda toma (60 min)
- **Objetivo**: decidir si la evidencia basta y pedir la segunda toma cuando corresponda.
- **Alcance**: `evidence.py`; separa **calidad de imagen** (`calidad`) de **suficiencia de información** (`estado` + acciones); criterios (visibilidad, oclusión, caja cerrada); contador de intentos por grupo (máx. 2; los reintentos técnicos se cuentan aparte); lógica de §6.2 de `ARCHITECTURE.md`: 1.ª insuficiente → otra foto o información complementaria; 2.ª suficiente → actualiza y continúa; 2.ª insuficiente → acciones manuales si resuelven la duda, si no `manual_review`; sin recomendaciones logísticas definitivas con datos indispensables ausentes.
- **Dependencias**: AI-006.
- **Aceptación**: tercera toma nunca se pide; en la 2.ª toma no se ofrece `otra_fotografia` ni método `fotografia`; caja cerrada → pregunta de contenido sin inventar; `motivo` obligatorio al repetir; **foto nítida de 5 cajas cerradas → `calidad="ok"` + `estado="awaiting_information"`**; dato indispensable aún desconocido tras la 2.ª toma y la respuesta manual → `manual_review`.
- **Pruebas**: tabla de decisiones (calidad × suficiencia × intento 1/2); caso de 5 cajas cerradas con calidad `ok`; imagen borrosa vs. información completa; respuesta `desconocido` → `manual_review`; nunca un 3.er intento; invariantes CT-002.
- **Commit**: `feat(ai): evaluación de evidencia y límite de dos tomas (AI-007)`

## AI-008 — Dimensiones, peso e inventario (60 min)
- **Objetivo**: completar medidas y pesos por catálogo y consolidar el inventario.
- **Alcance**: `sizing.py`, `inventory.py`; `buscar_objeto()` (fake hasta que P2 integre); origen de cada dato; **consolidación entre tomas** del mismo grupo según `ARCHITECTURE.md` §6.3 (emparejar, actualizar, mantener, refinar cajas, conflicto → confirmación humana; sin sumar cantidades entre fotos); cajas por contenido (el contenido es atributo, no carga); rangos de peso validados con `PesoRango` de P2 (`estimado` obligatorio, `min`/`max` opcionales).
- **Dependencias**: AI-006; P2 catálogo (CT-003); P4 datos.
- **Aceptación**: `catalogo` solo si hubo coincidencia; sin coincidencia → `desconocido` + revisión; peso desconocido = `null` + origen `desconocido`, nunca `0`; `min ≤ estimado ≤ max` cuando existan los extremos; estimado/confirmado/desconocido se distinguen por origen; **escenario de consolidación**: foto 1 (sofá 1, mesa 1, televisor 1, cajas cerradas 5) + foto 2 (cajas con ropa 2, con libros 2, con utensilios 1) ⇒ inventario sofá 1, mesa 1, televisor 1, cajas con ropa 2, con libros 2, con utensilios 1 = **8 objetos, no 13**.
- **Pruebas** (unitarias de `inventory.py`): coincidencia exacta/sinónimo/ninguna; **escenario de 8 objetos** (aserta total = 8 y que las 5 cajas cerradas ya no existen como línea); objeto previo ausente en la 2.ª foto se mantiene; actualización de atributos con nueva evidencia conservando `id`; misma cantidad repetida no se duplica; conflicto de cantidad → `requiere_revision` sin sumar; cajas de la foto 2 que exceden las desconocidas → confirmación humana; peso `null` vs `0` (el `0` se rechaza); `min > estimado` o `max < estimado` rechazados; `min`/`max` nulos aceptados.
- **Commit**: `feat(ai): dimensiones, peso e inventario consolidado vía catálogo (AI-008)`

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
