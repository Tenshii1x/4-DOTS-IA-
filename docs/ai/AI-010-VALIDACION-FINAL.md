# AI-010 — Validación integral y cierre técnico del agente de IA

> Documento de cierre de P1. Sin credenciales: la clave solo vive en el entorno privado del backend.
> Rama `feature/integracion-mvp`. AI-010 es validación, integración y documentación: **no amplía funcionalidades**.
>
> **Estados que se distinguen en todo el documento**
> - ✅ **Ejecutado en AI-010**: lo corrí yo contra PostgreSQL desechable y proveedor Mock, sin red.
> - 📎 **Evidencia previa**: resultado de entregas anteriores (no se repitió en AI-010).
> - 🧪 **Propuesto, pendiente de ejecución**: comando o paso que debe ejecutar P1 (Docker, OpenRouter, frontend); no lo he ejecutado.

## 1. Inventario de capacidades

Responsable: **P1** = agente de IA (`backend/app/ai_agents/`); **P2** = backend, catálogos, persistencia, cálculo, PDF, casos; **P3** = frontend.

| Capacidad | Quién | Estado | Dónde se comprueba |
|---|---|---|---|
| Reconocimiento visual (una foto → objetos) con OpenRouter `google/gemini-3.5-flash-lite` o Mock | P1 | ✅ Mock · 📎 real (3 análisis reales exitosos) | `test_endpoint_analizar.py`; §4 |
| Clasificación y conteo (categoría, cantidad, cajas cerradas) | P1 | ✅ | `test_endpoint_analizar.py`, aisladas |
| Calidad de evidencia (borrosa/oscura → repetir; sin objetos) | P1 | ✅ aisladas | `evidencia.py`, escenarios del Mock |
| Consolidación de fotos del mismo grupo (sin duplicar compartidos) | P1 | ✅ AI-010 B | `test_ai010_cierre.py::test_b_…` |
| Segunda fotografía (máx. 2 por grupo, 6 por cotización) | P1 | ✅ | AI-010 B, `test_endpoint_analizar.py` |
| Interpretación de aclaraciones (peso, descripción, contenido de cajas, reparto) | P1 | ✅ | AI-010 A/C, COR-017 |
| Enriquecimiento con catálogo (exacta, sinónimo, aproximada→revisión, ambigua) | P1 + P2 (catálogo) | ✅ 13/13 · 343 nombres/alias | `verificar_catalogo`, §2.5 |
| Dimensiones y pesos **de referencia** del catálogo (rango mín/estimado/máx) | P2 (datos) + P1 (uso) | ✅ — ver §5: son referencias, no mediciones | catálogo, 76 artículos |
| Conservación de datos del usuario (peso, medidas, nombre, contenido, cantidad) | P1 + P2 | ✅ COR-015 | `test_integracion_mvp.py`, `test_cor015_*` |
| Persistencia PostgreSQL (`ai_estados_grupo`, `ai_operaciones`) y estado tras reinicio | P1 + P2 | ✅ | `test_el_estado_sobrevive_a_un_reinicio_del_backend` |
| Idempotencia (`Idempotency-Key`; ámbitos separados análisis/responder/confirmar) | P1 + P2 | ✅ | `test_endpoint_analizar.py`, `test_integracion_mvp.py` |
| Límites: 2 fotos/grupo, 6/cotización, 6 llamadas reales/cotización, recepción acotada (COR-014) | P1 | ✅ | `test_cor014.py`, AI-010 B |
| Recuperación de análisis vencidos (COR-016) | P1 + P2 | ✅ | `test_cor016_*` |
| Registro de consumo CT-006 (mock separado de real) | P1 escribe · P2 expone | ✅ | `GET /api/consumo-ia`, `test_consumo_ia.py` |
| Confirmación con validación anti-degradación e `ids_eliminados` (COR-015/015.1) | P1 + P2 | ✅ | `test_cor015_*`, `test_cor151_*` |
| Cálculo de precio, vehículo y ayudantes | P2 | ✅ AI-010 A | motor de P2 (no modificado) |
| PDF, caso y seguimiento público | P2 | ✅ AI-010 A | `/pdf`, `/api/seguimiento/{token}`, `/api/casos` |
| Revisión manual (`manual_review`) y su resolución (`recalcular`, `precio_manual`) | P2 | ✅ AI-010 D | `POST /revision` |
| Pantallas, captura de datos, `grupo_id` por área, ajuste de `frontend/src/api.ts` | **P3** | 🧪 pendiente de validación visual | §4, §6 |

## 2. Pruebas integrales del backend (✅ ejecutadas)

Entorno: PostgreSQL 16 **desechable** (puerto 55432, base `cotiza_test`, fuera de Docker y de la base de trabajo), migrado a `b7e41c2d9f10` y sembrado con las seeds de P2 (76 artículos activos), proveedor Mock, sin red. Los datos de traslado son **de prueba** («Origen 1», «Destino 2», «Origen de prueba»).

### 2.1 Resultados

| Verificación | Resultado |
|---|---|
| Suite aislada de P1 (`experiments/ai/pytest.ini`) | **1238 aprobadas, 1 omitida** |
| Suite combinada PostgreSQL (`app/ai_agents/tests_postgres` + `tests`) | **527 aprobadas** (524 + 3 de AI-010) |
| Comprobador funcional del catálogo | **13 de 13** casos |
| Barrido de nombres y alias | **343** nombres/alias · 20 genéricos pendientes de aclaración · **0** asignaciones incorrectas · **0** sin resolver sin justificación |
| Catálogo | 76 artículos activos |
| Head de Alembic | `b7e41c2d9f10` (único) |
| `.local-ai/logs/usage.jsonl` real | intacto (3322 B, 01:25) |

Evidencia previa 📎: 1238 + 524 = 1762 pruebas verdes antes de AI-010; tres análisis reales exitosos con OpenRouter y dos aclaraciones desde el frontend integrado (antes de COR-017); auditoría de COR-017 aprobada con observaciones no bloqueantes.
Total con AI-010: 1238 aisladas + 527 combinadas = **1765** aprobadas (+ 1 omitida).

### 2.2 Escenario A — cotización completa (nuevo: `test_ai010_cierre.py::test_a_…`)
Crea la cotización (`POST /api/cotizaciones`, traslado de prueba), completa la distancia (12 km), analiza una foto, responde las dos aclaraciones (cajas: «2 de ropa, 2 de libros y 1 de utensilios de cocina»; mesa: «de 6 personas»), confirma el inventario completo y comprueba: estado `completed`, precio con rango y moneda, vehículo, ayudantes, volumen y peso, PDF (`%PDF`), seguimiento 200, caso persistido y visible en el panel, idempotencia de `/confirmar` (misma clave → misma respuesta, un solo caso) y que `/responder` y `/confirmar` no contactan proveedor. Mismo recorrido por `curl` contra un `uvicorn` local con Mock (§4.3): `completed`, precio USD 330–430, «Camioneta de caja 10 pies (1.3 t)», 2 ayudantes, PDF 200 `application/pdf`, seguimiento 200, y el consumo simulado (1 llamada) en el panel.

