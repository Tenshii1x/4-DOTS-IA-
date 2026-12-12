# Arquitectura del agente de IA (MVP)

> Propuesta de P1 — pendiente de validación con P2 (ubicación, funciones) y P3 (flujo de pantallas).

## 1. Ubicación

`backend/app/ai_agents/` — módulo independiente dentro del backend compartido de P2.

Se adapta la ruta `backend/ai_agents/` del encargo a `backend/app/ai_agents/` porque P2 ya estableció `backend/app/` (rama `feature/p2-docker-backend`) y propone esa misma carpeta; el router del agente se registra en `main.py` bajo `/api/ai` (aviso previo a P2). Hasta que esa rama se integre, P1 desarrolla el módulo sin depender de `main.py`.

```
backend/app/ai_agents/
├── __init__.py
├── config.py            # ajustes del agente (AI_PROVIDER, límites técnicos) vía variables de entorno
├── contracts.py         # modelos internos Pydantic 2; reutiliza app.schemas.contrato (CT-002/006)
├── providers/
│   ├── base.py          # protocolo VisionProvider
│   ├── mock.py          # proveedor Mock determinista (simulado=True)
│   └── gemini.py        # proveedor real principal (AI-004)
├── images.py            # Pillow: validar, orientar (EXIF), redimensionar, recomprimir, quitar metadatos
├── reconocimiento.py    # reglas locales de reconocimiento y conteo (AI-006)
├── evaluacion.py        # comparación resultado/referencia (AI-006)
├── evidence.py          # evaluación de evidencia y segunda toma (AI-007)
├── sizing.py            # dimensiones y peso vía catálogo (AI-008)
├── inventory.py         # consolidación básica (AI-008)
├── orchestrator.py      # máquina de estados de la cotización (AI-009)
├── tools.py             # puente a funciones de P2 (catálogo, estado, consumo)
├── usage.py             # registro de consumo y costos (AI-004 básico, AI-005 completo)
├── router.py            # rutas /api/ai/... (CT-002, CT-004)
├── lab/                 # laboratorio web independiente (AI-003)
│   ├── router.py
│   └── static/index.html
└── prompts/             # prompts versionados (texto; sin datos privados)
backend/tests/ai_agents/ # pruebas P1
```

**Estructura implementada en AI-002** (el árbol anterior es el objetivo final; solo existe lo siguiente):

```
backend/app/ai_agents/
├── schemas/    _provisional.py (réplica CT-002 de P2), contrato.py (usa P2 si existe), catalogo.py, analisis.py (internos)
├── providers/  base.py (VisionProvider, ErrorProveedor), mock.py (MockProvider)
├── tools/      base.py (BackendTools), fake.py (FakeBackendTools)
├── agents/     analisis.py (AgenteAnalisis mínimo)
└── tests/      pruebas sin red, BD ni credenciales
experiments/ai/lab/   server.py (FastAPI independiente, :7860), tests/, README.md
experiments/ai/pytest.ini
```

Las pruebas viven en el módulo (no en `backend/tests/`) porque el `conftest.py` de P2 exige PostgreSQL; se ejecutan con `experiments/ai/pytest.ini`. El módulo no necesita `backend/app/__init__.py` (paquete de espacio de nombres); cuando P2 lo integre, nada cambia.

Datos locales privados (fuera de Git): `.local-ai/{images,logs,results,prompts,drafts,context}/`.

## 2. Vista general

```
Móvil (P3 / Laboratorio) ──fotos──▶ router /api/ai ──▶ Orquestador (Python)
                                                         │
        ┌────────────────────────┬──────────────────────┼────────────────────────┐
        ▼                        ▼                      ▼                        ▼
   images.py (Pillow)    VisionProvider         tools.py (funciones P2)      usage.py
   validar/redimensionar  Mock | Gemini         buscar_objeto, estado,      tokens, costo,
                          (JSON estructurado)   consumo, calcular            latencia, simulado
                                                         │
                                                         ▼
                               Inventario confirmado ─▶ calcular_cotizacion() (P2) ─▶ PDF
```

Principio: **la IA solo percibe** (objetos, cantidades, calidad de evidencia). Medidas, pesos, vehículo, ayudantes y precio salen del catálogo y las reglas de P2; el modelo nunca decide la logística.

## 3. Proveedor de IA intercambiable (AI-004)

Dos formas, una por naturaleza del proveedor:

```python
class VisionProvider(Protocol):            # Mock: síncrono, determinista, sin red
    def analizar(self, solicitud) -> RespuestaProvider: ...
class VisionProviderAsync(Protocol):       # real: corrutina, recibe la foto ya procesada
    async def analizar_async(self, solicitud, imagen: ImagenProcesada) -> RespuestaProvider: ...
```

`AgenteAnalisis.analizar()` (Mock) y `analizar_async()` (real) comparten `_construir()`: detecciones → catálogo → inventario → acciones pendientes.

- **Una sola integración: OpenRouter** (`providers/openrouter.py`, `POST https://openrouter.ai/api/v1/chat/completions`, `Authorization: Bearer`), con **`httpx.AsyncClient`**. Sin SDK de Gemini ni Alibaba. Un identificador de modelo distinto es la única diferencia entre Gemini y Qwen; se comparan con la misma foto, prompt y esquema.
- **Modelos autorizados por el servidor** (`AI_ALLOWED_MODELS`); todo identificador fuera de la lista se rechaza (422) antes de cualquier llamada. No hay selección automática de modelos ni fallbacks entre modelos (`models` nunca se envía; `provider.allow_fallbacks=false`) y `provider.require_parameters=true` obliga a que el endpoint admita imagen, JSON Schema y `reasoning`.
- **Roles provisionales, configurables y sujetos a las pruebas experimentales:** `AI_PRIMARY_MODEL=google/gemini-3.5-flash-lite` (reconocimiento inicial) y `AI_REVIEW_MODEL=qwen/qwen3.8-flash` (revisión). **Decisión AJ-001 (2026-12-11):** tras la primera prueba real sobre la misma foto, Gemini fue más rápido (2639 ms frente a 21109 ms), sin tokens de razonamiento (Qwen: 1037) y con una respuesta estable; Qwen resultó más barato por token pero más lento, y Gemini costó más por llamada (0,0018259 frente a 0,0010171 USD reportados). La prioridad del MVP es una experiencia rápida y estable en el teléfono. `AI_CASCADE_ENABLED=false` está reservada: AI-004 **no** implementa el escalamiento.
- **Capacidades verificadas** el 2026-12-10 en `GET /api/v1/models` (ambos modelos: entrada `image`; parámetros `response_format`, `structured_outputs`, `reasoning`, `max_tokens`). Ese catálogo describe el modelo, no cada proveedor de inferencia: no se asume que todos los endpoints ofrezcan lo mismo, por eso `require_parameters=true`. La primera llamada real confirmará qué proveedor de inferencia atiende cada modelo (queda en `proveedor_inferencia`).
- **Salida:** JSON Schema estricto sin campos anulables (cadena vacía = «no aplica», más portable entre proveedores), validado localmente con Pydantic (`extra=forbid`). Una caja cerrada nunca conserva el «contenido» que el modelo escriba. Los textos del modelo se pintan solo con `textContent`.
- **Prompt versionado** (`prompts.py`, `PROMPT_VERSION=vision-v3` desde AI-006; antes v1/v2): reconocer, nombrar en español, contar por tipo, declarar incertidumbres, evaluar calidad visual; no inventar contenido ni objetos ocultos; no pesos, dimensiones, precios, vehículos ni ayudantes; el texto dentro de la imagen es dato, no instrucción. Reglas de AI-006: §13.8.
- **Fallo ≠ Mock:** si OpenRouter falla se devuelve un error controlado marcado como real (`X-Simulado: false`); nunca se sustituye en silencio por Mock.

## 4. Proveedor Mock

- Determinista: la salida depende de un hash del contenido de la imagen o de un escenario nombrado (`sala_completa`, `caja_cerrada`, `foto_borrosa`, `objeto_oculto`, `sala_cajas_dos_tomas`).
- Marca `simulado=true` en el evento de consumo (CT-006) y con insignia visible "MOCK" en el laboratorio. En el resultado de análisis (CT-002) el esquema de P2 aún no tiene el campo `simulado`; hasta resolver D-06 se señala con una cabecera/envoltorio del laboratorio, nunca mezclando Mock con datos reales.
- Permite desarrollar AI-002…AI-003 y pruebas automáticas sin costo ni red; las pruebas de CI usan solo Mock.
- Los eventos Mock tienen `costo_estimado_usd = 0` y se almacenan separados de los reales, de modo que nunca se confunden en el panel.

## 5. Procesamiento de imágenes (Pillow) — implementado en AI-004

Módulo independiente `backend/app/ai_agents/imagenes.py`: tipo real por contenido (JPEG/PNG/WebP), decodificación completa (truncada/corrupta ⇒ rechazo), límites de dimensiones (12 000 px) y píxeles (50 MP) con la cabecera **antes** de decodificar, orientación EXIF, RGB, reducción a 1600 px sin ampliar, JPEG calidad 85 sin metadatos. Nada se persiste. CPU-bound ⇒ `asyncio.to_thread`. El procesamiento corre también con Mock, para ver el resultado en el laboratorio y rechazar fotos defectuosas antes de gastar API. La detección de nitidez/brillo antes de llamar al modelo queda para AI-007. Sin HEIC.

## 6. Flujo del agente (orquestación Python)

Estados (CT-002): `awaiting_images → analyzing → awaiting_information → awaiting_confirmation → calculating → completed`, con `manual_review` y `failed` como salidas. Contratos en `docs/contracts/API_CONTRACTS.md`.

### 6.1 Pasos

