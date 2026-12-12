# INT-004 — Integración funcional del frontend y preparación de la demostración móvil

Rama: `feature/integracion-mvp` (base `331b3ec`). No se tocó `feature/frontend`. **Solo frontend**: backend, agente, catálogo, tarifas, motor de cálculo, PDF, migraciones y archivos de P4 quedan intactos. El diseño, los componentes y las clases CSS de P3 se conservan; cambió la lógica de integración.

Leyenda: ✅ comprobado aquí · 🧪 lo ejecuta P1 (teléfono, cámara, OpenRouter real, túneles) · 📎 evidencia aportada por P1.

## 1. Defectos, causas y correcciones

| # | Defecto | Causa (comprobada) | Corrección |
|---|---|---|---|
| 1 | `422 confirmacion_degrada_datos` (campo `categoria`, `valor_actual: otros`) | `api.updateInventory` reconstruía cada objeto desde un modelo reducido de presentación (`InventoryItem`): omitía `categoria`, enviaba `contenido: null`, fijaba `origen_*` por su cuenta, nunca enviaba `ids_eliminados` y reemplazaba `id` por `null` si no empezaba por `obj-` | El inventario del backend se conserva **completo** (`ServerObject`, `GET /estado`). `buildConfirmPayload` envía cada objeto tal cual, solo cambia `cantidad`; las líneas nuevas van sin `id`; `ids_eliminados` lista únicamente lo quitado a propósito. Protecciones COR-015 intactas (prueba: omitir un objeto sin listarlo sigue dando 422) |
| 2 | «Falta la distancia del traslado» sin forma de corregirla | El formulario solo pedía origen y destino | Formulario de traslado (distancia, pisos, elevadores, acceso) en el paso 1, en la confirmación y en la pantalla de revisión; `PUT /traslado` y reconfirmación con clave nueva. La distancia vacía es `null` (nunca se inventa una) |
| 3 | Dos fotos de un área en grupos distintos (`sala-area-1-1`, `sala-area-1-2`) | `grupo_id` = `zona-id-índice de foto` | `grupo_id` = identificador estable del área (no cambia aunque se renombre). Límite 2 por área / 6 por cotización en el cliente (y lo hace cumplir el backend) |
| 4 | Aclaraciones reconstruidas desde indicadores del inventario | `analysisInventory` derivaba `needsClarification` y un único `actionId` por objeto | `acciones_pendientes` del backend es la fuente: se conservan `id`, grupo, objeto, tipo, pregunta, métodos y `bloquea_cotizacion`; varias acciones por objeto; cola (bloqueantes primero); métodos permitidos según la acción |
| 5 | «Detectamos 1 cajas cerradas» | Se mostraba `cantidad` de la primera línea marcada | `pendingBoxCount` suma las cantidades de los objetos con acción `confirmar_contenido`; singular/plural; la pregunta que se muestra es la del backend |
| 6 | Con «Cajas de libros» salía «Máximo 2 fotografías por grupo…» (`limite_de_fotos`, `evidencia.py:148`) | `submitMoreInfo` enviaba siempre `photos: extraPhotos`, y `submitClarification` hacía `if (data.photos.length) → /analizar`. `extraPhotos` solo se vaciaba en `reset()`: una foto de aclaración anterior se **reenviaba** al responder por texto, sin `accion_id`. (Causa comprobada por lectura del código; no se reprodujo la secuencia exacta de clics de P1) | Una descripción/peso/«no sé» siempre va a `POST /responder` con `{accion_id, metodo, …}`; solo el método `fotografia` usa `/analizar` (con `accion_id` y el `grupo_id` de la acción). El estado de respuesta se limpia tras cada operación. Cada foto lleva su estado `pending/done`: **las ya procesadas no se reenvían** |
| 7 | Sin aviso de Mock | No se leía `simulado` | `simulado` del **cuerpo** de `/analizar` (no depende de CORS), conservado durante todo el recorrido: «Modo demostración — Datos simulados». Sin el campo no se infiere que sea real y no hay datos locales de respaldo |
| 8 | Resultado con datos fijos (`?? 16 m³`, `US$` por defecto) | Valores por defecto en `mapQuote`/la tarjeta | Solo datos de `GET /cotizaciones/{id}` (precio, moneda, vehículo, ayudantes, peso, volumen, caso, PDF, seguimiento); sin cálculos en el frontend; etiquetado como estimación experimental y referencias del catálogo |
| 9 | PDF/seguimiento | Descarga por `fetch`+blob y sin enlace de seguimiento | `pdf_url` y `seguimiento_url` se resuelven contra el origen del backend (`resolveBackendUrl`: sin duplicar `/api`, `localhost` → origen público); enlaces `<a>` (funcionan en Android) |
| 10 | Mensajes técnicos al cliente | Se mostraba `error.mensaje` | `friendlyError(error.codigo)` (AI-010 §10.3 + los códigos de límites, formato, imagen repetida…); nunca muestra variables, llaves, tokens ni «Activity» |
| 11 | Dobles envíos / claves | `stableAction` por clave de texto | Una operación a la vez (`guarded`), botones deshabilitados, `createKeyring`: la misma clave solo para repetir **la misma** operación con resultado desconocido (huella con `version` + inventario); clave nueva tras `PUT /traslado`, otro inventario, otra foto u otra respuesta; sin reintentos automáticos |
| 12 | Materiales como si fuera un servicio válido | Se listaba como opción normal | Opción deshabilitada: «(fuera del alcance de la demo)» |