### 2.3 Escenario B — dos fotografías de una misma área (nuevo: `test_b_…`; reutiliza `test_integracion_mvp.py` y `test_endpoint_analizar.py`)
Mismo `grupo_id`: primera foto → reparto de cajas → segunda foto (`sala_cajas_toma2_contenido`). Comprueba: el sofá compartido conserva su `id` y no se duplica; las cajas siguen sumando 5 (no 5+5 ni 6) con sus tres variantes del catálogo; procedencias conservadas; una llamada por foto; **la tercera foto del grupo se rechaza** (409 `limite_de_fotos`) sin llamar al proveedor. Los límites de 6 fotos por cotización y de la foto repetida los cubren las pruebas existentes (`test_seis_fotografias_en_tres_grupos_y_la_septima_se_rechaza…`, `test_la_misma_fotografia_en_el_grupo_no_cuenta_dos_veces`).

### 2.4 Escenario C — contenido de cajas (reutilizado, sin duplicar)
| Caso | Prueba existente |
|---|---|
| Descripción afirmativa («cajas contienen libros» y 12 frases más) | `test_cor017_caso_real_13_cajas_con_libros`, `test_cor017_descripciones_afirmativas_…` |
| Reparto explícito con distintos contenidos (total conservado) | `test_reparto_de_cinco_cajas_…`, `test_cor017_el_reparto_explicito_con_13_cajas_…` |
| Peso manual (procedencia `usuario` sobrevive a la 2.ª foto) | `test_peso_manual_conserva_la_procedencia_…`, `test_cor017_un_peso_manual_previo_…` |
| Respuesta incierta o negada (una sola repregunta, sin ciclo) | `test_cor017_negacion_o_duda_…` |
| Contenido desconocido / «no sé qué contienen» | `test_informacion_desconocida_…`, `test_cor017_no_se_que_contienen_…` |
| Conservación de cantidades y datos | las anteriores + `test_cor017_el_contenido_aclarado_sobrevive_a_una_segunda_fotografia` |

### 2.5 Escenario D — revisión manual (nuevo: `test_d_…`; reutiliza `test_con_acciones_bloqueantes_…` y `tests/test_revision_manual.py`)
Sin distancia y con preguntas abiertas, `/confirmar` termina en `manual_review` con motivo; **sin precio, sin vehículo y PDF 404** (no se inventa nada). `/revision` sin token → 401. Con el token del panel, `precio_manual` (vehículo del catálogo, 2 ayudantes, 1500–1800) deja la cotización en `completed` con caso y PDF, y queda el historial de revisión. La resolución `recalcular` y los 422 los cubre `tests/test_revision_manual.py`.

## 3. Guía de instalación y funcionamiento

> Fuente de las variables: `docker-compose.yml` (servicio `backend`), `backend/app/config.py` y `docs/ia-en-docker.md`. Nombres comprobados con `grep` contra el código. **Los comandos Docker y OpenRouter son 🧪 propuestos: en mi entorno de trabajo no tengo acceso al socket de Docker y no hago llamadas reales.** Ejecútalos desde la raíz del repo.

### 3.1 Levantar el backend (Docker Compose) 🧪
```bash
cp -n .env.example .env            # solo si no existe; .env está en .gitignore
docker compose up -d db backend    # el backend ejecuta: alembic upgrade head && python -m app.seed && uvicorn …
docker compose logs --tail 30 backend
```
Con `up`, el comando del servicio **aplica las migraciones** (`alembic upgrade head`) y **carga las seeds** (`python -m app.seed`) al arrancar. Comprobaciones:
```bash
docker compose exec backend alembic heads      # → b7e41c2d9f10 (head)
docker compose exec backend alembic current    # → b7e41c2d9f10 (head)
curl -s http://localhost:8000/health           # → {"status":"ok","db":"ok"}
```
✅ Equivalente verificado fuera de Docker: `alembic heads` → `b7e41c2d9f10 (head)` y `/health` → `{"status":"ok","db":"ok"}` sobre el PostgreSQL desechable.

### 3.2 Modo Mock (por defecto) 🧪
Sin configurar nada el compose usa `AI_PROVIDER=mock`, `AI_LAB_REAL_ENABLED=false` y sin llave. Para fijarlo explícitamente:
```bash
unset OPENROUTER_API_KEY
AI_PROVIDER=mock AI_LAB_REAL_ENABLED=false AI_MAX_RETRIES=0 OPENROUTER_API_KEY= \
  docker compose up -d --no-deps --force-recreate backend
```

### 3.3 Modo OpenRouter (llamadas reales, con costo) 🧪
Configuración real prevista: `AI_PROVIDER=openrouter`, `AI_PRIMARY_MODEL=google/gemini-3.5-flash-lite`, `AI_LAB_REAL_ENABLED=true`, `AI_MAX_RETRIES=0`.

La llave se teclea **sin eco** y solo vive en el entorno de esa terminal (nunca en un archivo versionado ni en el historial):
```bash
read -rs -p "OPENROUTER_API_KEY: " OPENROUTER_API_KEY; echo
export OPENROUTER_API_KEY
AI_PROVIDER=openrouter AI_PRIMARY_MODEL=google/gemini-3.5-flash-lite AI_LAB_REAL_ENABLED=true AI_MAX_RETRIES=0 \
  docker compose up -d --no-deps --force-recreate backend      # recrea SOLO el backend
```
`docker-compose.yml` lee esas variables del entorno del shell (tienen prioridad sobre `.env`). No ejecutes `docker compose config` ni `docker inspect` en este modo: muestran la llave.

Verificar proveedor, modelo, modo real y presencia de la llave **sin imprimirla**:
```bash
docker compose exec backend python -c "import os; print({k: os.environ.get(k) for k in ('AI_PROVIDER','AI_PRIMARY_MODEL','AI_LAB_REAL_ENABLED','AI_MAX_RETRIES')}, '| llave configurada:', bool(os.environ.get('OPENROUTER_API_KEY')))"
curl -s http://localhost:8000/health
```
Esperado: `{'AI_PROVIDER': 'openrouter', 'AI_PRIMARY_MODEL': 'google/gemini-3.5-flash-lite', 'AI_LAB_REAL_ENABLED': 'true', 'AI_MAX_RETRIES': '0'} | llave configurada: True`. Cada análisis responde además `"proveedor":"openrouter"` y `"simulado":false`.
Sin llave o con el interruptor apagado el backend **falla cerrado** (no cae a Mock en silencio): ✅ `test_sin_clave_el_proveedor_real_falla_sin_respaldo_silencioso_a_mock`.