1. **Recibir** una foto de un *grupo* de una solicitud existente (`cotizacion_id` + `grupo_id`); el servidor asigna el `intento` → procesar → `analyzing`.
2. **Reconocer y contar** objetos (JSON validado con Pydantic; un único reintento técnico si no cumple el esquema; los reintentos técnicos **no** son tomas).
3. **Consolidar** con el inventario previo del grupo (§6.3).
4. **Evaluar suficiencia** de información (§6.2) y generar acciones.
5. **Dimensiones y peso** vía `buscar_objeto()` de P2 (`origen=catalogo`); sin coincidencia → `desconocido` (`null`) + revisión. `estimacion_ia` solo con `estimado` obligatorio (`min`/`max` opcionales) y `requiere_revision`.
6. **Revisión humana**: el cliente responde acciones (CT-004a) y confirma/edita (CT-004b); cualquier cambio invalida una confirmación previa.
7. **Entregar** el inventario confirmado a `calcular_cotizacion()` (P2) → vehículo, ayudantes, precio, PDF, caso. Solo `/confirmar` dispara el cálculo (idempotente).

Límites: máx. 2 tomas por grupo, 1 reintento técnico por llamada, máx. de imágenes por grupo y llamadas por cotización (§9). Una segunda toma **nunca** crea otra cotización.

### 6.2 Calidad de imagen vs. suficiencia de información (COR-005)

| Concepto | Dónde se expresa | Pregunta que responde |
|---|---|---|
| Calidad de la fotografía | `calidad` = `ok` \| `repetir` (+ `motivo`) | ¿La imagen es técnicamente utilizable? (nitidez, luz, encuadre) |
| Suficiencia de información | `estado` + `acciones_requeridas` | ¿Se conoce lo indispensable para cotizar? (contenido, peso, medidas, objetos ocultos) |

Ejemplo: foto nítida de cinco cajas cerradas → `calidad="ok"`, `estado="awaiting_information"`, acción `confirmar_contenido`. Nunca se deduce suficiencia de una buena calidad, ni insuficiencia de una mala.

Decisión por toma de un grupo:

| Situación | Resultado |
|---|---|
| **1.ª toma** suficiente | `awaiting_confirmation` (o preguntas de peso/contenido si faltan datos) |
| **1.ª toma** insuficiente | Acción `otra_fotografia` (con `motivo`) **o** información complementaria (`confirmar_contenido` / `confirmar_peso` / `confirmar_medidas`), la que resuelva mejor la duda |
| **2.ª toma** suficiente | Actualiza el inventario del grupo (§6.3) y continúa |
| **2.ª toma** insuficiente, la duda se resuelve con datos manuales | `awaiting_information` con acciones manuales (`descripcion`, `peso_manual`, `desconocido`); **sin** `otra_fotografia` ni método `fotografia` |
| **Sigue faltando algo indispensable** (el cliente responde `desconocido`, o no existe forma manual de resolverlo) | `manual_review` con `motivo` |

- **Nunca** se pide una tercera fotografía ni se insiste indefinidamente en un grupo.
- Mientras falten datos indispensables **no** se emiten recomendaciones logísticas definitivas (vehículo, ayudantes, capacidad). Peso crítico desconocido que afecte la capacidad → `manual_review`, no cotización definitiva.
- No se infiere el contenido de cajas cerradas ni objetos ocultos.
- Imagen inutilizable en la 2.ª toma: ver pendiente D-09 de los contratos (la UI decide por las acciones, no por `calidad`).

### 6.3 Consolidación entre fotografías del mismo grupo (COR-002)

1. Cada foto pertenece a una solicitud (`cotizacion_id`) y a un grupo (`grupo_id`).
2. La 2.ª toma **complementa o actualiza** el inventario consolidado del mismo grupo.
3. **No se suman** automáticamente las cantidades de fotos distintas del mismo grupo.
4. Los objetos previos que **no aparecen** en la nueva foto **se mantienen**.
5. Si la nueva foto aporta evidencia sobre un objeto ya identificado, se **actualizan** sus características (contenido, medidas, peso, origen) conservando su `id`.
6. Si no se puede decidir si un objeto es nuevo o repetido (o la cantidad entra en conflicto), se marca `requiere_revision=true` y se pide **confirmación humana** (no se adivina; ver D-03).
7. La 2.ª toma **no** genera una cotización duplicada (mismo `cotizacion_id`; el cálculo solo ocurre en `/confirmar`).
8. El contenido de una caja es un **atributo** de su línea (`contenido`); no se cuenta como carga independiente.

Algoritmo propuesto (`inventory.py`, función pura y determinista, sin llamadas al modelo):

1. Normalizar nombre/categoría de cada detección (vocabulario del catálogo) y de cada línea existente.
2. **Emparejar** por `(catalogo_id | nombre normalizado)` dentro del grupo:
   - línea existente sin contenido + detección con contenido (cajas) → **refinamiento**: la detección *especializa* la línea; la cantidad de la línea se reparte entre las nuevas líneas por contenido.
   - mismo objeto, misma cantidad → **actualización** de atributos.
   - mismo objeto, cantidad distinta → **conflicto**: se conserva la cantidad previa, `requiere_revision=true`, acción de confirmación.
   - sin pareja posible → **objeto nuevo** (si el emparejamiento es ambiguo → regla 6).
3. **Refinamiento de cajas**: si la suma de cajas con contenido de la foto nueva ≤ cajas de contenido desconocido existentes, se asignan y el resto sigue desconocido; si la suma las **excede**, el excedente no se asume nuevo ni repetido → confirmación humana.
4. Líneas existentes sin pareja → **se mantienen** sin cambios.
5. Total de objetos = Σ `cantidad` de las líneas finales.

Escenario de referencia (mismo grupo `sala-01`): foto 1 = sofá 1, mesa 1, televisor 1, cajas cerradas 5; foto 2 = cajas con ropa 2, con libros 2, con utensilios 1. Consolidado: sofá 1, mesa 1, televisor 1, cajas con ropa 2, con libros 2, con utensilios 1 → **8 objetos, no 13**. Detalle y tabla en `API_CONTRACTS.md` §4.3. Escenario Mock: `sala_cajas_dos_tomas`.

### 6.4 Estados del dato de medidas y peso (COR-006)

`desconocido` = `null` + origen `desconocido` (nunca `0`); `estimado` = origen `catalogo`/`estimacion_ia`; `confirmado` = origen `usuario`. El peso es un rango unitario: `estimado` obligatorio si hay peso, `min`/`max` opcionales y coherentes (`min ≤ estimado ≤ max`), todos `> 0`, en kg. Se valida con los modelos de P2 (`PesoRango`). Un peso manual del cliente se guarda como `{min: null, estimado: v, max: null}`, origen `usuario` (pendiente D-02/D-08).

### 6.5 Cliente y negocio

| Cliente | Negocio |
|---|---|
| Captura fotos, responde solicitudes de información, revisa y confirma su inventario, recibe cotización, precio estimado y PDF | Consulta inventario completo, volumen y peso, recomendaciones de vehículo y ayudantes, alertas logísticas y consumo/costos de IA |

El agente **nunca** entrega al cliente decisiones logísticas ni métricas de IA. Las rutas `/api/ai/...` son del flujo del cliente; el consumo y las alertas se sirven por las rutas del panel del negocio (a acordar con P2/P3, D-07 y D-11).

## 7. Pausar y reanudar

El estado completo de la sesión (grupos, intento, objetos, acciones abiertas, versión) se persiste con `guardar_estado()` de P2 tras **cada** transición y se recupera con `recuperar_estado()`. El orquestador es sin estado en memoria: cada petición carga → transiciona → guarda. Así una cotización pausada se reanuda aunque el servidor se reinicie. En el laboratorio, mientras P2 no esté listo, se usa un almacén en memoria/archivo en `.local-ai/results/`.

## 8. Integración con herramientas del backend (`tools.py`)

Una capa delgada (protocolo `BackendTools`) con implementación real (importa funciones de P2) y fake para pruebas/laboratorio:

`buscar_objeto`, `listar_vehiculos`, `guardar_estado`, `recuperar_estado`, `calcular_cotizacion`, `registrar_consumo_ia`. Aislar esta capa evita acoplar al agente con la estructura interna de P2 mientras sus firmas no estén validadas.

## 9. Consumo, costos y límites técnicos

- Cada llamada produce un `EventoConsumoIA` (CT-006): proveedor, modelo, tokens (entrada/salida/razonamiento), imágenes, costo estimado, versión de tarifa, latencia, estado, `simulado`.
- **Desde la primera llamada real (AI-004)** se escribe un registro mínimo en `.local-ai/logs/usage.jsonl` (sin claves, sin imágenes, sin prompts completos); AI-005 lo formaliza, agrega acumulados y lo conecta con `registrar_consumo_ia()`.
- Costo = tokens × tarifa versionada en un archivo local; si el proveedor no informa tokens → `costo_estimado_usd = null` (no 0).
- AI-005 registra por llamada: proveedor y modelo, tokens de entrada y salida, imágenes procesadas, costo estimado, tiempo de respuesta y estado; y calcula el costo acumulado por cotización. Mock y real se guardan por separado.
- **Límites técnicos (AI-004, implementados)**: ver tabla en §13.1. Cada llamada **y cada reintento** cuenta individualmente; la limitación es global (no por IP: detrás de un túnel todos comparten origen y `X-Forwarded-*` es falsificable, por lo que se ignora).
- **Errores del proveedor**: conexión (reintento único con espera), autenticación (sin reintento; error controlado sin exponer la clave) y cuota/límite de tasa (sin reintento inmediato; estado `failed`/`manual_review` conservando los datos). Siempre se registra el evento con su estado.
- **Fuera del alcance del MVP**: gestión financiera de presupuestos, alertas porcentuales de consumo, reservas presupuestarias y facturación automatizada.
- El panel del negocio muestra el consumo; el cliente nunca.

## 10. Laboratorio web independiente

> Implementado en `experiments/ai/lab/` (AI-003/AI-004), no en `/ai-lab`. Ver su README.

**Decisión: una página HTML ligera servida por FastAPI**, no Gradio.
Razones: sin dependencia pesada, funciona en el mismo proceso, `<input type="file" accept="image/*" capture="environment">` abre la cámara en móvil, y fácil de proteger con token. Gradio se descarta por peso, tema móvil y una segunda superficie de despliegue.

Funciones: elegir proveedor (Mock/real), subir 1–2 fotos, ver JSON, objetos, calidad, acciones, tokens/costo/latencia y la insignia MOCK/REAL; reiniciar sesión; pausar/reanudar.