### Hallazgos de la integración HTTP (importantes para la interfaz)
- **`confirmar_cantidad`** («la segunda foto repite objetos…») **no se responde con texto libre**: el backend no puede interpretarlo y deja `manual_review`. Se resuelve al confirmar el inventario (ajustando cantidades) o con «no lo sé». Se muestra como aviso («Revisa las cantidades») con la pregunta del backend y **no** como pregunta forzada.
- Las acciones **no bloqueantes** (p. ej. la variante «Mesa de comedor») se ofrecen como *recomendadas* y se pueden omitir, pero **sin ellas el cálculo queda en `manual_review`** («Faltan las medidas de: Mesa de comedor»). La pantalla de revisión incluye «Responder preguntas pendientes».
- El backend rechaza la **misma imagen** dos veces en un grupo (`foto_ya_analizada`, 409): mensaje propio.

## 2. Flujo de pantalla
1 Solicitud (+ traslado) → 2 Evidencia (áreas, cámara/galería) → 3 Análisis → 4 Inventario detectado (preguntas del backend) → 5/6 Responder (método permitido) → 7 Confirmar (cantidades, agregar/quitar, traslado) → 8 Resultado real **o** 9 Revisión (`manual_review`: motivo, traslado corregible, preguntas pendientes, reconfirmar). `manual_review` nunca se presenta como error ni con precio.

## 3. Archivos modificados (solo frontend + documentación)
| Archivo | Cambio |
|---|---|
| `frontend/src/agentModel.ts` (nuevo) | Lógica pura: lectura del contrato, borrador y payload de confirmación, cajas, acciones, traslado, fotos, claves, URLs, errores |
| `frontend/src/api.ts` | `GET /estado`, `PUT /traslado`, `/analizar` (`imagen`, `grupo_id`, `accion_id`), `/responder`, `/confirmar` y `getQuote` con el contrato real; errores con `codigo`; `ApiError` sin parámetros de propiedad y `setApiBaseUrl` (solo para probar en Node) |
| `frontend/src/App.tsx` | Estado autoritativo, pasos 4–9, formulario de traslado, aviso de simulación, resultado real |
| `frontend/src/styles.css` | Solo clases nuevas (aviso de simulación, traslado, foto procesada; INT-004.A: controles con el estilo de P3; INT-004.B: peso y medidas faltantes) |
| `frontend/package.json` | Script `npm test` (ejecutor nativo de Node; **sin dependencias nuevas**, `package-lock.json` intacto) |
| `frontend/tests/agentModel.test.ts`, `frontend/tests/integracion_http.test.ts`, `frontend/tests/faltantes_http.test.ts`, `frontend/tests/fixtures/*` | Pruebas (fixture real del Mock; 4 imágenes JPEG sintéticas) |
| `frontend/API_INTEGRATION.md`, `docs/ai/CHANGELOG.md`, este documento | Documentación |