### 3.4 Volver a Mock después de las pruebas 🧪
```bash
unset OPENROUTER_API_KEY
AI_PROVIDER=mock AI_LAB_REAL_ENABLED=false AI_MAX_RETRIES=0 OPENROUTER_API_KEY= \
  docker compose up -d --no-deps --force-recreate backend
docker compose exec backend python -c "import os; print(os.environ.get('AI_PROVIDER'), os.environ.get('AI_LAB_REAL_ENABLED'), bool(os.environ.get('OPENROUTER_API_KEY')))"   # → mock false False
```

### 3.5 Consultar el consumo de IA sin revelar `PANEL_TOKEN` 🧪
`GET /api/consumo-ia` y `/api/consumo-ia/eventos` exigen el encabezado `X-Panel-Token`. Léelo sin eco:
```bash
read -rs -p "PANEL_TOKEN: " PANEL_TOKEN; echo; export PANEL_TOKEN
curl -s -H "X-Panel-Token: $PANEL_TOKEN" "http://localhost:8000/api/consumo-ia" | python3 -m json.tool | head -40
curl -s -H "X-Panel-Token: $PANEL_TOKEN" "http://localhost:8000/api/consumo-ia?cotizacion_id=COT-XXXX" | python3 -m json.tool
curl -s -H "X-Panel-Token: $PANEL_TOKEN" "http://localhost:8000/api/consumo-ia/eventos?simulado=false&limite=20" | python3 -m json.tool
unset PANEL_TOKEN
```
Los simulados van aparte (`"simulado"`) y no suman al gasto; lo real está en `"real"` (`llamadas`, `costo_usd`, `llamadas_sin_costo`). El registro JSONL del contenedor (`/data/ai-usage/usage.jsonl`) se lee con `docker compose exec backend tail -n 20 /data/ai-usage/usage.jsonl` (ver `docs/ia-en-docker.md` §2). ✅ El panel responde 401 sin token y 503 si `PANEL_TOKEN` no está definido.

**No se incorporan** configuraciones privadas de P1 (`.local-ai/`) ni credenciales reales a este documento.

## 4. Prueba visual real para P1 (🧪 pendiente: la hace P1 personalmente)

> **La validación visual NO está realizada.** Esta guía la prepara; no se ejecutó ninguna llamada real.

### 4.1 Antes de empezar
1. Backend en el modo deseado (§3.2 Mock para ensayo; §3.3 para la prueba real) y `curl -s localhost:8000/health` → `ok`.
2. Frontend: `docker compose up -d frontend` y abrir `http://localhost:5173`.
3. Fotografías: 2 de una misma área (misma estancia, otro ángulo) y 1 de otra área. **Máximo 2 por área y 6 por cotización.** Usa imágenes sin datos personales.

### 4.2 Paso a paso desde el frontend
| # | Paso | Qué debe ocurrir |
|---|---|---|
| 1 | Crear una cotización | Aparece un código `COT-…`; estado inicial |
| 2 | Completar el traslado (origen, destino, **distancia en km**, pisos, elevador, acceso) con datos de **prueba** | Se guarda; sin distancia el cálculo irá a revisión manual |
| 3 | Cargar fotografías de **una misma área** (misma `grupo_id`) | 1.ª foto: inventario y preguntas; 2.ª: se **consolida** (sin duplicados) |
| 4 | Cargar fotografías de **otra área** (otra `grupo_id`) | Segundo grupo independiente |
| 5 | Responder aclaraciones (cajas: «cajas contienen libros» o un reparto; mesa: «de 6 personas») | Peso y medidas del **catálogo** (referencias); las preguntas pendientes desaparecen |
| 6 | Revisar el inventario y confirmarlo **completo** | `completed`; si quedan preguntas bloqueantes → `manual_review` (no es un error) |
| 7 | Obtener la cotización | Precio (rango y moneda), vehículo, ayudantes, volumen y peso |
| 8 | Descargar el PDF | Archivo `application/pdf` |
| 9 | Abrir caso y seguimiento | `seguimiento_url` abre; el caso aparece en el panel |
| 10 | Consultar el consumo (§3.5) | Real: 1 llamada por foto aceptada; simulado: 0 si estás en modo real |

