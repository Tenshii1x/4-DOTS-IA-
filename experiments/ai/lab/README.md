# Laboratorio del agente de IA (AI-003)

FastAPI independiente con página móvil: solo `MockProvider` + `FakeBackendTools`. Sin proveedores reales, sin
PostgreSQL, sin Docker. No modifica `backend/app/main.py` de P2.

**Seguridad** (middleware ASGI `GuardiaLab`, antes de que FastAPI lea el cuerpo):

1. Deshabilitado por defecto: todo da **404** salvo `/health`.
2. Habilitado exige `AI_LAB_TOKEN` (≥ 16 caracteres) o el servidor no arranca. Token solo en la cabecera
   `X-Lab-Token` (nunca en la URL), comparado con `secrets.compare_digest`. Sin token o incorrecto: **401**; tras
   10 intentos fallidos en un minuto: **429** (incluso con el token correcto, para frenar la fuerza bruta).
   Una petición no autenticada **no se lee ni se parsea**.
3. Públicas solo: `/` (la interfaz, para poder escribir el token), sus archivos `/static/lab.js` y `/static/lab.css`,
   `/health` y Swagger (`/docs`, `/openapi.json`). Todo lo demás exige token (`/config`, `/analizar`, `/analizar-simulado`).
4. Límites del cuerpo (**413**): `Content-Length` declarado mayor que el límite se rechaza sin leer nada; además se
   cuentan los bytes realmente recibidos (sin `Content-Length`, falso, o `Transfer-Encoding: chunked`) y la lectura se
   corta al superarlo. Multipart: 1 archivo y 8 campos como máximo; foto ≤ `AI_MAX_IMAGE_MB`.
5. Las fotos se validan por contenido, se analizan en memoria y **no se guardan**; los archivos temporales se cierran
   siempre. Escucha solo en `127.0.0.1`. El túnel lo inicias tú; este código nunca lo lanza.

| Variable | Defecto | Significado |
|---|---|---|
| `AI_LAB_ENABLED` | `false` | Habilita el laboratorio |
| `AI_LAB_TOKEN` | — | Obligatorio si está habilitado (≥ 16 caracteres) |
| `AI_MAX_IMAGE_MB` | `10` | Tamaño máximo de **una fotografía** |
| `AI_MAX_BODY_MB` | foto + 1 | Tamaño máximo del **cuerpo HTTP completo** de `/analizar` (debe ser mayor que la foto; 1 MB cubre la sobrecarga multipart). Las rutas JSON admiten 64 KB |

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

## Prueba en el navegador del PC

1. Abre http://127.0.0.1:7860/, pega el token y pulsa **Conectar**.
2. **Elegir de la galería** → una foto JPEG/PNG/WebP → **Analizar (simulado)**.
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

Las pruebas del laboratorio **no usan `TestClient`** (que arranca un hilo con su propio bucle de eventos): usan
`lab/tests/asgi_client.py`, que alimenta la aplicación ASGI directamente, sin hilos ni red, y registra cuántos bytes
leyó la aplicación para demostrar el rechazo temprano. Si alguna prueba se colgara, `faulthandler_timeout = 60`
vuelca la traza de los hilos a los 60 s; usa siempre un `timeout` externo.