Pruebas móviles: `cloudflared tunnel --url http://localhost:7860` (túnel efímero) con **token obligatorio** (`AI_LAB_TOKEN`) y el modo real desactivado por defecto cuando el acceso viene del túnel salvo token válido. El laboratorio no se despliega en producción (`AI_LAB_ENABLED=false` por defecto).

## 11. Seguridad y privacidad

- Claves solo en `.env` local; nunca en Git, logs, errores ni respuestas. Los logs enmascaran cualquier valor que parezca clave.
- Fotos de prueba solo en `.local-ai/` (ahora ignorado por `.gitignore`); las fotos subidas se procesan sin metadatos y no se persisten salvo que el caso lo requiera (decisión con P2).
- Endpoints que invocan modelos de pago: autenticación por token en el laboratorio; limitación de tasa; tamaño y número de imágenes acotados.
- Texto del usuario (descripciones) se trata como datos, no como instrucciones, en los prompts.
- Ninguna llamada a modelos en AI-001 ni en las pruebas automáticas.

## 12. Riesgos y pendientes de coordinación

| Tema | Con | Estado |
|---|---|---|
| Ubicación `backend/app/ai_agents/` y `/api/ai` | P2 | Propuesto por P2, por confirmar |
| Firmas de `buscar_objeto`, `guardar_estado`, `recuperar_estado`, `registrar_consumo_ia` | P2 | Pendiente |
| Esquemas CT v0.1 y 14 diferencias abiertas (D-01…D-14) | P1/P2/P3 | Ver `docs/contracts/API_CONTRACTS.md` §9 |
| Esquemas de CT-004 y tipo de acción para confirmar cantidad/objeto repetido | P1/P2 | Pendiente (D-02, D-03) |
| Campo `simulado` en el resultado de análisis | P1/P2 | Pendiente (D-06) |
| Separación de vistas cliente/negocio | P2/P3 | Pendiente (D-07) |
| Persistencia de fotos (¿se guardan?) | P2 | Pendiente |
| Catálogo mínimo 15–20 objetos y cajas por contenido | P4/P2 | Pendiente |
| Soporte HEIC (iPhone) | P1 | Evaluar en AI-004 |
| Latencia del proveedor en demo | P1 | Medir en AI-004; plan B Mock con escenario ensayado |


## 13. Modelos, controles y escalamiento (AI-004)

### 13.1 Controles técnicos (valores conservadores)

| Control | Valor por defecto | Dónde |
|---|---|---|
| Foto máxima / cuerpo completo | 10 MB / foto + 1 MB | AI-003 (413) |
| Plazo total de recepción del cuerpo | 60 s (`AI_UPLOAD_TIMEOUT_S`) | middleware (408) |
| Solicitudes autenticadas por minuto (global) | 60 | middleware (429, antes de leer el cuerpo) |
| Fallos de autenticación por minuto (global) | 10 | middleware (429) |
| Análisis reales por minuto | 6 | `AI_MAX_REQUESTS_PER_MINUTE` (429) |
| Análisis reales simultáneos | 2, sin cola | `AI_MAX_CONCURRENT_REQUESTS` (429 `ocupado`) |
| Llamadas reales por cotización (con reintentos) | 6 | `AI_MAX_CALLS_PER_QUOTE` |
| Reintentos técnicos por llamada | 1 | `AI_MAX_RETRIES` |
| Tokens de salida | 4000 | `AI_MAX_OUTPUT_TOKENS` |
| Timeout de una llamada | 60 s | `AI_REQUEST_TIMEOUT_S` |

Reintento: solo fallo de conexión previo al envío y HTTP 502/503. Nunca ante autenticación (401/403), cuota (402/429), solicitud inválida, respuesta fuera de esquema, ni **timeout o corte tras enviar** (puede haber consumo sin respuesta). Los contadores están en memoria (un proceso); el de llamadas por cotización se reconstruye leyendo `usage.jsonl`.

### 13.2 Trazabilidad del consumo

> **COR-001 (2026-12-11) — ciclo de vida del intento.** Ver §13.5. Cada intento escribe una **reserva** durable antes de llamar y un **resultado** después; ambos comparten `intento_id`. Lo que sigue describe el resultado.

Un resultado por intento (`rol`: `primario`, `revision`, `comparacion`; `reintento_tecnico` y `intento_llamada` distinguen el reintento). Las ejecuciones se relacionan por `cotizacion_id`, `grupo_id`, `evidencia_id` y `request_id`. `tokens_salida` ya incluye el razonamiento; `tokens_razonamiento` es solo informativo. Prioridad del costo: `usage.cost` de OpenRouter (**reportado**); si falta y hay tokens, **estimado** con tarifas públicas versionadas (`openrouter.ai/api/v1/models`, 2026-12-10); si no hay datos, `null`. Un modelo gratuito real puede tener costo 0 con tokens > 0 (`simulado=false`); Mock tiene consumo real 0 y no escribe eventos.

### 13.3 Reglas de la futura estrategia de escalamiento (documentadas, NO implementadas)

La decisión de escalar es de nuestra aplicación, no de OpenRouter. Se desarrollará en AI-006…AI-009.

1. Ejecutar primero el modelo principal.
2. Escalar al modelo de revisión solo si hay evidencia visual aprovechable **y** una incertidumbre relevante.
3. No usar el segundo modelo para recuperar información completamente ausente.
4. Ante fotografías inutilizables, pedir evidencia adicional.
5. Máximo una revisión adicional por fotografía.
6. Distinguir la **revisión de la misma foto** de una **segunda fotografía** del grupo.
7. Conservar el máximo de dos fotografías por grupo.
8. No sumar automáticamente los inventarios de modelos distintos.
9. No sobrescribir información confirmada por el usuario.
10. Resolver contradicciones relevantes con confirmación humana.
11. Respetar los límites globales de llamadas, concurrencia y timeout.
12. Mantener deshabilitados los fallbacks automáticos entre modelos.

AI-004 solo aporta la infraestructura: selección manual, registro individual y comparación básica en el laboratorio.

### 13.4 Ajustes tras la primera prueba real (AJ-001 … AJ-006, 2026-12-11)

- **Primera prueba real (misma foto, dos llamadas):** Qwen 3.8 Flash — 13 objetos, 2348/1968 tokens (1037 de razonamiento), 21109 ms, 0,0010171 USD; Gemini 3.5 Flash Lite — 12 objetos, 1478/553 tokens (0 de razonamiento), 2639 ms, 0,0018259 USD. Los registros locales coincidieron con OpenRouter Activity.
- **Razonamiento por modelo (AJ-002):** `AI_REASONING_EFFORTS` (Gemini `minimal`, el resto `low`). Qwen puede probarse con `none` u `omitir` de forma experimental; no se optimiza más en esta feature. `max_tokens` y el esquema estricto no se tocan.
- **Corrección semántica (AJ-003):** Qwen marcó como «caja cerrada» una torre de computadora y un archivador, y el agente generó `confirmar_contenido`. Origen: la regla 3 del prompt `vision-v1` decía «caja, mueble o contenedor cerrado», y el agente preguntaba por **todo** lo marcado como cerrado. Corrección doble: prompt `vision-v2` (solo cajas de mudanza o almacenamiento; muebles con gavetas, equipos electrónicos y maletas son `false`) y una regla determinista local, `clasificacion.py`, que solo permite la pregunta para cajas de mudanza, decida lo que decida el modelo. Clases: caja de mudanza, mueble con gavetas, equipo electrónico, otro contenedor (maleta, baúl, caja de herramientas) y no contenedor. Ante la duda no se pregunta.
- **Trazabilidad (AJ-004):** `evidencia_id` se deriva del contenido de la foto (`ev-` + 12 hex del SHA-256; la imagen no se guarda) si el cliente no envía uno. Así, la misma foto analizada con distintos modelos comparte evidencia. El evento lleva `misma_imagen_ya_analizada` (`true` = revisión de la misma imagen en esa cotización; `false` = fotografía nueva) y `razonamiento_solicitado`. Atribución ante OpenRouter con `X-Title` («Cotiza Carga AI Lab») y `HTTP-Referer` solo si se configura `AI_APP_URL`; sin datos de usuario.
- **Experiencia web móvil (AJ-005):** el producto final será una aplicación web responsive con acceso a cámara y galería del teléfono. El frontend podrá seguir capturando fotos mientras se procesan solicitudes anteriores, dentro de los límites de concurrencia (`AI_MAX_CONCURRENT_REQUESTS`; el exceso recibe 429 `ocupado` y debe reintentarse desde la interfaz). **No** se implementa PWA, aplicaciones nativas, WhatsApp, colas avanzadas ni ejecución en segundo plano en AI-004. El agente es independiente del canal: recibe una solicitud con imágenes y devuelve el resultado, sin conocer si viene de la web, de un laboratorio o de un canal futuro.
- **Oportunidades posteriores al MVP (no implementadas):** integración de WhatsApp mediante API; uso del mismo backend desde varios canales; suscripciones empresariales con consumo de IA incluido; estadísticas comerciales y operativas; escalamiento automático entre modelos (reglas en §13.3).

### 13.5 Reserva persistente y garantía de registro (COR-001)

**Problema (causa raíz):** el evento de consumo se escribía *después* de la llamada y `registrar()` devolvía `False` si fallaba, resultado que el proveedor ignoraba. El contador por cotización vive en memoria y, tras un reinicio, se reconstruye leyendo `usage.jsonl`: una llamada real sin línea quedaba fuera del límite. Una cancelación durante el envío tampoco dejaba rastro.

**Libro append-only** (`usage.jsonl`, 0600, nunca se modifica ni se borra):

| Línea | Cuándo | Contenido |
|---|---|---|
| `tipo="reserva"`, `estado="pendiente"` | **Antes** de enviar la petición; escrita con `write` + `fsync` (y `fsync` del directorio si el archivo es nuevo) | `intento_id`, `request_id`, `cotizacion_id`, `grupo_id`, `evidencia_id`, `modelo_solicitado`, `rol`, `fecha_utc`, `intento_llamada`, `reintento_tecnico`, `prompt_version`. Sin consumo ni costo |
| `tipo="resultado"` | Al terminar (o al cancelarse) | Los campos de consumo de siempre + `intento_id` y `estado_terminal` ∈ `exitoso` · `fallido` · `cancelado` · `desconocido` |
| *(sin `tipo`)* | Líneas anteriores a COR-001 (`vision-v1`/`vision-v2`) | Se leen como resultados heredados; cada una cuenta como una llamada. No se migran |