### 4.3 Alternativa con `curl` (✅ comprobada contra un `uvicorn` local con Mock y PostgreSQL desechable; cambia `API` para Docker)
Sin `jq`: solo `curl` y `python3`. Datos de traslado **de prueba**. Para 🧪 modo real, exporta antes la llave (§3.3) y usa el backend en modo real; el script no usa la llave.
```bash
export API=http://localhost:8000/api
export FOTO=/ruta/a/foto-sala.jpg          # JPEG, PNG o WebP (máx. 10 MB)
read -rs -p "PANEL_TOKEN: " PANEL_TOKEN; echo; export PANEL_TOKEN
J() { python3 -c "import sys,json; d=json.load(sys.stdin); print(eval(sys.argv[1]))" "$1"; }

# 1-2. Crear la cotización y completar el traslado (distancia 12 km)
COT=$(curl -s -X POST $API/cotizaciones -H 'Content-Type: application/json' \
  -d '{"tipo_servicio":"mudanza","traslado":{"origen":"Origen de prueba","destino":"Destino de prueba","piso_origen":0,"piso_destino":1,"elevador_origen":false,"elevador_destino":false,"acceso":"normal"}}' | J 'd["cotizacion_id"]')
echo "cotizacion: $COT"
curl -s -o /dev/null -w "traslado: %{http_code}\n" -X PUT $API/cotizaciones/$COT/traslado -H 'Content-Type: application/json' \
  -d '{"origen":"Origen de prueba","destino":"Destino de prueba","distancia_km":12,"piso_origen":0,"piso_destino":1,"elevador_origen":false,"elevador_destino":false,"acceso":"normal"}'

# 3. Analizar una fotografía del grupo «sala» (la misma Idempotency-Key repite sin volver a llamar al proveedor)
curl -s -X POST $API/ai/cotizaciones/$COT/analizar -H "Idempotency-Key: demo-$COT-foto-1" \
  -F grupo_id=sala -F "imagen=@$FOTO;type=image/jpeg" > /tmp/analisis.json
python3 - <<'PY'
import json; d=json.load(open('/tmp/analisis.json'))
print("estado:", d["estado"], "| proveedor:", d["proveedor"], "| simulado:", d["simulado"])
for o in d["objetos"]: print(" -", o["cantidad"], o["nombre"], "| peso:", o["peso_unitario_kg"])
for a in d["acciones_requeridas"]: print(" ? ", a["id"], a["tipo"], a["objeto_id"], "|", a["pregunta"])
PY

# 3b. (opcional) SEGUNDA foto de la MISMA área: mismo grupo_id, otra Idempotency-Key. La tercera del grupo da 409 limite_de_fotos.
# curl -s -X POST $API/ai/cotizaciones/$COT/analizar -H "Idempotency-Key: demo-$COT-foto-2" -F grupo_id=sala -F "imagen=@/ruta/foto-sala-2.jpg;type=image/jpeg" | python3 -m json.tool | head -40
# 4b. (opcional) OTRA área: -F grupo_id=cocina con otra foto y otra clave.

# 4. Responder las aclaraciones (los ids salen del análisis)
ACC_CAJAS=$(python3 -c "import json;d=json.load(open('/tmp/analisis.json'));print([a['id'] for a in d['acciones_requeridas'] if a['tipo']=='confirmar_contenido'][0])")
ACC_MESA=$(python3 -c "import json;d=json.load(open('/tmp/analisis.json'));print([a['id'] for a in d['acciones_requeridas'] if a['tipo']=='confirmar_peso'][0])")
curl -s -o /dev/null -w "responder cajas: %{http_code}\n" -X POST $API/ai/cotizaciones/$COT/responder -H 'Content-Type: application/json' -H "Idempotency-Key: demo-$COT-r1" \
  -d "{\"accion_id\":\"$ACC_CAJAS\",\"metodo\":\"descripcion\",\"descripcion\":\"2 de ropa, 2 de libros y 1 de utensilios de cocina\"}"
curl -s -X POST $API/ai/cotizaciones/$COT/responder -H 'Content-Type: application/json' -H "Idempotency-Key: demo-$COT-r2" \
  -d "{\"accion_id\":\"$ACC_MESA\",\"metodo\":\"descripcion\",\"descripcion\":\"de 6 personas\"}" > /tmp/estado.json
python3 -c "import json;d=json.load(open('/tmp/estado.json'));print('pendientes:',len(d['acciones_pendientes']));[print(' -',o['cantidad'],o['nombre'],o['peso_unitario_kg'],o['origen_peso']) for o in d['inventario']]"
# Otros métodos: {"metodo":"peso_manual","peso_unitario_kg":12.5} y {"metodo":"desconocido"}

# 5. Confirmar el inventario COMPLETO devuelto (ids_eliminados vacío = no se quitó nada)
python3 -c "import json;d=json.load(open('/tmp/estado.json'));print(json.dumps({'inventario':d['inventario'],'ids_eliminados':[],'confirmado':True}))" > /tmp/confirmar.json
curl -s -X POST $API/ai/cotizaciones/$COT/confirmar -H 'Content-Type: application/json' -H "Idempotency-Key: demo-$COT-c1" --data @/tmp/confirmar.json | J '"confirmar -> "+d["estado"]'

# 6. Resultado, PDF, caso y seguimiento
curl -s $API/cotizaciones/$COT > /tmp/resultado.json
python3 -c "import json;d=json.load(open('/tmp/resultado.json'));print('precio:',d['precio'],'| vehiculo:',d['vehiculo']['nombre'],'| ayudantes:',d['ayudantes'],'| caso:',d['caso_id'])"
curl -s -o /tmp/cotizacion.pdf -w "pdf: %{http_code} %{content_type} %{size_download} bytes\n" $API/cotizaciones/$COT/pdf
SEG=$(python3 -c "import json;print(json.load(open('/tmp/resultado.json'))['seguimiento_url'])")
curl -s -o /dev/null -w "seguimiento: %{http_code}\n" "${API%/api}$SEG"
curl -s -H "X-Panel-Token: $PANEL_TOKEN" "$API/casos" | python3 -m json.tool | head -20

# 7. Consumo de IA de esta cotización
curl -s -H "X-Panel-Token: $PANEL_TOKEN" "$API/consumo-ia?cotizacion_id=$COT" | python3 -m json.tool | head -40
unset PANEL_TOKEN
```
*(Salida de AI-010 con las tarifas de ejemplo anteriores; con las tarifas experimentales de AI-010.B el mismo recorrido da USD 70–100, ver §11.)* Salida obtenida en la comprobación (Mock): `confirmar -> completed`, `precio: {'min': 330.0, 'max': 430.0, 'moneda': 'USD'} | vehiculo: Camioneta de caja 10 pies (1.3 t) | ayudantes: 2`, `pdf: 200 application/pdf`, `seguimiento: 200`, y el consumo con `"simulado": {"llamadas": 1 …}` y `"real": {"llamadas": 0 …}`. Con OpenRouter debe aparecer `"proveedor": "openrouter"`, `"simulado": false` y la llamada en `"real"`.

**Revisión manual** (si algo queda sin resolver): `/confirmar` devuelve `manual_review` y el motivo; el negocio lo resuelve con el token del panel:
```bash
curl -s -X POST $API/cotizaciones/$COT/revision -H "X-Panel-Token: $PANEL_TOKEN" -H 'Content-Type: application/json' \
  -d '{"decision":"recalcular","nota":"Distancia y datos corregidos"}'          # o "precio_manual" con "precio_manual":{"vehiculo_id":"…","ayudantes":2,"precio_min":1500,"precio_max":1800}
```

## 5. Alcance tecnológico del MVP

| Nivel | Estado | Qué es |
|---|---|---|
| **1 — Implementado** | ✅ | **Reconocimiento visual de objetos y enriquecimiento mediante referencias de un catálogo.** El modelo identifica y cuenta objetos; las dimensiones y pesos salen del catálogo de P2 (rango mín/estimado/máx) o de lo que dice la persona. |
| **2 — Futuro** | ⏳ no implementado | Estimación de dimensiones mediante referencias visuales de tamaño conocido (una puerta, una hoja carta…). |
| **3 — Futuro** | ⏳ no implementado | Medición asistida mediante realidad aumentada y sensores de profundidad. |

**Dimensiones y pesos actuales ≠ mediciones físicas.** Ninguna medida o peso se obtiene directamente de las fotografías: son **valores de referencia del catálogo** (`origen_medidas`/`origen_peso = "catalogo"`) o **datos aportados por la persona** (`"usuario"`). Cuando no hay referencia, el peso queda **desconocido** y se pide aclaración o revisión; nunca se inventa. La interfaz y la demostración deben presentarlo como «estimación a partir de referencias de catálogo», no como medición.

## 6. Integración pendiente del equipo

Nada de esto se modificó ni se incorporó en AI-010 (sin tocar frontend ni otras ramas). **Una versión del catálogo no integrada no se considera validada.**