## 4. Contratos respetados
`Traslado` (`distancia_km` nullable, pisos, elevadores, `acceso` ∈ `normal|restringido|dificil`), `ObjetoInventario` (todos los campos, `extra="forbid"`), `ConfirmacionInventario` (`ids_eliminados`, `confirmado: true`), `RespuestaAccion` (`accion_id`, `metodo`, `descripcion`, `peso_unitario_kg` **por unidad**), `AnalisisFoto.simulado`, `EstadoCotizacion` (`acciones_pendientes`, `grupos[].intentos_restantes`), `Idempotency-Key` + `X-Client-Action-ID`, formatos JPEG/PNG/WebP. Tarifas (60/90/135/180, 15 km, +20 ayudante, +5 piso sin elevador): **no se tocaron ni se replican**; solo se muestra lo que devuelve la API.

## 5. Pruebas y resultados
| Prueba | Qué es | Resultado |
|---|---|---|
| `npm run build` (`tsc -b` + Vite) | Compilación (desde una copia con las dependencias del `package-lock.json`: `frontend/node_modules` del repo es de `root`, punto de montaje de Docker) | ✅ sin errores; el build no incrusta URLs de túnel y respeta `VITE_API_BASE_URL` |
| `npm test` (sin `INT004_API`) | Pruebas de lógica (cierre INT-004.C) | ✅ 30 aprobadas, 3 omitidas (HTTP), 0 fallos |
| `INT004_API=… npm test` | + recorrido HTTP con el **mismo `api.ts`**, backend Mock y PostgreSQL desechable | ✅ 48 aprobadas, 0 fallos (cierre INT-004.C) |
| Backend (1803) | No se tocó el backend: no se repitió | — |
| Navegador / Android / cámara | **No hay navegador automatizado en este entorno**; lo validó P1 a mano (ver §8) | ver §8 |

**Escenarios** — A cotización completa ✅ (HTTP: precio 70–100 USD, Camioneta de caja 10 pies, 2 ayudantes, caso, PDF `%PDF`, seguimiento 200) · B cajas (5 cajas; «Cajas de libros» por `/responder`, 5 conservadas, contenido y peso de catálogo) ✅ · C dos fotos del mismo grupo sin duplicados ✅ · D tercera foto bloqueada, texto sin consumir fotos ✅ · E conservación, `ids_eliminados` y 422 intactos ✅ · F distancia faltante → motivo → PUT → clave nueva ✅ · G revisión legítima sin precio/vehículo/PDF ✅ · H Mock identificado ✅ (lógica + cuerpo HTTP) · I resultado y URLs ✅ · **J móvil 🧪 sin declarar aprobado**. Los componentes React (pantallas) se verificaron por compilación y por la lógica que consumen, **no** con un navegador.

## 6. Limitaciones y observaciones
- 🧪 Cámara real, HTTPS y descarga del PDF en Android: los hace P1. Si la cámara entrega HEIC se muestra una instrucción (no se convierte; sin dependencias).
- El seguimiento sigue siendo JSON de la API (sin página visual). La URL pública del PDF/seguimiento incrustada en el PDF depende de `PUBLIC_BASE_URL` del backend.
- Con el Mock, una segunda foto del mismo grupo genera el aviso `confirmar_cantidad`; con OpenRouter real depende del modelo.
- Cambiar el tipo de servicio tras crear la cotización crea otra (los estados de las fotos vuelven a «pendiente»).
- Fuera de alcance (no se hizo): rediseño, página de seguimiento, reanudar una cotización tras recargar la página.