`desconocido` = se envió la petición y no sabemos si hubo consumo (timeout o corte tras enviar). `cancelado` = la tarea fue cancelada tras empezar el envío. En ambos, tokens y costo son `null`, **nunca 0**. `fallido` incluye fallos antes de enviar (conexión) y errores HTTP.

**Reglas:**
1. Sin reserva confirmada **no hay llamada**: error local `registro_no_confiable` (503, `X-Simulado: false`), sin fallback a Mock y con mensaje genérico (sin rutas ni excepciones).
2. Comprobación del límite + escritura de la reserva ocurren juntas bajo un `asyncio.Lock`: solicitudes simultáneas no pueden pasar del máximo. El disco se toca en hilos (`asyncio.to_thread`); si la tarea se cancela durante la escritura, se espera a que el hilo termine y se relanza la cancelación (nunca queda una línea a medias ni se envía sin reserva).
3. Cada reintento técnico tiene su propia reserva (`intento_llamada=2`, `reintento_tecnico=true`).
4. Si falla el resultado tras la llamada: la reserva se conserva, la operación **no** se devuelve como éxito (`registro_no_confiable`, con el consumo conocido en el error), no se reintenta y el libro queda **no fiable**: se bloquean nuevas llamadas reales hasta reiniciar el laboratorio.
5. Cancelación tras iniciar el envío: se intenta escribir el resultado `cancelado` (protegido con `shield`) y la `CancelledError` se relanza. Si ese registro falla, la reserva basta para el límite.
6. **Reconstrucción del contador tras reiniciar:** se cuentan `intento_id` únicos de la cotización (reserva + resultado = 1) más las líneas heredadas. Las reservas sin resultado cuentan (conservador) y **no se reenvían** ni se «completan» solas.
7. **Archivo corrupto** (línea ilegible, incompleta —sin salto final—, que no sea un objeto o sin `cotizacion_id`): no se ignora ni se reconstruye un contador menor. El libro pasa a no fiable y se bloquean las llamadas reales hasta que una persona lo revise y reinicie. Una línea final incompleta tampoco se «pega» con la siguiente.
8. Permisos: se fuerza `0600` con `fchmod` en cada escritura (también en archivos preexistentes); si no se puede, no se llama.
9. Alcance: un único proceso; sin Redis, PostgreSQL ni dependencias nuevas. Rechazos locales previos (modelo no autorizado, sin clave, límite, tasa, concurrencia) no escriben reserva y no cuentan como consumo.

**Validación semántica del libro (COR-002).** Antes de contar o reservar se reconstruye el estado de **todos** los intentos del libro (no solo los de la cotización consultada) y se revalida en **cada** reserva. Cualquier inconsistencia deja el registro no fiable, bloquea las llamadas reales (`registro_no_confiable`, 503, sin petición HTTP), no repara ni modifica el archivo y no expone valores (el log solo dice la categoría del problema). Reglas:

| Se acepta | Se rechaza |
|---|---|
| Reserva válida sin resultado (pendiente: cuenta) | Reserva con `intento_id` repetido; resultado repetido (idéntico o contradictorio) |
| Reserva + un único resultado válido | Resultado sin reserva previa (huérfano) o anterior a ella (por posición o por fecha) |
| Intentos independientes y reintentos técnicos (cada uno con su `intento_id` de 32 hex) | `tipo` desconocido; `intento_id` ausente/ inválido; campos obligatorios ausentes (reserva parcial) |
| Eventos de distintas solicitudes intercalados | `estado_terminal` fuera de `exitoso`/`fallido`/`cancelado`/`desconocido` |
| Líneas históricas (sin ninguna marca del formato nuevo: `tipo`, `intento_id`, `estado_terminal`), mezcladas con las nuevas | Contradicción estado/terminal (`exitoso`⇔`ok`, `cancelado`⇔`error_cancelado`, `fallido`/`desconocido`⇒`error_*`) |
| Diferencias legítimas de ejecución (modelo devuelto, tokens, costo, latencia, HTTP, proveedor de inferencia) | Metadatos inmutables distintos entre reserva y resultado: `cotizacion_id`, `request_id`, `grupo_id`, `evidencia_id`, `modelo_solicitado`, `rol`, `intento_llamada`, `reintento_tecnico`, `prompt_version` |

Una línea con alguna marca del formato nuevo pero incompleta **no** se toma por histórica. Al crear una reserva se comprueba que su `intento_id` no exista ya. `EventoUso.intento_id` es obligatorio.

**Para AI-005 (agregación sin duplicados):** AI-005 debe reutilizar `RegistroUso.leer_libro()` (o aplicar las mismas reglas) y **no** agregar si el libro es inconsistente. sumar tokens y costos solo de `tipo="resultado"` y de las líneas heredadas, deduplicando por `intento_id`; las reservas no llevan costo. Con el libro ya validado, un `intento_id` con reserva y sin resultado es consumo **desconocido** (no 0): debe mostrarse como «sin registro de costo». Mock no escribe en el libro.

### 13.6 Estadísticas de consumo y adaptador CT-006 (AI-005)

**Lectura.** `estadisticas.py` usa `RegistroUso.leer_libro(bloquear=False)`: la misma validación estricta de COR-001/002, ejecutada bajo el cerrojo que usan las escrituras (nunca ve una línea a medias). Si el libro es inconsistente devuelve `503 registro_inconsistente` pero **no** marca el registro como no fiable (esa decisión solo es del camino de escritura). No escribe, repara ni crea otro registro.

**Unidad = intento.** Un `intento_id` (reserva + resultado) es un intento; cada línea heredada es un intento; una reserva sin resultado es «pendiente» y **no demuestra que la petición HTTP saliera**. Estados: `exitoso`, `fallido`, `cancelado`, `desconocido`, `pendiente`. Heredadas: `ok`→exitoso, `error_timeout`→desconocido, `error_cancelado`→cancelado, otro `error_*`→fallido. Fecha del intento = la de su reserva (UTC); `hasta` es inclusivo; semana = lunes UTC.

**Fórmulas y denominadores.**
| Magnitud | Regla |
|---|---|
| Costo de un intento | reportado si existe; si no, estimado; **nunca la suma**. Sin ninguno = «costo desconocido» (≠ 0) |
| Costo conocido | Σ reportado + Σ estimado de los intentos sin reportado (`Decimal`, texto en JSON) |
| `costo_completo` | verdadero solo si ningún intento tiene costo desconocido (si no, el total solo suma los intentos con costo conocido; puede estar subestimado) |
| Tokens | solo los informados; total = `tokens_total` o entrada + salida; `tokens_razonamiento` ya está **incluido** en la salida y no se suma otra vez; `intentos_sin_tokens` aparte |
| Latencia | promedio/mín./máx./p95 (rango más cercano: `ceil(0,95·n)`) solo de análisis **exitosos** con latencia |
| Costo medio por análisis | Σ costo conocido de exitosos ÷ nº de exitosos con costo conocido (= «muestra») |
| Intentos registrados | todos los intentos del libro, incluidos los históricos sin reserva persistente; las reservas pendientes se indican aparte |
| Cotizaciones analizadas | `cotizacion_id` distintos en el libro; **no** son cotizaciones emitidas ni clientes únicos (viven en P2: se devuelven en `no_disponible`) |
| Fotografías identificables | pares (cotización, `evidencia_id`) distintos; los intentos sin `evidencia_id` (históricos) se cuentan aparte y **no** se asumen fotos únicas |
| Revisiones | intentos con `misma_imagen_ya_analizada` que no son reintento técnico |

**Proyección (hipotética, COR-005).** Supuesto: **una llamada principal por fotografía** más el % de revisiones configurado; **no** incluye reintentos técnicos ni llamadas fallidas facturadas (se avisa si el historial los tiene). `llamada = costo medio observado por llamada exitosa del modelo principal` (solo las de costo conocido); `revisión = costo medio del modelo de revisión × pct/100` (puede ser el mismo modelo; con 0 % no se evalúa); `por fotografía = llamada + revisión`; `por cotización = fotos × por fotografía`; `total = cotizaciones × por cotización`; `adicional = cotizaciones × fotos × revisión`. Por cada modelo usado se informan: exitosos, con costo conocido, con costo desconocido, cobertura %, costos reportados y estimados. Avisos: cobertura incompleta, costos estimados, reintentos/llamadas no exitosas no contempladas y muestra < 30. Con < 5 exitosos de costo conocido en **cualquier** modelo usado no se proyecta. No se afirma que el costo real supere ninguna suma (puede mezclar estimados).

**CSV.** Una fila por (periodo, modelo): intentos, exitosos, tokens, costos reportado/estimado, intentos con costo desconocido, latencia promedio y p95. Sin fotos, prompts, respuestas, credenciales ni identificadores; en los campos de texto (periodo, modelo) se saltan los prefijos ignorables —`str.isspace()` o categoría Unicode `Zs`, `Zl`, `Zp`, `Cc`, `Cf`: espacios de cualquier ancho, controles y caracteres de formato invisibles— y, si el primer carácter significativo es `= + - @`, se antepone `'` al texto original completo (sin recortarlo); un inicio por tabulación o retorno de carro también se prefija (COR-006/006.1). Los números no se tocan. Límite: no cubre homoglifos (p. ej. un `＝` de ancho completo, que las hojas de cálculo no interpretan como fórmula).

**Adaptador CT-006 (`ct006.py`, actualizado al contrato definitivo).** Contrato revisado por lectura Git: `origin/feature/backend` @ `664b6a2` (`schemas/contrato.py` `EventoConsumoIA`, `services/consumo_ia.py`, `docs/ia-en-docker.md`). No se modifica. Solo transforma: no importa SQLAlchemy, no sincroniza con PostgreSQL y nada lo ejecuta (`exportar(libro, destino)` —valida **todo** el libro antes de entregar nada y revalida cada evento justo antes de entregarlo; un incompatible no llega al destino y no hay opción para saltarse la validación— + interfaz `DestinoCT006`; la conexión real —`registrar_consumo_ia(db, evento)`, síncrona— es de la fase de integración, vía `asyncio.to_thread` y sesión propia).