| Punto | Qué comprobar cuando lleguen P2/P3/P4 | Responsable |
|---|---|---|
| `grupo_id` estable por área | Misma área → mismo `grupo_id` en todas sus fotos; otra área → otro. Un `grupo_id` nuevo por foto rompe la consolidación y el límite por área | P3 |
| Acciones pendientes autoritativas | La interfaz muestra `acciones_pendientes` del backend; no las recalcula ni las oculta | P3 |
| Aclaración ≠ revisión manual | Una aclaración (`awaiting_information`/`awaiting_confirmation` con acciones) se responde en pantalla; `manual_review` es otro estado: sin precio, lo resuelve el negocio | P3 |
| Conservación completa del inventario | `/confirmar` recibe el inventario **completo** devuelto por el backend, con sus `id`, `origen_peso`, `origen_medidas`, `catalogo_id`, `contenido` (COR-015: si falta algo se rechaza 422 `confirmacion_degrada_datos`) | P3 |
| `ids_eliminados` | Un objeto quitado a propósito va en `ids_eliminados`; omitirlo sin listarlo da 422 `identificadores_invalidos` (COR-015.1) | P3 |
| Distancia y datos del traslado | Captura de `distancia_km`, pisos, elevador y acceso (`PUT /traslado`); sin distancia → `manual_review` | P3 |
| Tratamiento de `manual_review` | Mensaje claro (no es un error); mostrar `motivo`; consultar el estado hasta que el negocio resuelva; no mostrar precio | P3 / P2 |
| Ajuste de `frontend/src/api.ts` | Rutas `/api/ai/cotizaciones/{id}/analizar|responder|confirmar`, `Idempotency-Key`, campo `imagen`, payload completo | P3 |
| Nuevos sinónimos del catálogo de P4 | Cuando se integren seeds nuevas: repetir `python -m app.ai_agents.verificar_catalogo` y `--barrido` (343 → N) y la suite combinada. Hasta entonces los 343 son los de las seeds actuales | P4 / P2 → P1 |
| Seeds, tarifas y motor de cálculo | Sin cambios aquí; cualquier cambio de P2 exige repetir §2 | P2 |

## 7. Hallazgos de AI-010

Ningún defecto bloqueante. Un hallazgo **no bloqueante**, *histórico*: **corregido en AI-010.B (§10)**; se conserva el texto original como evidencia:

- **El nombre del objeto toma la frase de la persona al aclarar una variante.** Responder «de 6 personas» a la pregunta de la mesa de comedor deja `nombre: "de 6 personas"` (también «Mesa de comedor de 6 personas» → ese texto y «6 personas» → «6 personas»), aunque `catalogo_id` (`mesa-comedor-6`), medidas y peso son los correctos. Causa: `evidencia._resolver_variante` (AI-008) prueba primero el texto de la persona como nombre y, si el catálogo lo reconoce, lo usa como `nombre` del objeto. Alcance: solo la **etiqueta** mostrada (inventario, PDF); precio, peso y catálogo no se ven afectados. Para la demostración: el nombre queda como lo escribas (no basta con ampliar la frase), así que mira la etiqueta en pantalla o conviértela en un buen nombre al escribirla. Propuesta para una entrega futura: conservar el nombre original y fijar el del catálogo.
- Observación de COR-017 (ya conocida): contenido mixto sin reparto o sin referencia («juguetes») conserva el texto sin variante y con peso desconocido.

## 8. Lista de comprobación para la demostración

- [ ] `docker compose up -d db backend frontend`; `/health` → `ok`; `alembic current` → `b7e41c2d9f10 (head)`.
- [ ] Modo Mock ensayado de punta a punta (§4.2 o §4.3) antes de usar la llave real.
- [ ] Llave tecleada sin eco (§3.3); `llave configurada: True`; proveedor `openrouter`, modelo `google/gemini-3.5-flash-lite`, `AI_MAX_RETRIES=0`.
- [ ] Máximo 2 fotos por área y 6 por cotización; fotos sin datos personales; traslado de prueba.
- [ ] Una misma área con dos fotos (consolidación) y otra área distinta.
- [ ] Una aclaración de cajas (contenido o reparto) y una de peso; mostrar peso/medidas como **referencias del catálogo** (§5).
- [ ] Confirmar inventario completo → precio, vehículo, ayudantes, PDF, caso y seguimiento.
- [ ] Mostrar un caso de `manual_review` (sin distancia) y su resolución por el negocio.
- [ ] Consumo (§3.5): real = fotos analizadas; ninguna llamada de más al responder/confirmar.
- [ ] Volver a Mock (§3.4) y comprobar `mock false False`.
- [ ] No mostrar en pantalla `.env`, la llave ni `PANEL_TOKEN`.

---

# Adenda AI-010.A y AI-010.B (cierre del backend)

> Estados: ✅ ejecutado por Claude en esta entrega (PostgreSQL desechable + Mock, sin red) · 📎 evidencia independiente de P1 · 🧪 propuesto, lo ejecuta P1 (Docker, base de trabajo, OpenRouter, móvil). Lo anterior de este documento se conserva.

## 9. AI-010.A — `manual_review` después de corregir la distancia (✅ comprobado; **no era un defecto**)

La cotización real `COT-BQPXSQWT2SN9XSR3HG4KMJUBR9` (📎 recorrido real con OpenRouter) pasó a `manual_review` por «Falta la distancia del traslado»; después P1 hizo `PUT /traslado` con 12 km. Reproducido en PostgreSQL desechable:

| Paso | Resultado |
|---|---|
| `/confirmar` sin distancia | `manual_review`, motivo «Falta la distancia del traslado», `confirmada=true`, versión 4 |
| `PUT /cotizaciones/{id}/traslado` (12 km) | 200; versión 5, **`confirmada=false`** (la confirmación anterior se invalida); sigue en `manual_review` con el motivo viejo |
| `/confirmar` con la **misma** `Idempotency-Key` | reproduce la respuesta guardada (`manual_review` antiguo): comportamiento diseñado de la idempotencia |
| `/confirmar` con una `Idempotency-Key` **nueva** | `completed`: precio, vehículo, ayudantes, caso, PDF y seguimiento |
| `/revision` con `recalcular` (token del panel) | `completed` |

`manual_review` no bloquea la edición (solo `calculating` y `completed`), así que no se modificó ninguna lógica.

**Flujo del cliente** (recomendado): reconfirmar con `/confirmar` y una clave nueva. **Flujo del negocio**: `/revision` con `X-Panel-Token` (`recalcular`, o `precio_manual` solo si el negocio fija el precio a propósito); deja nota en el historial. Nunca se usa un precio manual para simular que el cálculo automático funciona.

