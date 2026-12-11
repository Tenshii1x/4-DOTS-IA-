# Laboratorio del agente de IA (AI-003 / AI-004)

FastAPI independiente con página móvil. **Mock por defecto** (`MockProvider` + `FakeBackendTools`); el análisis real
con OpenRouter existe pero está **deshabilitado** hasta que lo habilites tú (sección «Análisis real»). Sin PostgreSQL,
sin Docker. No modifica `backend/app/main.py` de P2.

**Seguridad** (middleware ASGI `GuardiaLab`, antes de que FastAPI lea el cuerpo):

1. Deshabilitado por defecto: todo da **404** salvo `/health`.
2. Habilitado exige `AI_LAB_TOKEN` (≥ 16 caracteres) o el servidor no arranca. Token solo en la cabecera
   `X-Lab-Token` (nunca en la URL), comparado con `secrets.compare_digest`. Sin token o incorrecto: **401**; tras
   10 intentos fallidos en un minuto (global, no por IP): **429** (incluso con el token correcto, para frenar la fuerza bruta).
   Una petición no autenticada **no se lee ni se parsea**.
3. Públicas solo: `/` (la interfaz, para poder escribir el token), sus archivos `/static/lab.js` y `/static/lab.css`,
   `/health` y Swagger (`/docs`, `/openapi.json`). Todo lo demás exige token (`/config`, `/analizar`, `/analizar-simulado`).
4. Límites del cuerpo (**413**): `Content-Length` declarado mayor que el límite se rechaza sin leer nada; además se
   cuentan los bytes realmente recibidos (sin `Content-Length`, falso, o `Transfer-Encoding: chunked`) y la lectura se
   corta al superarlo. Multipart: 1 archivo y 12 campos como máximo; foto ≤ `AI_MAX_IMAGE_MB`. El cuerpo debe
   recibirse completo en `AI_UPLOAD_TIMEOUT_S` (**408**) y las solicitudes autenticadas están limitadas a 60/min (**429**).
5. Las fotos se validan por contenido y se decodifican con Pillow, se analizan en memoria y **no se guardan**; los archivos temporales se cierran
   siempre. Escucha solo en `127.0.0.1`. El túnel lo inicias tú; este código nunca lo lanza.

| Variable | Defecto | Significado |
|---|---|---|
| `AI_LAB_ENABLED` | `false` | Habilita el laboratorio |
| `AI_LAB_TOKEN` | — | Obligatorio si está habilitado (≥ 16 caracteres) |
| `AI_MAX_IMAGE_MB` | `10` | Tamaño máximo de **una fotografía** |
| `AI_MAX_BODY_MB` | foto + 1 | Tamaño máximo del **cuerpo HTTP completo** de `/analizar` (debe ser mayor que la foto; 1 MB cubre la sobrecarga multipart). Las rutas JSON admiten 64 KB |

## Análisis real con OpenRouter (AI-004)

**Todo lo de esta sección es opcional y consume API. Nada se ejecuta solo**: ni al arrancar, ni al abrir la página, ni
al cambiar de modelo o de foto. Cada análisis real exige pulsar el botón rojo «Analizar con IA REAL», aceptar un aviso
del navegador y, en la API, enviar `confirmar_real=true`.

| Variable | Defecto | Significado |
|---|---|---|
| `OPENROUTER_API_KEY` | — | Tu clave. **Solo en el entorno del servidor**: nunca en un archivo versionado, ni en la URL, ni en el navegador |
| `AI_LAB_REAL_ENABLED` | `false` | Interruptor del modo real (sin él, 403) |
| `AI_ALLOWED_MODELS` | Qwen y Gemini | Lista cerrada de modelos aceptables |
| `AI_PRIMARY_MODEL` / `AI_REVIEW_MODEL` | `google/gemini-3.5-flash-lite` / `qwen/qwen3.8-flash` | Roles (solo etiquetas en la interfaz; el modelo se elige a mano) |
| `AI_REASONING_EFFORTS` | Gemini `minimal`, Qwen `low` | `modelo=esfuerzo,…` (`none`, `minimal`, `low`, `medium`, `high`, `omitir`). Prueba experimental de Qwen: `AI_REASONING_EFFORTS=qwen/qwen3.8-flash=none` (si el endpoint no lo admite, error controlado; no insistas) |
| `AI_APP_TITLE` / `AI_APP_URL` | `Cotiza Carga AI Lab` / vacía | Atribución en OpenRouter (`X-Title`, `HTTP-Referer` opcional) |
| `AI_IMAGE_MAX_SIDE` / `AI_IMAGE_JPEG_QUALITY` | `1600` / `85` | Procesamiento de la foto |
| `AI_MAX_OUTPUT_TOKENS` / `AI_REQUEST_TIMEOUT_S` / `AI_UPLOAD_TIMEOUT_S` | `4000` / `60` / `60` | Tokens de salida y plazos |
| `AI_MAX_RETRIES` / `AI_MAX_CALLS_PER_QUOTE` | `1` / `6` | Reintentos técnicos y llamadas por cotización (los reintentos cuentan) |
| `AI_MAX_CONCURRENT_REQUESTS` / `AI_MAX_REQUESTS_PER_MINUTE` | `2` / `6` | Concurrencia y análisis reales por minuto |