| Aspecto | Tratamiento |
|---|---|
| Identidad | `request_id` = `intento_id` (reserva y resultado del mismo intento comparten identidad: cotización, empresa, grupo, simulado, `proveedor` y `modelo` **solicitados**, que P2 exige constantes para reemplazar la reserva). Los reintentos técnicos tienen el suyo. Históricos: `legado-<hash>-<n>` (COR-004) |
| Costos | `costo_reportado_usd` y `costo_estimado_usd` van **por separado** (P2 usa el reportado y, si no, el estimado). Ninguno = `null`, nunca 0. `version_tarifa` = `tarifas_version` |
| Precisión | el JSONL conserva la original. Para P2 se aplica `Decimal.quantize(1e-8, ROUND_HALF_UP)`, **idéntico** al de P2 (columna `NUMERIC(14,8)`), de modo que un reintento idéntico coincide. Si el redondeo cambia el valor, el exacto viaja en `costo_*_original_usd` (metadato) y se avisa (`costo_redondeado_a_8_decimales_half_up`). Más de 999 999 → incompatible |
| Estado | exitoso → `ok`; fallo/cancelado/desconocido → su `estado` local si cumple `^[a-z_]+$` (≤ 40); si no (p. ej. con dígitos) → `error` / `error_cancelado` / `error_desconocido` y el original en `estado_original` |
| Reserva pendiente | se exporta como `estado="resultado_desconocido"` con costos, tokens y latencia `null` e `imagenes=0` (no se inventa nada). **Diferencia de interpretación:** P2 la cuenta como llamada **fallida y sin costo**; para P1 es una reserva cuya petición HTTP **no está confirmada**. Su naturaleza real queda en `estado_local="reserva_pendiente"` y `peticion_http_confirmada=false`. Cuando llega el resultado, P2 la reemplaza **una vez** y **no fusiona** metadatos: los del resultado son completos |
| Metadatos | lista **explícita** (`METADATOS_PERMITIDOS`, ≤ 30 claves `^[a-z0-9_]+$`, escalares, texto ≤ 300): formato, estado local/terminal, `peticion_http_confirmada`, rol, `evidencia_id`, `solicitud_id`, intento/reintento, razonamiento, `prompt_version`, `generation_id`, `http_status`, `modelo_devuelto` y `proveedor_inferencia` (efectivos), `tokens_total`, `origen_costo`, tarifas. Nunca prompts, respuestas, fotos, rutas ni credenciales |
| Omitidos | `COT-LAB-*` y cotizaciones que no cumplen `COT-`+26 (no se crean cotizaciones artificiales en PostgreSQL) |
| Validación (COR-007) | **un solo juez:** el evento se valida con el esquema de referencia de P2 (`schemas/consumo_p2.py`: el `EventoConsumoIA` real si está integrado; si no, la réplica literal de `664b6a2`, contrastada por prueba con el contrato remoto exacto y su huella) en modo **estricto** (sin coerciones). Cubre tipos, rangos, longitudes, patrones, `NUL`, NaN/Infinity, ≤ 30 metadatos, claves y valores de metadatos (texto ≤ 300, números ±10¹⁵). Además se rechaza lo que P2 normalizaría y alteraría (espacios en los extremos) |
| Incompatible | cualquier incumplimiento anterior, fecha inválida o sin zona horaria, costo no numérico/negativo/no finito/fuera de rango/con exponente absurdo, metadato no escalar. Se informa «`campo:causa`» (p. ej. `grupo_id:caracter_nulo`, `tokens_entrada:less_than_equal`, `metadatos.evidencia_id:string_too_long`) **sin el valor**. **Nada se limpia, recorta, convierte ni sustituye por 0/`null`** para que quepa; si el costo original redondeado no cabe en los metadatos, es incompatible |

Diferencias que **siguen abiertas** con P2: `imagenes` del resultado se transfiere solo si el JSONL lo registró (0 si no); el contrato serializa `Dinero` como `float` en JSON (la precisión de 8 decimales sobrevive, no la original); `estado` terminal distinguible solo por texto/metadatos (P2 no tiene estados `cancelado`/`desconocido` propios); y la ejecución síncrona desde el agente asíncrono.

### 13.7 Configuración frente al compose de P2 (`origin/feature/backend` @ 664b6a2)

Verificado ejecutando `ConfigIA.desde_entorno()` con los valores por defecto del compose: **idéntica** a la de un entorno vacío (modo Mock, interruptor real apagado, sin llave, límites y modelos iguales). Hallazgos:

| Tema | Estado |
|---|---|
| Vacíos (`${X:-}`: llave, `AI_REASONING_EFFORTS`, `AI_APP_URL`) | compatibles: `config.py` trata vacío como «no definido» (llave → no configurada, esfuerzos por defecto) |
| `AI_MAX_BODY_MB` | el compose lo declara sin valor (se hereda del host; un `.env` no llega al contenedor, solo interpola el compose). Si llegara vacío, `server._mb` fallaba (`float("")`): corregido (vacío = por defecto) |
| Modo simulado / interruptor real | `AI_PROVIDER=mock` + `AI_LAB_REAL_ENABLED=false` por defecto. `AI_PROVIDER=openrouter` con el interruptor apagado **no** habilita llamadas reales: el interruptor manda. El laboratorio arranca siempre en Mock |
| `AI_USAGE_LOG` | fijo en `/data/ai-usage/usage.jsonl` (volumen `ai_usage`); nuestro código crea el directorio (0700) y fuerza 0600. Elimina el riesgo `parents[3]` → `/` detectado antes |
| Dependencias | `requirements-ai.txt` (P1) usa rangos idénticos a P2 (`fastapi`, `uvicorn`, `pydantic`); añade `httpx` (P2 solo en dev), `Pillow` y `python-multipart`. El Dockerfile ya instala `requirements-ai.txt` si existe; `requirements-ai-dev.txt` (pytest) **no** se instala: basta `INSTALL_DEV=true` (pytest y httpx de P2) |
| Laboratorio | `AI_LAB_ENABLED=false`/sin token en el compose: `experiments/` no está en la imagen. Las pruebas de `backend/app/ai_agents/tests` ya no dependen de él (el aislamiento y las imágenes de prueba viven dentro de `backend/`) |
| `.env.example` | documenta todas las `AI_*` que lee `config.py`; coherente. No documenta `AI_LAB_*` (intencional) |

Pruebas en el entorno integrado: una copia de solo `backend/` (sin `experiments/`, sin `pytest.ini`, importación por defecto de pytest) recoge y pasa las pruebas del agente. Con `INSTALL_DEV=true` basta `docker compose exec backend pytest app/ai_agents/tests`. **No se levantó Docker** (el entorno integrado no está disponible aquí).

### 13.8 Reconocimiento, clasificación y conteo (AI-006)
**Dos capas, ambas sin tocar el contrato público.** (1) El prompt `vision-v3` pide nombres específicos solo cuando se ven y clasifica cada duda (`tipo_incertidumbre`: `clasificacion`, `cantidad`, `visibilidad_parcial`, `variante`, `contenido`, `duplicado`; sin porcentajes). (2) `reconocimiento.procesar()` aplica reglas deterministas al texto de las detecciones antes de construir el inventario:
- **Descarta solo con evidencia explícita en el nombre, con motivo visible** (`RespuestaAgente.descartados`; COR-008): instalaciones fijas (el sustantivo principal es pared, piso, lavabo, escalera…; puertas/ventanas solo con evidencia de instalación: «de entrada», «empotrada», «fija»…), reflejos, partes de mueble («cajones de la cómoda») y contenido de una caja ya contada («libros dentro de la caja»). **Nunca** por coexistencia (cajas y libros en la misma foto) ni por una palabra suelta: «puerta desmontada», «mueble de TV con puertas», «armario con puertas», «ventana desmontada» y «espejo portátil» se conservan; cualquier indicio de transportabilidad gana. Ante la ambigüedad se conserva y se registra la duda (`clasificacion` para «Puerta»/«Ventana» sueltas; `duplicado` para «Libros» junto a cajas o «Cajones» junto a una cómoda). Nada se pierde en silencio.
- **Registra, sin corregir** (`incertidumbres_detalle`, origen `regla_local`): variante no distinguible (sofá, lámpara, planta, mesa), cantidad sospechosa de contar plazas/módulos (sofá de N plazas ×N; en L/U ×≥2), posible duplicado (filas idénticas) y caja cerrada con contenido desconocido. No añade la duda si el modelo ya la declaró.
- **Nunca** cambia cantidades, asigna `catalogo_id`, inventa medidas/pesos ni genera acciones nuevas (`confirmar_cantidad`, segunda toma: AI-007). `confirmar_contenido` sigue produciéndose igual (caja cerrada, contenido desconocido; una foto clara de caja cerrada es `ok`).
- Límites de P2 (`cfdf0ec`) replicados en `schemas/_provisional.py` y probados: nombre ≤120, categoría ≤60, `catalogo_id` ≤80, `grupo_id` ≤60, cantidad 1–500, ≤200 objetos.

**Evaluación (`evaluacion.py`).** Tres ejes que no se mezclan: procedencia del resultado (`simulado`/`real`/`desconocido`, **deducida de `meta`** por `procedencia_de()` dentro de `evaluar()`; `--origen`/`origen=` es solo declarativo: si contradice los metadatos se rechaza con `ProcedenciaContradictoria`, y declarar «real» nunca basta; real exige `simulado=false`, proveedor `openrouter`, modelo, request_id y sin escenario Mock; cualquier otra cosa es `desconocido` y no da métricas — COR-008.3), nivel de la referencia (`ilustrativa`/`verificada`, esta última exige `verificada_por` y fecha) y la comparación. Solo procedencia `real` + `verificada` calcula precisión/recall por unidades, exactitud de conteo y de clasificación; en cualquier otro caso se informa la comparación y la razón por la que no hay métricas. Las referencias de P4 se importan siempre como `ilustrativa`. Fotos y referencias viven en `.local-ai/` (ignorado por Git).

**Límite de la procedencia:** `meta` es un JSON local; quien edite el archivo puede falsificarlo. El control evita atajos y errores, no es una certificación independiente de autenticidad (la evidencia fuerte es el registro de consumo, `usage.jsonl`, con su `request_id`).