```bash
export API=http://localhost:8000/api
export COT=COT-XXXXXXXX                      # tu cotización en manual_review con distancia ya corregida
curl -s $API/cotizaciones/$COT/estado > /tmp/estado_actual.json
python3 -c "import json;d=json.load(open('/tmp/estado_actual.json'));print(d['estado'],'| v',d['version'],'| confirmada',d.get('confirmada'),'| km',d['traslado'].get('distancia_km'),'| pendientes',len(d['acciones_pendientes']))
json.dump({'inventario':d['inventario'],'ids_eliminados':[],'confirmado':True},open('/tmp/confirmar2.json','w'))"
curl -s -X POST $API/ai/cotizaciones/$COT/confirmar -H 'Content-Type: application/json' \
  -H "Idempotency-Key: reconfirmar-$COT-$(date +%s)" --data @/tmp/confirmar2.json \
  | python3 -c "import sys,json;d=json.load(sys.stdin);print('confirmar ->',d.get('estado'),d.get('error'))"
curl -s $API/cotizaciones/$COT > /tmp/resultado.json
python3 -c "import json;d=json.load(open('/tmp/resultado.json'));print('precio:',d['precio'],'| vehiculo:',d['vehiculo']['nombre'],'| ayudantes:',d['ayudantes'],'| caso:',d['caso_id'])"
curl -s -o /tmp/cotizacion.pdf -w "pdf: %{http_code} %{content_type} %{size_download} bytes\n" $API/cotizaciones/$COT/pdf
# Alternativa del negocio:
read -rs -p "PANEL_TOKEN: " PANEL_TOKEN; echo; export PANEL_TOKEN
curl -s -X POST $API/cotizaciones/$COT/revision -H 'Content-Type: application/json' -H "X-Panel-Token: $PANEL_TOKEN" \
  -d '{"decision":"recalcular","nota":"Distancia corregida"}'; unset PANEL_TOKEN
```

## 10. AI-010.B — correcciones del agente y del PDF

### 10.1 Nombre del objeto tras aclarar una variante (✅ corregido)
`evidencia._resolver_variante`: la frase de la persona («de 6 personas») solo **identifica** la variante; el objeto toma el **nombre canónico del catálogo** (`Mesa de comedor 6 personas`, `Sofá 3 plazas`). Se conservan `id`, cantidad, categoría y procedencias; los pesos y medidas manuales no se tocan (`fusionar` ya respetaba `origen = usuario`). Si la persona **ya había fijado un nombre propio** («La mesa de la abuela»), se conserva su nombre y solo se aplican los datos del catálogo. Sin cambios en el resto de reglas semánticas. Pruebas: `test_ai010b_*` (+6 aisladas) y la aserción del escenario A en PostgreSQL. *Limitación conocida (no corregida, fuera del alcance)*: las cajas repartidas por contenido siguen llamándose «Caja cerrada» (`catalogo_id` y peso sí son los de su variante).

### 10.2 Aviso del PDF según quién fijó el precio (✅)
`services/pdf.py`: precio **automático** → «Estimación preliminar basada en la información proporcionada y las referencias del catálogo. El precio final está sujeto a confirmación del servicio.»; precio **manual del negocio** → «Precio definido por el negocio después de revisar la solicitud.» El diseño no cambia (el cuadro del precio ya distinguía «Precio estimado» / «Precio definido por el negocio…»). Pruebas: `test_ai010b_el_aviso_del_pdf_depende_de_quien_fijo_el_precio` y el caso manual de `test_tarifas_ai010b.py::test_i_…`. Se actualizó `test_html_con_los_datos_de_la_cotizacion`: ya no busca la frase «no garantiza que todo quepa» (texto sustituido por el aviso nuevo) y comprueba el aviso nuevo.

### 10.3 Mensajes técnicos que pueden llegar al cliente (✅ revisado; sin cambios)
Llegan en `error.mensaje` (respuesta HTTP) los de `ai_agents/operacion.py` y `servicio.py` y los de los errores del proveedor. **Ninguno revela secretos** (no incluyen la llave, el token, URLs internas, prompts ni respuestas del modelo; nombran variables de configuración por su nombre). Son diagnósticos operativos útiles para el equipo técnico, por eso **no se cambiaron ni sus textos ni sus códigos**. El frontend **no debe mostrar `error.mensaje` tal cual**: debe mapear `error.codigo` a un texto para la persona.

| `error.codigo` | Origen | Mensaje técnico (menciona) | Texto sugerido para el cliente |
|---|---|---|---|
| `modo_real_deshabilitado` (503) | `operacion.py` | `AI_LAB_REAL_ENABLED` | «El análisis con IA no está disponible ahora.» |
| `credenciales_ausentes` (503) | `operacion.py` | `OPENROUTER_API_KEY` | ídem |
| `modelo_no_autorizado` (503/422) | `operacion.py` | `AI_ALLOWED_MODELS` | ídem |
| `configuracion_invalida` (503) | `servicio.py` | `AI_MOCK_SCENARIO` | ídem |
| `proveedor_autenticacion` · `proveedor_cuota` · `proveedor_servidor` · `proveedor_conexion` · `proveedor_solicitud_invalida` | `servicio.py` | OpenRouter, `OPENROUTER_API_KEY` | «No se pudo analizar la foto. Inténtalo de nuevo; si persiste, el negocio la revisará.» |
| `proveedor_timeout` (504) | `servicio.py` | «Revisa Activity antes de repetir» | ídem + no reenviar automáticamente (pudo generar consumo) |
| `proveedor_respuesta_invalida` | `servicio.py` | esquema del modelo | ídem |
| `registro_no_confiable` (503) | `openrouter.py` | «OpenRouter Activity», «laboratorio» | «El servicio no está disponible.»; aviso al equipo técnico |
| `reintentos_agotados`, `limite_de_fotos`, `limite_llamadas` | `servicio.py`/`operacion.py` | límites | «Alcanzaste el máximo de fotos/intentos; continúa con lo que tienes o pide revisión.» |
| `estado_incompatible`, `confirmacion_degrada_datos`, `identificadores_invalidos` | P2/P1 | datos de la solicitud | texto propio según el caso (§12) |

## 11. AI-010.B — calibración comercial de tarifas (EXPERIMENTAL del hackathon)

> Solo **viaje privado o exclusivo**. **No** hay carga compartida, consolidación de pedidos, reservas parciales ni rutas compartidas (posibles desarrollos posteriores). Las tarifas son **experimentales**, no precios comerciales definitivos: las referencias de P1 (Ciudad de México USD 51; San José USD 56–90; Panamá USD 55; Lima USD 43–81; promedio de puntos medios USD 60.25) son **orientación comercial** de servicios no necesariamente equivalentes, no una tarifa regional oficial ni estadísticamente representativa. Los valores por encima de USD 60 son escalamientos propuestos.

### 11.1 Por qué la cotización real daba USD 300–400
Con las tarifas de ejemplo: base de la camioneta **150** + 12 km × 1.10 (**13.2**) + 2 ayudantes × 90 (**180**) + pisos 0 = **343.2** × acceso normal 1.0; rango −10 % / +15 % redondeado a 10 → **300–400** (343.2×0.9 = 308.9 ↓ 300; 343.2×1.15 = 394.7 ↑ 400). Es decir, una base pensada para mudanzas completas, el kilometraje cobrado desde el km 0 y cada ayudante a 90 USD (aunque la base ya incluía uno).