El detalle completo de cada variable (rangos y efecto) está en `docs/ai/DEPENDENCIES.md`.

### Configurar la API Key de forma segura

```bash
# 1. Pega la clave SIN que quede en el historial de la terminal ni en un archivo del repositorio:
read -rs -p "OPENROUTER_API_KEY: " OPENROUTER_API_KEY && export OPENROUTER_API_KEY; echo
# 2. (opcional) recomendable: en openrouter.ai crea una clave NUEVA solo para esta prueba y fija un límite de crédito.
```

- La clave vive solo en esa terminal. No la escribas en `.env.example` (compartido con P2), en scripts ni en el chat.
- Si se filtra, revócala en OpenRouter. `.local-ai/` está ignorado por Git y ahí van el registro y las fotos de prueba.

### Primera prueba real (solo con tu autorización; una única llamada)

1. Configura la clave (arriba) y habilita el modo real:
   ```bash
   export AI_LAB_ENABLED=true AI_LAB_REAL_ENABLED=true
   export AI_LAB_TOKEN="$(backend/.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(24))')"
   export AI_MAX_CALLS_PER_QUOTE=2        # tope de seguridad para esta primera prueba
   ```
2. Inicia el laboratorio (comando de la sección siguiente; **sin túnel** para esta primera prueba).
3. Abre http://127.0.0.1:7860/, pega el token, **Conectar**. El selector aparece en **Mock**; los modelos reales salen
   habilitados solo si el servidor tiene la clave y `AI_LAB_REAL_ENABLED=true`.
4. Elige una foto de referencia (`.local-ai/images/`, no versionada). Cambiar foto o modelo no llama a nada.
5. Elige `google/gemini-3.5-flash-lite · primario (REAL)` (o Qwen), deja la cotización `COT-LAB-001` y pulsa
   **Analizar con IA REAL**; acepta el aviso. **Una sola llamada.**
6. Revisa: objetos y cantidades, calidad, incertidumbres, **proveedor de inferencia** y **modelo efectivo**, tokens,
   costo reportado, latencia, JSON completo. Comprueba que las cajas cerradas no tienen contenido inventado y que
   no hay pesos ni precios.
7. Verifica el registro (por intento hay DOS líneas: la `reserva`, escrita antes de llamar, y el `resultado`; comparten
   `intento_id`; no contienen imágenes, prompts ni claves):
   ```bash
   tail -n 2 .local-ai/logs/usage.jsonl | python3 -m json.tool --json-lines
   ```
8. Contrasta `costo_reportado_usd` y los tokens con **OpenRouter → Activity** (busca el `generation_id`). Si difieren
   o falta el costo, anótalo antes de seguir: AI-005 depende de ello.
9. Detén el servidor con Ctrl+C y, si quieres, `unset OPENROUTER_API_KEY`.

Si falla: 401 → clave incorrecta; 402/429 → créditos o límite; `proveedor_solicitud_invalida` (502) → ningún endpoint
admitió todos los parámetros (`require_parameters`); `proveedor_timeout` (504) → **pudo haber consumo**: mira Activity
antes de repetir. Cada intento, también el fallido, queda en `usage.jsonl`.