## 7. Comandos para la validación independiente de P1
```bash
cd ~/proyectos/4dotsIA && git status --short && git log --oneline -1
# 1) Compilación y pruebas de lógica (necesita node_modules; si el de Docker es de root, usa una copia):
mkdir -p /tmp/fe-int004 && cp -r frontend/{package.json,package-lock.json,tsconfig*.json,vite.config.ts,index.html,src,tests} /tmp/fe-int004/ && cd /tmp/fe-int004 && npm ci && npm run build && npm test
# 2) Recorrido HTTP contra un backend de PRUEBAS (Mock, base desechable; no tu base de trabajo ni los túneles):
#    levanta uvicorn con DATABASE_URL de una base nueva, AI_PROVIDER=mock, AI_LAB_REAL_ENABLED=false, AI_USAGE_LOG=/tmp/usage_prueba.jsonl, puerto libre (p. ej. 58004)
INT004_API=http://127.0.0.1:58004/api npm test        # esperado: tests 41, pass 41
```
**Actualizar solo el frontend en Docker** (no toca backend ni PostgreSQL; el código está montado como volumen y Vite recarga solo, así que normalmente basta refrescar el navegador):
```bash
cd ~/proyectos/4dotsIA
docker compose -f docker-compose.yml -f .local-ai/compose.local.yml -f .local-ai/compose.tunel.yml up -d --no-deps --force-recreate frontend
docker compose logs --tail 20 frontend      # debe decir "ready" y no "Blocked request"
```
(Los túneles de `cloudflared` son procesos aparte: no se reinician. Si `package.json` cambió, el arranque ejecuta `npm install`.)

**Validar desde Android** (backend y frontend en Mock): abre la URL HTTPS del frontend → servicio Mudanza, origen/destino, distancia 12 → «Tomar foto» (cámara) y una segunda foto **distinta** de la misma área → Analizar → debe verse «Modo demostración — Datos simulados» y «Detectamos 5 cajas cerradas» → «Cajas de libros» → confirmar cantidades → resultado con precio, vehículo, ayudantes, caso → «Abrir o descargar PDF» y «Ver estado del caso». Prueba también: sin distancia → pantalla de revisión con el motivo → corregir → reconfirmar. **No** habilites OpenRouter en el entorno público.

**Volver al entorno local**: `unset` de las variables del túnel y `docker compose up -d --no-deps --force-recreate backend frontend` sin `-f .local-ai/compose.tunel.yml` (AI-010 §13, paso 5); cierra los túneles con Ctrl+C.

## 8. Ajustes posteriores y validación física de P1

**Ajustes (frontend, sin tocar backend, agente, tarifas ni catálogo)**
- **INT-004.A:** los controles nuevos (distancia, pisos, tipo de acceso, elevadores, bloque desplegable, selector de artículo) usan el estilo de P3. Solo CSS.
- **INT-004.B:** si un objeto queda sin peso ni medidas y sin pregunta pendiente (p. ej. la mesa respondida «desconocido»), el bloque «Faltan datos» deja escribirlos y se reenvían al reconfirmar con origen `usuario`. COR-015 intacto; no se inventa nada.
- **INT-004.C:** `/responder` con `descripcion` solo identifica variantes del catálogo (límite del contrato/agente: «180 x 90 x 76 cm» se descarta; «de 6 personas» sí resuelve). `parseMeasureText` (determinista, sin IA) interpreta solo expresiones inequívocas y las precarga en el formulario para que la persona las confirme (origen `usuario`). Texto ambiguo o sin unidad no se interpreta.

**Pruebas automatizadas** (las ejecuta Claude en un entorno propio, con Mock y base desechable): `npm run build` ✅; `npm test` 30 aprobadas + 3 omitidas (HTTP); `INT004_API=… npm test` 48 aprobadas. Son pruebas de lógica y de API: **no** son pruebas de la interfaz en un navegador.

**Validaciones ejecutadas manualmente por P1** (no automatizadas)
- ✅ Cotización completa desde Android con Mock (331 kg, 3,6658 m³, camioneta de 10 pies, 2 ayudantes, USD 70–100, casos generados).
- ✅ Recuperación manual de peso y dimensiones desde Android (INT-004.B).
- ✅ Cotización completa desde escritorio con OpenRouter real.
- ✅ PDF generado con las nuevas tarifas.
- ✅ Consumo real de IA visible en el panel administrativo.
- ⏳ **Pendiente:** validación móvil con OpenRouter real (error 429 al crear el nuevo túnel protegido).
- ⏳ **Sin evidencia de P1:** la interpretación de medidas por texto libre (INT-004.C) desde Android.

**Sugerencias posteriores al hackathon** (no implementadas)
- Para P3: mejorar la pantalla posterior a «Solicitar servicio»; página visual de seguimiento; mejoras de las gráficas del panel administrativo; desglose de consumo por proveedor y modelo; estadísticas de tiempos y costos promedio.
- Para el agente/backend: aceptar medidas y peso en la aclaración por texto (hoy solo se identifican variantes).