### 11.2 Nueva estructura (datos en `database/seeds`, ✅ cargada en la BD desechable)
| Vehículo (código) | Base USD | Km incluidos | USD/km adicional | Ayudantes incluidos |
|---|---:|---:|---:|---:|
| Camioneta de caja 10 pies (`camioneta`) — menor capacidad | 60 | 15 | 1.25 | 1 |
| Camión de caja 15 pies (`camion-3-5`) | 90 | 15 | 1.75 | 2 |
| Camión rabón de caja 26 pies (`rabon`) | 135 | 15 | 2.25 | 3 |
| Semirremolque plataforma 40 pies (`camion-plataforma`) — mayor capacidad | 180 | 15 | 3.00 | 2 |

Se usan los cuatro vehículos reales del catálogo (sin vehículos ni fichas nuevas). **La base incluye** al conductor, los `ayudantes_base` del vehículo y los primeros 15 km. **Se cobra aparte**: km por encima de 15, **ayudantes por encima de los incluidos** (USD 20 cada uno, antes 90; nunca dos veces), pisos sin elevador (USD 5 por piso, antes 30) y el factor de acceso (restringido ×1.1, difícil ×1.25) sobre el total. El límite inferior del rango **no baja de la base del vehículo** (mínimo de USD 60 para el servicio básico). La elección del vehículo no cambió: el de menor capacidad que cumple volumen con margen (15 %), peso conservador y dimensiones; la cotización real ya usaba el menor (camioneta de 10 pies).

Cambios mínimos de código (sin migraciones ni rediseño): `services/calculo.py` (campos opcionales `km_incluidos` y `ayudantes_base_incluidos`, cobro de km y ayudantes adicionales, mínimo del rango; el desglose añade `km_adicionales` y `ayudantes_cobrados`) y `services/cotizaciones.py` (constante `KM_INCLUIDOS = 15` — no hay columna para guardarlo en BD y no se añaden migraciones; propuesta para P2: columna `km_incluidos` por vehículo). Los **materiales** comparten los vehículos nuevos y la regla de ayudantes, pero conservan sus propias tarifas (`costo_ayudante` 80, piso 20): quedan **fuera del alcance** del MVP de viaje privado y no se recalibraron.

### 11.3 Resultados (✅ `tests/test_tarifas_ai010b.py`, 14 pruebas, tarifas reales de las seeds)
| Escenario | Resultado |
|---|---|
| A. 12 km, acceso normal, vehículo menor | USD **60–70** (base 60, 0 km adicionales, 1 ayudante incluido) |
| B. 15 km | USD **60–70** |
| C. 20 km | USD **60–80** (60 + 5 km × 1.25 = 66.25) |
| D. Carga mediana (13.8 m³ con margen) | `camion-3-5`, USD **90–110** |
| E. Carga grande (34.5 m³ con margen) | `rabon`, USD **135–160** |
| F. Pieza de 2 personas + 3 pisos sin elevador | camioneta con 3 ayudantes: 60 + 2×20 + 3×5 = 115 → USD **100–140** |
| G. Acceso difícil | total 75 → USD **60–90** |
| H. Sin distancia | `manual_review`, **sin precio** |
| I. Precio definido por el negocio | se conserva (55–75 en la prueba) y el PDF lo dice |
| J. API = PDF = seguimiento | mismo rango en las tres salidas |

Ninguna cotización automática de las pruebas baja de USD 60 en su mínimo. El recorrido completo con Mock (inventario del Mock, 12 km, 2 ayudantes) pasó de USD 330–430 a **USD 70–100** (base 60 + 1 ayudante adicional × 20 = 80). Se actualizó `test_seguimiento_por_http_sin_datos_sensibles` (antes 370–480 con tarifas de ejemplo; ahora 80–120: 60 + 5 km × 1.25 + 1 ayudante × 20 + 2 pisos × 5 = 96.25 → 86.6 ↓ 80; 110.7 ↑ 120); ninguna otra prueba dependía de las tarifas ni se debilitó ninguna aserción.

### 11.4 Comandos para P1 (🧪 sobre la base de trabajo; no se ejecutaron aquí)
Las seeds se **cargan con «upsert» cada vez que arranca el backend**: actualizan vehículos y tarifas **sin borrar cotizaciones, casos ni PDFs existentes** (las cotizaciones ya completadas conservan su precio anterior).
```bash
# 1. Reiniciar SOLO el backend (aplica migraciones y recarga las seeds nuevas; el código se recarga solo con --reload)
docker compose restart backend
docker compose logs --tail 20 backend | grep -i seed          # → Seeds cargados … 'vehiculos': 4, 'tarifas': 2
# 2. Comprobar las tarifas cargadas
curl -s http://localhost:8000/api/vehiculos | python3 -c "import sys,json;[print(v['id'],v['tarifa_base'],v['tarifa_km']) for v in json.load(sys.stdin)]"
#    → camioneta 60 1.25 · camion-3-5 90 1.75 · rabon 135 2.25 · camion-plataforma 180 3.0
# 3. Crear una cotización NUEVA y comprobar precio y PDF: recorrido de §4.3 (o §9 para una existente en manual_review)
#    (ejecuta el bloque de §4.3 con API=http://localhost:8000/api y FOTO=/ruta/foto.jpg; al final deja COT con la cotización nueva)
export API=http://localhost:8000/api
# 4. Una cotización ya completada NO se recalcula sola; crea otra para ver los precios nuevos. Descargar su PDF:
curl -s -o /tmp/cotizacion-nueva.pdf -w "%{http_code} %{content_type}\n" $API/cotizaciones/$COT/pdf
```

## 12. Contratos para P3 (frontend)
1. Enviar el **inventario completo** a `/confirmar` (el que devolvió el backend), no solo lo editado.
2. **Conservar `categoria` y `contenido`** de cada objeto (vaciarlos se rechaza: 422 `confirmacion_degrada_datos`).
3. **Preservar pesos, dimensiones y procedencias** (`peso_unitario_kg`, `medidas_cm`, `origen_peso`, `origen_medidas`, `catalogo_id`): lo del catálogo no puede disfrazarse de dato del usuario ni al revés.
4. Enviar **`ids_eliminados`** con los objetos quitados a propósito (omitir sin listar → 422 `identificadores_invalidos`).
5. **Capturar `distancia_km`** (y pisos, elevadores, acceso) con `PUT /cotizaciones/{id}/traslado`; sin distancia → `manual_review`.
6. **Mostrar el `motivo` de `manual_review`** (no es un error; no hay precio).
7. **Nueva `Idempotency-Key` cuando cambie la solicitud** (otro inventario, tras un `PUT /traslado`, otra foto); **reutilizar la misma solo para repetir la misma operación** (reintento por red). La misma clave devuelve lo guardado aunque el estado haya cambiado.
8. Mostrar claramente **`simulado`** (cuerpo) y **`X-Simulado`** (cabecera) para que una demostración con Mock no se confunda con una real.
9. Usar **`error.codigo`** para los mensajes al cliente (§10.3), no `error.mensaje`.
10. `grupo_id` estable por área; `acciones_pendientes` del backend como fuente autoritativa; mostrar el nombre del objeto tal como lo devuelve el backend (ya canónico, §10.1).

