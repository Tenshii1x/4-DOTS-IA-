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
├── recognition.py       # reconocimiento y conteo (AI-006)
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

## 3. Proveedor de IA intercambiable

```python
class VisionProvider(Protocol):
    name: str          # "mock" | "gemini"
    model: str
    simulated: bool
    def analyze(self, images: list[ProcessedImage], task: VisionTask) -> VisionResult: ...
```

- `VisionResult` incluye la salida validada con Pydantic y un `UsageRecord` (tokens, imágenes, latencia, costo estimado).
- Selección por `AI_PROVIDER=mock|gemini` (por defecto `mock`; sin clave nunca se llama a la red).
- **Proveedor principal propuesto: Gemini Flash-Lite** (SDK `google-genai`): visión nativa, salida JSON con esquema, costo por imagen bajo. **Qwen Flash** queda como alternativa solo si Gemini falla las pruebas reales (disponibilidad, costo o calidad). No se implementan múltiples proveedores salvo ese caso.
- **Decisión final en AI-004**, con un mini-benchmark acotado sobre fotos de `.local-ai/images/` y precios verificados en la documentación vigente del proveedor ese día (no se hardcodean precios de memoria).

## 4. Proveedor Mock

- Determinista: la salida depende de un hash del contenido de la imagen o de un escenario nombrado (`sala_completa`, `caja_cerrada`, `foto_borrosa`, `objeto_oculto`, `sala_cajas_dos_tomas`).
- Marca `simulado=true` en el evento de consumo (CT-006) y con insignia visible "MOCK" en el laboratorio. En el resultado de análisis (CT-002) el esquema de P2 aún no tiene el campo `simulado`; hasta resolver D-06 se señala con una cabecera/envoltorio del laboratorio, nunca mezclando Mock con datos reales.
- Permite desarrollar AI-002…AI-003 y pruebas automáticas sin costo ni red; las pruebas de CI usan solo Mock.
- Los eventos Mock tienen `costo_estimado_usd = 0` y se almacenan separados de los reales, de modo que nunca se confunden en el panel.

## 5. Procesamiento de imágenes (Pillow)

Validar tipo real (JPEG/PNG/WebP/HEIC si hay soporte; si no, rechazar con 422), tamaño máx. (p. ej. 10 MB), corregir orientación EXIF, redimensionar lado mayor a ~1280–1600 px, recomprimir JPEG, **eliminar metadatos (GPS)** y calcular un indicador de calidad básico (nitidez/brillo) antes de gastar tokens. Una foto claramente borrosa o oscura puede pedir repetición sin llamar al modelo.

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
- **Límites técnicos (AI-004)**: máximo de llamadas por cotización (p. ej. 12), tokens de salida por llamada, reintentos (1 reintento técnico) y timeout por solicitud; limitación de tasa por solicitud/IP.
- **Errores del proveedor**: conexión (reintento único con espera), autenticación (sin reintento; error controlado sin exponer la clave) y cuota/límite de tasa (sin reintento inmediato; estado `failed`/`manual_review` conservando los datos). Siempre se registra el evento con su estado.
- **Fuera del alcance del MVP**: gestión financiera de presupuestos, alertas porcentuales de consumo, reservas presupuestarias y facturación automatizada.
- El panel del negocio muestra el consumo; el cliente nunca.

## 10. Laboratorio web independiente

**Decisión: una página HTML ligera servida por FastAPI** (`/ai-lab`), no Gradio.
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