**`proveedor_registro_no_confiable` (503):** el libro de consumo no se pudo escribir/sincronizar, está corrupto o es incoherente (p. ej. un resultado sin su reserva, reservas repetidas o datos contradictorios; el laboratorio no lo repara). Si ocurre
*antes* de llamar, no hubo llamada ni costo. Si el mensaje dice que la llamada se realizó pero no quedó registrada, mira
OpenRouter Activity. En ambos casos el laboratorio **no hace más llamadas reales hasta reiniciarlo**. Revisa
`.local-ai/logs/usage.jsonl` (permisos 0600, disco libre, líneas ilegibles); si hay una línea corrupta, muévela a una copia
aparte con cuidado de no perder reservas (cada reserva cuenta como una llamada) y reinicia. Una reserva sin `resultado` es una
llamada «pendiente/desconocida»: cuenta para el límite y **nunca se reenvía sola**.

### Comparar Gemini y Qwen (procedimiento, después de la primera prueba)

Misma fotografía, mismo prompt (`vision-v3`) y mismo esquema; cada modelo con **una acción explícita**:

1. Sube la foto y analízala con Qwen (rol «comparación experimental»); sin cambiar de foto, cambia el selector a
   Gemini y vuelve a pulsar. Aparece la tabla **Comparación** con modelo solicitado/efectivo, proveedor de inferencia,
   calidad, objetos y cantidades, incertidumbres, tokens, costo y latencia, y el JSON de cada uno.
2. Repite con 3–5 fotos distintas (sala, cajas cerradas, objeto tapado, foto borrosa). Anota por foto: objetos
   omitidos o inventados, conteos, si respetó las cajas cerradas, si marcó la foto borrosa como `repetir`.
3. Compara costo y latencia desde `usage.jsonl` (`rol=comparacion`). Los resultados quedan solo en la pestaña; al
   cambiar de foto se descartan.
4. Conclusión → alimenta la decisión de modelo principal/revisión. No se suman inventarios de modelos distintos.

### Reconocimiento y conteo (AI-006) y comparación manual con fotos de P4
El laboratorio muestra, además, el **tipo de cada duda** (y si viene del modelo o de una regla local) y los **no contados** (estructurales, reflejos, partes de mueble, contenido de caja). Los escenarios Mock `reco_variantes`, `reco_oficina` y `reco_cajas` son **ficticios** (prueban reglas, no miden modelos).

```bash
# 1) Extraer fotos y referencias de P4 a .local-ai/ (sin checkout; no entra al repo; sin red ni proveedor)
python3 experiments/ai/evaluacion/preparar_p4.py          # --solo-listar para ver qué haría
# 2) Con el laboratorio iniciado (proveedor real: requiere tu confirmación explícita), sube
#    .local-ai/images/p4/c3/sala-cajas-01/c3-sala-cajas-01-i1-f01.jpg con Gemini y luego con Qwen.
#    Copia el «JSON completo» de cada uno a un archivo, p. ej. .local-ai/evaluacion/p4/r_gemini.json y r_qwen.json
# 3) Comparar contra la referencia (la procedencia se deduce del `meta` del JSON; --origen es opcional y, si contradice el meta, el script falla)
python3 experiments/ai/evaluacion/evaluar.py --referencia .local-ai/evaluacion/p4/c3_sala-cajas-01_i1.json --resultado .local-ai/evaluacion/p4/r_gemini.json --origen real
python3 experiments/ai/evaluacion/evaluar.py --referencia .local-ai/evaluacion/p4/c3_sala-cajas-01_i1.json --resultado .local-ai/evaluacion/p4/r_qwen.json --origen real
```
La procedencia (simulado/real/desconocido) sale de los metadatos del JSON, que son locales: sirven para evitar errores, no certifican autenticidad. Las referencias de P4 son **ilustrativas**: la salida es una comparación (identificados/omitidos/adicionales, cantidades), **sin precisión ni recall**. Para obtener métricas, una persona debe revisar la foto y editar la referencia (`nivel: "verificada"`, `verificada_por`, `fecha_verificacion`). Las fotos (Pexels License) y sus autores constan en `.local-ai/evaluacion/p4/manifiesto.json`.

## Preparar el entorno (una vez, desde la raíz del repositorio)

```bash
python3.12 -m venv backend/.venv            # si no existe
backend/.venv/bin/pip install -r backend/requirements-ai-dev.txt
```

## Iniciar el laboratorio (puerto 7860)

```bash
export AI_LAB_ENABLED=true
export AI_LAB_TOKEN="$(backend/.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(24))')"
echo "Token del laboratorio: $AI_LAB_TOKEN"        # cópialo; solo vive en esta terminal

PYTHONPATH=backend backend/.venv/bin/python -m uvicorn server:app \
  --app-dir experiments/ai/lab --host 127.0.0.1 --port 7860
```