**Riesgos**: las listas de palabras son en español; un nombre atípico del modelo pasa sin regla (se queda como lo dijo, sin duda registrada); la decisión «sofá ×3» sigue siendo humana (AI-007).

### 13.9 Calidad de evidencia y segunda fotografía (AI-007)
**Capa sobre el agente de una toma.** `AgenteAnalisis` sigue analizando UNA fotografía; `evidencia.py` mantiene el `EstadoGrupo` (tomas, inventario consolidado, acciones pendientes, respuestas, datos dados por la persona, notas, fallos técnicos) y es **lógica pura y serializable**: el laboratorio lo guarda en el navegador y AI-009 lo guardará en PostgreSQL. No hay endpoints de producción (`/ai/cotizaciones/...`) ni cambios de frontend.

| Nivel de evidencia | Cuándo | Acción |
|---|---|---|
| `invalida_tecnica` | formato/archivo inutilizable (lo rechaza `imagenes.py` con 422 antes del agente) | no consume foto ni llamada |
| `insuficiente_visual` | el modelo marca `calidad=repetir` (borrosa, oscura, tapada, lejana) | `otra_fotografia` (1.ª toma) |
| `insuficiente_semantica` | foto nítida sin ningún objeto transportable | `otra_fotografia` (1.ª toma) |
| `incompleta` | foto clara con dudas o cajas cerradas | `confirmar_contenido` / `confirmar_cantidad` |
| `suficiente` | sin dudas | `awaiting_confirmation` |

**Acciones** (siempre `AccionRequerida` de P2; ids `act-NNN` ≤ 20 caracteres; una por (tipo, objeto); jamás se repite una pregunta ya hecha o contestada): `otra_fotografia` (bloquea; métodos fotografía/descripción/desconocido; desaparece al agotar las 2 fotos), `confirmar_contenido` (bloquea; descripción, fotografía mientras quede una, peso manual, desconocido), `confirmar_cantidad` (no bloquea: cantidad distinta entre fotos, posible duplicado, duda de cantidad; una general sin `objeto_id` para lo que coincide), `confirmar_peso` (no bloquea; solo objetos **sin** datos de catálogo) y `confirmar_medidas` (solo si el peso ya se conoce y faltan medidas; una pregunta por objeto). El peso/medidas desconocidos nunca se inventan: la estimación es AI-008.

**Segunda fotografía** (el prompt no cambia: se analiza igual y se *concilia* con el inventario previo; pasar el inventario al modelo lo sesgaría hacia «ver» lo ya contado): emparejamiento por nombre equivalente o familia+variante (`igual` / `posible` / distinto); **nunca suma**. Coincide ⇒ una vez (una pregunta general); previo ausente ⇒ se conserva; nuevo ⇒ se añade con id nuevo; cantidad distinta ⇒ **se conserva la previa** (§6.3), `requiere_revision` y pregunta; variante sin precisar ⇒ posible duplicado y pregunta; cajas **con contenido** en la 2.ª foto mientras la 1.ª tiene cajas de contenido desconocido ⇒ no se añaden (8 objetos, no 13), la pregunta de contenido se actualiza con lo visto y el reparto lo confirma la persona (la consolidación automática es AI-008); lo que la persona ya dijo (`datos_usuario`) no se pisa; los ids previos se mantienen. Una 2.ª foto insuficiente **no se integra**: se conserva el inventario y se permite aclarar manualmente; si la 1.ª tampoco fue utilizable → `manual_review`.

**Límites y estados.** Máximo 2 fotos (`limite_de_fotos`, 409; el número de toma lo decide el estado, no el cliente); la misma imagen (sha256) no es otra foto (`foto_ya_analizada`, 409) y se rechaza **antes** de llamar al proveedor. Un fallo técnico (`registrar_fallo_tecnico`) no consume foto ni toca el inventario y **replica `anular_intento_por_fallo` de P2**: antes del umbral el grupo queda en `failed` (con motivo; sigue aceptando análisis); al `MAX_REINTENTOS_TECNICOS` = 3.º fallo **acumulado** (un éxito no los reinicia) pasa a `manual_review` con motivo y se rechazan nuevos análisis (`reintentos_agotados`, 429 como P2) y respuestas/fallos (`grupo_cerrado`, 409); con las 2 fotos usadas un fallo va directo a `manual_review` (`_fijar_estado_grupo`). Una toma buena limpia el `failed` pero no el contador. `awaiting_information` si hay una acción bloqueante; `awaiting_confirmation` si solo quedan no bloqueantes (la persona confirma el inventario); `manual_review` si dos fotos son insuficientes, un dato indispensable sigue desconocido tras las dos fotos y la respuesta manual, o una aclaración no se puede interpretar (p. ej. cantidad sin cifra única); **nunca** `completed`/`calculating` (eso exige confirmar el inventario, AI-009). Respuestas de texto: el contenido describe, no crea objetos; una cantidad solo se fija si el texto trae una cifra inequívoca.

**Laboratorio (COR-009.1: solo Mock).** `POST /grupo/analizar` (multipart, mismas validaciones que `/analizar`, más `estado`), `POST /grupo/responder`, `POST /grupo/fallo`; el servidor no guarda nada, de modo que el **navegador controla el estado, `cotizacion_id`, `grupo_id` y los contadores** y podría reiniciar límites de fotos y cuotas. Por eso estas rutas **rechazan** (403 `grupo_solo_mock`) todo modelo distinto de `mock` o `confirmar_real`, antes de leer la foto, reservar consumo o crear proveedor/cliente; nunca lo sustituyen en silencio por Mock. El análisis real sigue en `/analizar` con todos sus controles. En AI-009 el estado y la identidad serán autoritativos del backend (P2) y se podrá reabrir el modo real. La interfaz (COR-009.3) solo *representa* las decisiones del agente (alertas, contador, comparación, distintivo simulada/real) sin duplicar reglas.

**Riesgos**: la equivalencia de nombres es textual (un modelo que nombre distinto el mismo objeto genera un objeto «nuevo» que la persona deberá fusionar al confirmar); sin persistencia el estado depende del cliente en el laboratorio.

### 13.10 Integración del catálogo de P2 (AI-008)
**Qué es de quién.** La búsqueda (`buscar_objeto`, pg_trgm, umbral 0,45) y la fusión de datos (`enriquecer_objeto`: no pisa lo que fijó la persona; caja sin contenido → peso desconocido) son de P2 (`app/services/catalogo.py`; P1 las llama en Python, sin HTTP). P1 añade lo que P2 no decide: si la coincidencia está **justificada** y de dónde sale cada dato.

**Firmas de P2 verificadas** (`buscar_objeto(db, nombre, categoria, contenido, tipo_servicio)`, `enriquecer_objeto(db, objeto, tipo_servicio)`, `listar_catalogo(db, tipo_servicio, q, categoria, limite)`); una prueba las contrasta con el código fuente sin importarlo.

| Tipo | Significado | Datos |
|---|---|---|
| `exacta` | mismo nombre que el catálogo | sí, `origen=catalogo` |
| `sinonimo` | el nombre COMPLETO es un alias registrado (alias leídos de P2; el puntaje no basta) | sí |
| `aproximada` | única opción con dato de tamaño/variante asumido («Televisor» → 55″; caja sin tamaño → mediana) o solo adjetivos de más | sí + `requiere_revision` (no se quita al resolver otro dato) |
| `variante_ambigua` | el nombre no dice la variante y el catálogo tiene varias | **no**; se pregunta |
| `incompatible` | otra familia/variante/contenido, o palabras que el catálogo no tiene | **no** |
| `sin_coincidencia` | P2 no encontró nada confiable | **no** (`null`, `desconocido`) |
| `catalogo_no_disponible` | error de base de datos | **no**; reintentable (`reenriquecer`) |

**Pipeline** (`AgenteAnalisis._construir`): proveedor de IA → `reconocimiento` → `enriquecer_lote` (UNA sesión, después de la IA) → acciones. Por objeto: normaliza el nombre de búsqueda (sin «cerrada»; contenido → clave del catálogo: «utensilios»→cocina; una mezcla o un contenido sin referencia no se mapea), busca, evalúa (`evaluar`, pura) y solo entonces llama a `enriquecer_objeto` de P2. Si la fusión de P2 elige otro artículo, no se aplica nada. Las dudas quedan en `RespuestaAgente.coincidencias` y `EstadoGrupo.coincidencias` (`motivo`, `candidatos`).

**Sesiones.** `AdaptadorCatalogoP2(db)` usa la sesión del llamador (p. ej. `Depends(get_db)`), no hace commit/rollback ni cierra, y falla si se usa desde otro hilo; `AdaptadorCatalogoP2(fabrica=SessionLocal)` abre una sesión por `lote()`, la revierte y la cierra (solo lecturas; sin transacción durante la llamada de IA). El agente es síncrono y las sesiones de SQLAlchemy no se comparten entre hilos: en AI-009, en un endpoint `async`, la consulta debe ejecutarse en un hilo propio con su fábrica.

**Cajas** (`evidencia.responder`): el contenido dicho vuelve a consultar el catálogo; el **reparto explícito** (`_reparto_cajas`) exige cifra en todos los tramos y suma = cantidad; separa en líneas con ids `obj-NNN` nuevos y marca `contenido`/`cantidad` como datos de la persona; sin reparto no se distribuye (nota + pregunta de peso). La 2.ª foto sigue sin sumar (§6.3).

**Fuentes.** `FakeBackendTools` (`SIMULADO`, `ORIGEN="simulado"`) sigue siendo el catálogo del laboratorio y de las pruebas aisladas; nunca reemplaza al real ante un fallo.

**Verificación.** Aislada: `doble_p2.py` (puntuación difflib sobre las 66 seeds reales y réplica de la fusión de P2) para la política. Real: `python -m app.ai_agents.verificar_catalogo` y `app/ai_agents/tests_postgres/` dentro del contenedor del backend (solo lectura, transacciones revertidas).