## 13. Preparación de la demostración móvil (🧪: la ejecuta P1; no se abrió ningún túnel ni se expuso ningún servicio)

**Qué pasa hoy**: el enlace de seguimiento del PDF se arma con `PUBLIC_BASE_URL` (por defecto `http://localhost:8000`), que desde un teléfono no existe. `seguimiento_url`/`pdf_url` de la API son rutas relativas (`/api/seguimiento/<token>`, `/api/cotizaciones/<id>/pdf`) y el seguimiento apunta a la **API** (JSON), no a una página del frontend. El navegador del teléfono llama a la API con `VITE_API_BASE_URL`, que también debe ser pública, y el backend solo acepta los orígenes de `CORS_ORIGINS`.

| Variable | Servicio | Valor para la demostración |
|---|---|---|
| `PUBLIC_BASE_URL` | backend | URL HTTPS pública del **backend** (sin `/` final) |
| `CORS_ORIGINS` | backend | URL HTTPS pública del **frontend** (exacta: esquema + host, sin `/` final), puede ir con `http://localhost:5173` |
| `VITE_API_BASE_URL` | frontend | URL pública del backend + `/api` |
| `VITE_API_URL` | frontend | URL pública del backend |
| `__VITE_ADDITIONAL_SERVER_ALLOWED_HOSTS` | frontend (Vite ≥ 6.0.9) | `.trycloudflare.com` (si no, Vite responde «Blocked request. This host is not allowed») |

**Cámara y HTTPS**: el frontend usa `<input type="file" accept="image/*" capture="environment">`, que abre la cámara nativa del teléfono. Los navegadores móviles exigen un **contexto seguro (HTTPS)** para las funciones de cámara en línea (`getUserMedia`) y varios lo piden también para la captura; con `http://<IP de la red local>` puede fallar o no abrir la cámara. `https://….trycloudflare.com` cumple el requisito; `http://localhost` solo sirve en el mismo equipo.

```bash
# 0. Requisitos: cloudflared instalado (cloudflared --version). Los túneles NO se abren solos.
# 1. Terminal A: túnel del BACKEND → imprime https://AAAA.trycloudflare.com  (déjalo abierto)
cloudflared tunnel --url http://localhost:8000
# 2. Terminal B: túnel del FRONTEND → imprime https://BBBB.trycloudflare.com  (déjalo abierto)
cloudflared tunnel --url http://localhost:5173
# 3. Terminal C: con las dos URLs reales (no se guardan en ningún archivo versionado)
export BACK=https://AAAA.trycloudflare.com FRONT=https://BBBB.trycloudflare.com
mkdir -p .local-ai && cat > .local-ai/compose.tunel.yml <<'YML'
services:
  frontend:
    environment:
      __VITE_ADDITIONAL_SERVER_ALLOWED_HOSTS: .trycloudflare.com
YML
PUBLIC_BASE_URL=$BACK CORS_ORIGINS=$FRONT,http://localhost:5173 VITE_API_BASE_URL=$BACK/api VITE_API_URL=$BACK \
  docker compose -f docker-compose.yml -f .local-ai/compose.tunel.yml up -d --no-deps --force-recreate backend frontend
# (si ya usas .local-ai/compose.local.yml u otro override, añádelo con otro -f)
# 4. Comprobar desde el equipo y luego abrir $FRONT en el teléfono
curl -s $BACK/health ; echo
curl -s -o /dev/null -w "CORS preflight: %{http_code}\n" -X OPTIONS $BACK/api/cotizaciones -H "Origin: $FRONT" -H "Access-Control-Request-Method: POST"
# 5. Al terminar: Ctrl+C en A y B, y volver a la configuración local
unset BACK FRONT; rm -f .local-ai/compose.tunel.yml
docker compose up -d --no-deps --force-recreate backend frontend
```
**No exponer**: PostgreSQL (el compose solo lo publica en `127.0.0.1`), Adminer (perfil `tools`; no lo inicies), `.env`, la llave de OpenRouter ni `PANEL_TOKEN` (no los pases por la URL ni por `VITE_*`). Solo se publican los puertos 8000 y 5173. No fijes en el código una URL de `trycloudflare.com`: cambia en cada arranque. Las rutas del panel exigen `X-Panel-Token`; mientras el túnel esté abierto, quien tenga la URL podría llamar a la API, así que ciérralo al terminar. Nota: el backend corre con `--reload`; un cambio de `PUBLIC_BASE_URL` requiere recrear el contenedor (no basta con reiniciarlo sin las variables).

## 14. Estado de cierre del backend para el hackathon
| Elemento | Estado |
|---|---|
| Correcciones de AI-010.B (nombres de variantes, aviso del PDF, tarifas experimentales) | ✅ implementadas y probadas (Mock + PostgreSQL desechable) |
| Transición `manual_review` → `completed` tras corregir la distancia | ✅ comprobada; no requiere cambios |
| Mensajes técnicos | ✅ revisados; sin secretos; el frontend usa `error.codigo` |
| Recorrido real con OpenRouter hasta el PDF | 📎 hecho por P1 (cotización `COT-BQPXSQWT2SN9XSR3HG4KMJUBR9`, con las tarifas anteriores) |
| Validación visual con el frontend y con los precios nuevos | 🧪 pendiente (P1) |
| Demostración móvil (túneles, CORS, HTTPS) | 🧪 pendiente (P1) |
| Integración del frontend (§12) | 🧪 pendiente (P3) |
| Catálogo definitivo de P4 (más sinónimos) y su barrido | 🧪 pendiente de integrar (los 343 nombres/alias son los de las seeds actuales de P2) |
| Carga compartida, optimización de rutas, niveles 2 y 3 | ⏳ fuera del MVP |

### Cambios a comunicar
- **P2**: las seeds `vehiculos.json` y `tarifas.json` cambian (tarifas experimentales); el motor de cálculo recibió dos campos opcionales y el mínimo del rango (§11.2); `pdf.py` distingue el aviso; el desglose guardado añade `km_adicionales` y `ayudantes_cobrados`. Propuesta: columna `km_incluidos` por vehículo en una migración futura.
- **P3**: §12 completo; el nombre de los objetos ya llega canónico; el aviso del PDF depende del tipo de precio.
- **P4**: las tarifas del MVP son experimentales; cualquier cambio de seeds exige repetir el barrido y las pruebas.