- Página: http://127.0.0.1:7860/ · Swagger: http://127.0.0.1:7860/docs (botón **Authorize** → pega el token)
- Variables opcionales: `AI_MAX_IMAGE_MB` y `AI_MAX_BODY_MB` (tabla de arriba).
- Recomendado ante un túnel: añade `--no-proxy-headers --limit-concurrency 20 --timeout-keep-alive 5` a uvicorn (el
  laboratorio no usa IP ni `X-Forwarded-*`; esas opciones acotan conexiones lentas o abiertas).

## Prueba en el navegador del PC

1. Abre http://127.0.0.1:7860/, pega el token y pulsa **Conectar**.
2. **Elegir de la galería** → una foto JPEG/PNG/WebP (debe ser una imagen decodificable de verdad) → **Analizar (simulado)**.
   Verás también **Procesamiento de la imagen**: dimensiones y tamaño antes/después, EXIF corregido y metadatos eliminados.
3. Debes ver la insignia amarilla **SIMULADO**, el resumen (estado `awaiting_information`, 8 objetos), la tabla
   (sofá, mesa, televisor y 5 cajas con peso `desconocido (null)`), la pregunta pendiente sobre las cajas y el consumo en cero.
4. Cambia **Escenario Mock** a `error_cuota` y vuelve a enviar: aparece un error 429 «[resultado simulado]».
5. Con una captura de pantalla renombrada `.jpg` que no sea imagen real, o un `.txt` renombrado: 422 (se verifica el contenido).

## Prueba desde el teléfono con un túnel público (manual)

El túnel lo inicias tú, en **otra** terminal y con el laboratorio ya iniciado y su token configurado. Este código
nunca lo lanza. Mientras el túnel esté activo la URL es pública: sin el token nadie puede usar el laboratorio, pero
**no compartas la URL junto con el token**. La URL cambia en cada ejecución y no debe guardarse en el repositorio.

### Opción A — Cloudflare Quick Tunnel

```bash
cloudflared tunnel --url http://localhost:7860
```

Imprime una URL `https://….trycloudflare.com`. Los Quick Tunnels pueden fallar al crearse con un error 429 de
aprovisionamiento (límite de uso del servicio de Cloudflare, ajeno al laboratorio); si ocurre, usa la opción B.

### Opción B — ngrok (alternativa probada)

Requisito: ngrok instalado y autenticado en tu máquina (el authtoken de ngrok se configura una sola vez con la
herramienta y **no** se guarda ni se comparte en este repositorio).

```bash
ngrok http http://127.0.0.1:7860 --inspect=false
```

- `--inspect=false` desactiva el panel local de inspección de ngrok, que mostraría las cabeceras de las peticiones
  (incluido `X-Lab-Token`).
- ngrok imprime una URL `https://….ngrok-free.app` (o similar). Es pública mientras el túnel esté activo.
- **Advertencia inicial del plan gratuito:** la primera vez que el navegador del teléfono abre la URL, ngrok muestra
  una página de aviso. Pulsa **Visit Site** para continuar; es una pantalla de ngrok, no del laboratorio.

### Pasos básicos de la prueba móvil (con cualquiera de las dos opciones)

1. Inicia el laboratorio con `AI_LAB_ENABLED=true` y `AI_LAB_TOKEN` (sección «Iniciar el laboratorio»). El token es
   **obligatorio**: sin él el laboratorio no arranca, y con un token incorrecto responde 401.
2. En otra terminal, inicia el túnel (opción A o B).
3. Abre en el teléfono la URL que imprime el túnel (en ngrok, pulsa **Visit Site** si aparece el aviso).
4. Pega el token en la página y pulsa **Conectar**.
5. Pulsa **📷 Tomar foto**, toma una fotografía y comprueba la vista previa.
6. Pulsa **Analizar (simulado)**: debe verse la insignia **SIMULADO**, el inventario simulado (8 objetos, 5 cajas con
   peso `desconocido (null)`) y la pregunta pendiente sobre las cajas.
7. Cambia **Toma** a «2.ª toma» y repite: la acción de contenido ya no ofrece el método `fotografia`.
8. Elige el escenario `error_cuota` y envía: debe mostrarse el error 429 marcado como resultado simulado.
9. **Al terminar, detén el túnel con `Ctrl+C`** en su terminal y después detén el servidor del laboratorio.

### Resultado de las pruebas manuales