**Para AI-009**: estado e identidad autoritativos del backend; inyectar `AdaptadorCatalogoP2` con la sesión de la petición o una fábrica; persistir `coincidencias`; usar `reenriquecer` ante fallos transitorios; el frontend debe mostrar `confirmar_peso` con la variante a elegir y enviar contenido/peso del usuario al confirmar (hoy manda `contenido: null`).

**COR-010 — el puntaje de P2 no es equivalencia.** `buscar_objeto` puntúa con `max(similarity, word_similarity(alias, consulta), word_similarity(consulta, alias))`: una consulta que *contiene* un alias como palabra obtiene 1,0 (diagnosticado: «Cama de perro» contiene el alias «cama» de `cama-matrimonial`). Por eso `evaluar` ya no deduce «sinónimo» del puntaje: recibe los alias del artículo (`AdaptadorCatalogoP2.sinonimos_de`, lectura de `CatalogoItem.sinonimos` con el modelo de P2) y solo acepta como sinónimo un nombre que sea, completo, el artículo o un alias; con palabras de más (que no sean adjetivos) la coincidencia es `incompatible`; sin lista de alias, también se rechaza. Si se rechaza, no se invoca `enriquecer_objeto`, de modo que ninguna reconsulta (`responder`, `reenriquecer`, 2.ª foto) puede reintroducirla: todas pasan por la misma política. Diagnóstico de solo lectura: `python -m app.ai_agents.verificar_catalogo --diagnostico "NOMBRE"`. Límite: `sinonimos_de` filtra por `codigo` (único por tipo de servicio); con varios tipos de servicio habría que filtrar también por tipo.

**COR-011 — resolución por nombre o alias completo.** Orden en `enriquecer`: (1) índice del catálogo (`indice_catalogo`: código, nombre, categoría, contenido y alias de los artículos ACTIVOS del tipo de servicio; una lectura por lote, en la misma sesión; sin catálogo paralelo) y `resolver_exacto` con una comparación literal (`_exacto`: minúsculas, sin tildes ni signos, sin «cerrada»; no ordena palabras ni aplica sinónimos, porque `clave` convierte «sillón» en «sofá»); (2) si hay un único dueño se llama a `buscar_objeto` de P2 pasándole el contenido que implica ese artículo (o, en cajas, el que sale del nombre: «cosas varias» → `varios`, «ollas» → `cocina`), porque P2 solo suma +0,3 al contenido cuyo texto aparece como palabra de la consulta; si P2 aun así devuelve otro artículo se repite UNA vez con el nombre canónico y, si persiste, se rechaza sin aplicar nada; (3) varios dueños ⇒ `variante_ambigua` (candidatos), sin consultar a P2 ni aplicar prioridades inventadas; (4) `evaluar` (COR-010) con la lista de alias: un alias registrado manda sobre las heurísticas de familia/variante (las seeds actuales con «?» por tilde se leen con el «?» como comodín, sin modificarlas) y su contenido queda implícito. El genérico de una palabra («sofá», «cama», «mesa») sigue ambiguo; el de varias palabras («lámpara de noche») es una variante concreta. Con `FakeBackendTools` el índice sale de su semilla. Barrido: `python -m app.ai_agents.verificar_catalogo --barrido` (y `tests_postgres`).

**COR-012 — la coincidencia exacta no se vuelve a decidir por similitud.** P2 no tiene «aplicar por identificador»: `enriquecer_objeto` siempre busca de nuevo, y la similitud puede preferir otro artículo («mesa de cocina» → caja de cocina por el +0,3 de contenido). Por eso `indice_catalogo` trae los datos de cada artículo activo con `ItemCatalogo.desde_modelo` (P2) y, con nombre o alias completo de un único artículo, `enriquecer` aplica ese artículo directamente con `fusionar` (mismas reglas que `enriquecer_objeto`: lo del usuario no se pisa, caja sin contenido → peso `null`, categoría solo si faltaba; la política `evaluar` y la aproximación de tamaño siguen igual) sin llamar a `buscar_objeto` ni `enriquecer_objeto`. Los candidatos de la política salen del índice (sin `listar_catalogo`). Búsqueda difusa de P2 (+ política + fusión de P2): solo sin coincidencia completa. Riesgo controlado: la duplicación de la fusión (~12 líneas) la vigila `test_la_fusion_directa_equivale_a_enriquecer_objeto_de_p2` contra P2 real y su réplica en el doble.

**COR-013 — ciclo de vida de las sesiones.** Con `fabrica`, `_con_sesion` abre una sesión, ejecuta la función recibida y en `finally` hace `rollback()` y cierra: los objetos ORM cargados caducan en ese momento. Regla: **dentro de la función que recibe la sesión se consulta Y se convierte** a modelos Pydantic (`EntradaCatalogo`, `ItemCatalogo`); solo eso sale del contexto. `indice_catalogo` lo hacía fuera (recorría `CatalogoItem` tras el rollback → `DetachedInstanceError`, visible solo con fábrica y sin `lote()`, p. ej. `responder()` → `reenriquecer`). El resto de consultas ya devuelve esquemas de P2. No se hace commit, no se quita el rollback ni se toca `expire_on_commit`; cada hilo usa su adaptador y su sesión. Las pruebas PostgreSQL ya no dependen de una sesión de fixture: recorren el comprobador con `SessionLocal`. El doble de P2 caduca sus filas igual que SQLAlchemy.

### 13.11 Endpoint `/analizar` sobre PostgreSQL (AI-009.A)

> *Histórico, AI-009.A.* Sigue vigente como ruta canónica; el contrato de respuesta pasó a `AnalisisFoto` (`ResultadoAnalisis` + `request_id`, `simulado`, `proveedor`, `modelo`) y `/responder` y `/confirmar` se integraron en INT-002: ver 13.12 y siguientes.

```
cliente ─multipart─▶ router (async)            lee el formulario con límites; no confía en estado ni contadores del cliente
                      └▶ servicio.analizar      valida ids/imagen · elige proveedor (entorno) · verifica cotización
                           ├─ procesar_imagen   decodifica TODO, quita metadatos (hilo)
                           ├─ repo.reservar     ┐ UNA transacción, cotización FOR UPDATE: idempotencia → grupo libre → acción válida →
                           │                    │ límites (foto repetida, 2/grupo, fallos, llamadas reales ≤ 6) → P2.registrar_intento →
                           │                    ┘ ≤ 6 fotos por cotización → fila `ai_operaciones` (commit)
                           ├─ repo.marcar_en_curso   commit + reserva CT-006 «resultado_desconocido» (solo real) ANTES de salir
                           ├─ proveedor (Mock en hilo · OpenRouter en el bucle, con los controles de AI-004)   ← sin transacción abierta
                           ├─ agente + catálogo real (hilo; sesiones cortas) + evidencia (consolidación AI-007)
                           └─ repo.finalizar_exito/fallo   una transacción: P2.guardar_analisis (inventario, acciones, estado), `ai_estados_grupo`,
                                                          CT-006, respuesta guardada para repetir
```

- **Fuente de verdad**: inventario, acciones, contadores y consumo son de P2. `ai_estados_grupo` guarda el `EstadoGrupo` del agente (tomas con su huella, datos dichos por la persona, coincidencias); tras guardar en P2 sus ids `obj-/act-` se reasignan a los del servidor (`operacion.mapa_de_ids_nuevos`: P2 numera las líneas nuevas en orden) y el inventario del estado se sustituye por lo que P2 devolvió.
- **Estados de `ai_operaciones`**: `reservada` (foto contada, proveedor no contactado) → `proveedor_en_curso` → `completada` | `fallida` | `resultado_desconocido`. Una operación activa más vieja que `timeout + 30 s` se cierra al llegar otra petición del grupo o la misma clave: `reservada` → `fallida` (`no_enviada`); `proveedor_en_curso` → `resultado_desconocido` (nunca se reenvía; la foto se devuelve y se cuenta un fallo técnico; las llamadas reservadas se consideran gastadas).
- **Idempotencia**: `UNIQUE (cotizacion_id, clave)`. Con la clave presente y la huella `sha256(cotización|grupo|acción|imagen)`: terminada → se devuelve lo guardado (`Idempotent-Replayed: true`); en curso → 409 `operacion_en_curso` (+ `Retry-After`); otra huella → 409 `clave_reutilizada`. Sin clave no hay idempotencia por clave, pero la misma fotografía en el grupo se rechaza (`foto_ya_analizada`). El cliente debe usar una clave NUEVA para un reintento deliberado.
- **Tope de llamadas reales** (6): suma en PostgreSQL de `coalesce(llamadas_realizadas, llamadas_reservadas)` bajo el bloqueo de la cotización; cada operación reserva UNA llamada. **COR-014.2**: el endpoint fuerza `max_reintentos=0` (`operacion.config_efectiva`, ignora `AI_MAX_RETRIES`), de modo que cada posible llamada real tiene su reserva CT-006 persistente antes de salir y su evento terminal con el mismo `request_id`. Un reintento interno no tendría ni una cosa ni la otra; se retomará cuando exista persistencia y CT-006 por cada llamada individual. Un resultado desconocido (timeout, corte) nunca se reenvía solo; la persona reintenta con una clave nueva y cuenta contra el tope.
- **Recepción (COR-014.1)**: `recepcion.receive_limitado` envuelve `receive` del ASGI solo para esta ruta: cuenta bytes reales (413 al superar `AI_MAX_BODY_MB`), plazo total de recepción (408, `AI_UPLOAD_TIMEOUT_S`) y deja pasar la desconexión (400). Se aplica antes del analizador multipart (que guarda en disco por encima de 1 MB) y antes de cualquier reserva; el archivo sigue limitado por `AI_MAX_IMAGE_MB`.
- **Proveedor**: `AI_PROVIDER=mock` (por defecto) o `openrouter`; el real exige además `AI_LAB_REAL_ENABLED=true`, `OPENROUTER_API_KEY` y un modelo en `AI_ALLOWED_MODELS`; sin ellos → 503, nunca respaldo silencioso a Mock. El Mock del endpoint usa el catálogo REAL de P2; `AI_MOCK_SCENARIO` (solo servidor) permite fijar un escenario Mock (no está en el compose actual).
- **Catálogo caído**: los objetos sin enriquecer se persisten (`reenriquecer`); `servicio.reenriquecer_pendientes` o una nueva fotografía los completan sin proveedor ni foto nueva.
- **Pruebas**: `tests_postgres/test_endpoint_analizar.py` crea y borra sus propias cotizaciones (confirma transacciones como producción); el proveedor real se sustituye por un doble sin red.