Validadas por el responsable de P1: en el PC y en un teléfono, acceso por túnel público, token aceptado, botón
«Tomar foto», vista previa, envío al servidor, resultado Mock con el inventario simulado, segunda toma y error de
cuota 429 simulado. Se usó **ngrok** porque Cloudflare Quick Tunnel devolvió un error 429 de aprovisionamiento.

## Consumo IA (AI-005)

Tras conectar, la sección **Consumo IA** lee `usage.jsonl` (solo lectura; no llama a ningún proveedor): acumulado, intentos y
análisis, tokens, costo conocido y consumos desconocidos, latencia promedio y p95, comparación por modelo (Gemini vs Qwen) y
por periodo (día/semana/mes UTC, con intervalo «desde/hasta»). **Exportar CSV** descarga solo agregados. La **proyección
hipotética** (cotizaciones, fotos por cotización, modelo principal, % revisado con otro modelo) usa los costos medios observados,
muestra el tamaño de la muestra y **no proyecta** con menos de 5 análisis (advierte con menos de 30). Fórmulas y reglas:
`docs/ai/ARCHITECTURE.md` §13.6.

```bash
T="$AI_LAB_TOKEN"
curl -s -H "X-Lab-Token: $T" "http://127.0.0.1:7860/consumo/estadisticas?periodo=semana&desde=2026-12-01"
curl -s -H "X-Lab-Token: $T" "http://127.0.0.1:7860/consumo/proyeccion?cotizaciones=100&fotos_por_cotizacion=3&modelo=google/gemini-3.5-flash-lite&revision_pct=20&modelo_revision=qwen/qwen3.8-flash"
curl -s -H "X-Lab-Token: $T" -o consumo.csv "http://127.0.0.1:7860/consumo/estadisticas.csv?periodo=mes"
```

## Pruebas manuales con curl

```bash
T="$AI_LAB_TOKEN"
curl -s http://127.0.0.1:7860/health
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:7860/config                      # 401 sin token
curl -s -H "X-Lab-Token: $T" http://127.0.0.1:7860/config

# Foto (multipart); cambia mi_foto.jpg por una imagen real
curl -s -X POST http://127.0.0.1:7860/analizar -H "X-Lab-Token: $T" \
  -F cotizacion_id=COT-001 -F grupo_id=sala-01 -F intento=1 -F imagen=@mi_foto.jpg

# Segunda toma y errores simulados
curl -s -X POST http://127.0.0.1:7860/analizar -H "X-Lab-Token: $T" \
  -F cotizacion_id=COT-001 -F grupo_id=sala-01 -F intento=2 -F imagen=@mi_foto.jpg
curl -si -X POST http://127.0.0.1:7860/analizar -H "X-Lab-Token: $T" \
  -F cotizacion_id=COT-001 -F grupo_id=sala-01 -F escenario=error_cuota -F imagen=@mi_foto.jpg   # 429

# Archivo que no es imagen (422) y JSON sin imagen (AI-002)
echo hola > falsa.jpg
curl -s -X POST http://127.0.0.1:7860/analizar -H "X-Lab-Token: $T" -F cotizacion_id=COT-001 -F grupo_id=g -F imagen=@falsa.jpg
curl -s -X POST http://127.0.0.1:7860/analizar-simulado -H "X-Lab-Token: $T" -H 'Content-Type: application/json' \
  -d '{"cotizacion_id":"COT-001","grupo_id":"sala-01"}'
```

## Pruebas automatizadas

```bash
timeout 120s backend/.venv/bin/python -m pytest -c experiments/ai/pytest.ini -v
```

**Las pruebas ignoran tu entorno:** `backend/app/ai_agents/tests/aislamiento_ai.py` borra todas las variables `AI_*` y `OPENROUTER_*` (también
las que exportaste para las pruebas reales), usa un registro de consumo temporal, prohíbe conexiones de red y no carga
`.env`. Puedes ejecutarlas en la misma terminal donde tienes la clave real exportada; no la usan (aun así, `unset
OPENROUTER_API_KEY` al terminar sigue siendo buena práctica).

Las pruebas del laboratorio **no usan `TestClient`** (que arranca un hilo con su propio bucle de eventos): usan
`lab/tests/asgi_client.py`, que alimenta la aplicación ASGI directamente, sin hilos ni red, y registra cuántos bytes
leyó la aplicación para demostrar el rechazo temprano. Si alguna prueba se colgara, `faulthandler_timeout = 60`
vuelca la traza de los hilos a los 60 s; usa siempre un `timeout` externo.