### 13.12 Integración P1/P2 (INT-002)

```
POST /api/ai/cotizaciones/{id}/analizar   ← P1 (ai_agents/router.py): ÚNICA ruta; recepción ASGI acotada → reserva → proveedor → agente/evidencia → P2.guardar_analisis
POST /api/ai/cotizaciones/{id}/responder  ← P2 (routers/ia.py) → services/agente.responder → puente.aplicar_respuesta → evidencia.responder (P1) → P2.guardar_estado
POST /api/ai/cotizaciones/{id}/confirmar  ← P2 (routers/ia.py) → services/agente.confirmar → puente.preparar_confirmacion → P2.confirmar_inventario → puente.sincronizar_tras_confirmar
```

- **Fuentes de verdad**: PostgreSQL de P2 (`inventario_items`, `acciones`, `grupos`, `cotizaciones`) para inventario, acciones y estado; `ai_estados_grupo` solo para lo que el agente necesita y P2 no tiene (tomas con su evidencia, comparación, coincidencias con el catálogo, respuestas, campos dichos por la persona). `estado_agente.estado_autoritativo` reconstruye el `EstadoGrupo` sobre lo de P2 ANTES de cada operación (análisis, respuesta, confirmación); la procedencia «usuario» se deriva de `origen_medidas`/`origen_peso` y se une a lo ya guardado. Así no existen dos inventarios que puedan divergir y una 2.ª fotografía nunca restaura uno viejo.
- **Bloqueos**: todas las rutas toman primero `cotizaciones FOR UPDATE` y luego filas `ai_*` (un solo orden: sin interbloqueos). Mientras exista una `ai_operaciones` activa (`reservada`/`proveedor_en_curso`, no vencida) en un grupo, `/responder` de ese grupo y `/confirmar` responden 409 `grupo_ocupado`; las vencidas se cierran antes sin reenviar nada. Ninguna transacción abarca una llamada externa: `/responder` y `/confirmar` no hacen ninguna.
- **/responder** en una transacción: valida la acción (P2: 404/409/422) → estado autoritativo → `evidencia.responder` (+ `reenriquecer` de lo pendiente, sin pisar datos de la persona) → `guardar_estado` (P2 asigna ids; `mapa_de_ids_nuevos` reasigna los del agente) → se reescribe el estado del agente con lo que P2 guardó → la acción queda resuelta con la respuesta de la persona.
- **Ámbitos de idempotencia**: `analizar` → `ai_operaciones (cotización, clave)` con huella del contenido; `responder`/`confirmar` → `solicitudes_idempotentes (cotización, clave)` con operación y huella. Son tablas distintas: la misma clave en dos operaciones no choca (el frontend usa una por acción). Misma clave con otro contenido: 409 `clave_reutilizada` (analizar) / 422 `idempotency_key_reutilizada` (responder, confirmar).
- **Confirmación**: P2 decide (`completed` con caso y PDF, o `manual_review`); el estado del agente refleja ese estado y el inventario confirmado. Lo que el frontend no envíe en `/confirmar` (contenido, procedencia) P2 lo guarda tal cual: el cliente debe reenviar el inventario completo (ver `AI-009A-VALIDACION.md` §8).

#### 13.12.1 Política de protección de datos en la confirmación (COR-015)

`puente.preparar_confirmacion` (cotización `FOR UPDATE` → operaciones activas → `validar_confirmacion`) se ejecuta antes de `confirmar_inventario`; si rechaza, la transacción se revierte entera y la reserva idempotente se libera (la misma clave puede reutilizarse con un cuerpo corregido). Reglas por objeto con `id` existente: (1) `grupo_id` inmutable; (2) `categoria`, `contenido` (no vacío), `catalogo_id` (si no se renombra), `medidas_cm` y `peso_unitario_kg` conocidos no pueden pasar a `null`; (3) un valor de medidas/peso distinto del guardado exige `origen = usuario`; (4) con el mismo valor, la procedencia no puede degradarse (usuario → catálogo/desconocido). Un `null` nunca se interpreta: se rechaza y se indica el campo. Objetos sin `id` o con `id` desconocido son nuevos y no se comparan. Combinaciones incoherentes (valor conocido con origen `desconocido`) las rechaza antes el esquema (422 `validacion`). Una cotización ya calculada no se valida aquí: P2 responde su 409.

#### 13.12.2 Identificadores y eliminación explícita (COR-015.1)

`validar_confirmacion` empieza por `_validar_identificadores`, bajo el mismo bloqueo y antes de escribir: (1) todo `id` no nulo debe ser un `obj-NNN` de ESTA cotización (los códigos son por cotización, así que uno ajeno o inventado simplemente no existe aquí) y no repetirse; (2) `ids_eliminados` solo puede contener ids existentes, sin duplicados y ausentes del inventario; (3) todo objeto existente que no esté en el inventario debe estar en `ids_eliminados`. Solo después se aplican las reglas de datos de COR-015. `ids_eliminados` forma parte de `model_dump_json()` y por tanto de la huella de la solicitud idempotente (mismo cuerpo salvo `ids_eliminados` con la misma clave → 422 `idempotency_key_reutilizada`). `confirmar_inventario` de P2 no cambió: sigue reemplazando el inventario, pero solo recibe cuerpos ya validados.

#### 13.12.3 Recuperación de análisis vencidos en la revisión manual (COR-016)

Dos mecanismos con plazos distintos y un orden fijo en `POST /cotizaciones/{id}/revision`: (1) P1 (`puente.recuperar_para_revision`): cotización `FOR UPDATE` → operaciones `reservada`/`proveedor_en_curso` fuera de su plazo (`timeout + 30 s`) → `resultado_desconocido` (o `fallida`/`no_enviada` si no hubo contacto), `anular_intento_por_fallo` (foto devuelta, un fallo técnico) y registro del fallo en el estado del agente; jamás se reenvía; (2) P2 (`liberar_analisis_vencidos`, 10 min): solo actúa sobre grupos que siguen `analyzing`, es decir, los heredados sin operación de P1. Por ese orden la misma interrupción no se cuenta dos veces. Commit tras ambas recuperaciones y antes de `resolver_revision`.

#### 13.12.4 Interpretación del contenido de las cajas (COR-017)

Dos piezas deterministas, sin modelos: (1) `enriquecimiento.interpretar_contenido(texto)` clasifica lo que dice la persona (`afirmativo` con clave `ropa|libros|cocina|herramientas|varios`, `negado`, `incierto`, `mixto`, `desconocido`, `sin_referencia`); `contenido_canonico` solo da clave para `afirmativo`, de modo que una negación, una duda o una mezcla nunca fijan una variante (tampoco desde el nombre del objeto ni desde el contenido guardado). (2) `enriquecer`, para una caja con contenido afirmado y sin coincidencia exacta del nombre, consulta a P2 con «caja [tamaño]» + contenido (las palabras de más como «de mudanza» no alejan la búsqueda de la variante) y `evaluar` sigue decidiendo contra el nombre original. En `evidencia.responder` (acción `confirmar_contenido`, método `descripcion`; el reparto explícito se evalúa antes y no cambia): afirmativo → `contenido` con la etiqueta del catálogo y datos del catálogo (peso del usuario y cantidades no se tocan: `fusionar`); `negado`/`incierto` → sin contenido ni peso, una única repregunta (acción nueva) y a la segunda vez se cierra como contenido desconocido; `desconocido` → igual que el método `desconocido`; `mixto`/`sin_referencia` → se conserva el texto sin variante. Los ids de la repregunta los remapea el puente como cualquier acción nueva.

#### 13.12.5 Cierre técnico y alcance del MVP (AI-010)

AI-010 no cambia la arquitectura: valida el flujo combinado P1/P2 de punta a punta (`/analizar` → `/responder` → `/confirmar` → cálculo, PDF, caso, seguimiento; y `manual_review` → `/revision`) sobre PostgreSQL desechable y Mock (`tests_postgres/test_ai010_cierre.py`), y fija el alcance tecnológico: **nivel 1 implementado** (reconocimiento visual + enriquecimiento con referencias de catálogo); **nivel 2** (referencias visuales de tamaño conocido) y **nivel 3** (realidad aumentada/profundidad) son futuros. Los pesos y las dimensiones son valores de referencia del catálogo (`origen_* = "catalogo"`) o aportados por la persona (`"usuario"`), nunca mediciones tomadas de la fotografía. Operación, modos Mock/OpenRouter y pendientes de P2/P3/P4: `docs/ai/AI-010-VALIDACION-FINAL.md`.

#### 13.12.6 Nombres de variantes, aviso del PDF y tarifas del viaje privado (AI-010.B)

(1) `_resolver_variante` asigna el **nombre canónico** del artículo del catálogo cuando la respuesta solo identifica una variante; conserva un nombre propio ya fijado. (2) `pdf.construir_html` elige el aviso según `precio_manual`. (3) **Cálculo** (`services/calculo.py`, tarifas experimentales): `precio = (base + km adicionales × tarifa_km + ayudantes adicionales × costo + pisos × costo + kg × tarifa_kg) × factor_servicio × factor_acceso`; la base del vehículo incluye conductor, `ayudantes_base` y los primeros `KM_INCLUIDOS` (15, constante operativa porque no hay columna ni migraciones); el límite inferior del rango no baja de la base; el desglose guarda `km_adicionales` y `ayudantes_cobrados`. Los campos nuevos de `VehiculoDatos`/`TarifaDatos` son opcionales (por defecto, comportamiento anterior). Solo viaje privado: no hay carga compartida ni reservas parciales. Datos: `database/seeds/vehiculos.json` y `tarifas.json`.

**Regla documental (DOC-001)**: las correcciones futuras preservan el histórico y solo añaden o actualizan la sección que corresponde; no se reemplaza el documento completo. Las secciones 13.1–13.11 y 13.12–13.12.3 de este archivo se restauraron en DOC-001 (13.1–13.11 desde `a85b9cf`; 13.12–13.12.3 literalmente desde el registro de la sesión que las escribió).
