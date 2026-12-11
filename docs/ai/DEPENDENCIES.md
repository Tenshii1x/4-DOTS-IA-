# Dependencias del agente de IA

> **No se modifica `backend/requirements.txt` (P2).** El módulo de IA tiene sus propios archivos; el Dockerfile de P2 ya instala `requirements-ai.txt` si existe, y `requirements-ai-dev.txt` no se instala en producción.

## `backend/requirements-ai.txt` (producción de IA)

| Paquete | Rango | Uso | Desde |
|---|---|---|---|
| `fastapi` | `>=0.115,<1` | API del laboratorio y futura ruta `/analizar` | AI-002 |
| `uvicorn` | `>=0.32,<1` | Servidor del laboratorio | AI-002 |
| `pydantic` | `>=2.9,<3` | Contratos y validación estricta de la salida del modelo | AI-002 |
| `python-multipart` | `>=0.0.12,<1` | Recepción de fotos (multipart) | AI-003 |
| `httpx` | `>=0.28,<1` | **Cliente asíncrono de OpenRouter** (movido desde dev) y `MockTransport` en pruebas | AI-004 |
| `Pillow` | `>=11,<13` | Validar, decodificar, orientar, redimensionar y limpiar metadatos de fotos | AI-004 |

Los rangos de `fastapi`, `uvicorn` y `pydantic` coinciden con los de P2 para no generar conflictos en el Dockerfile compartido.

**Por qué HTTPX y no un SDK.** OpenRouter expone un único endpoint HTTP (`/api/v1/chat/completions`) para todos los modelos. Con `httpx.AsyncClient` basta una dependencia que ya existía, se controlan explícitamente timeouts, reintentos (ninguno oculto) y redirecciones, y se prueba con `httpx.MockTransport` sin red. **No se instalan SDK de Gemini, Alibaba, OpenAI ni OpenRouter.**

**Pillow 12.3.0** es la versión con la que se probó (el rango admite 11.x y 12.x). Sin HEIC (`pillow-heif` exigiría una librería nativa): iOS convierte HEIC a JPEG en `<input type="file" accept="image/jpeg,...">`.

## `backend/requirements-ai-dev.txt` (laboratorio y pruebas)

```
-r requirements-ai.txt
pytest>=8.3,<9
```

`httpx` ya no está aquí: es de runtime. El laboratorio sigue sin añadir dependencias de frontend (HTML/CSS/JS estáticos). Gradio descartado.

## Excluido en el MVP

Redis, Celery, multiprocessing, PyTorch/torch, reconstrucción 3D, LangChain/CrewAI/AutoGen u otros frameworks multiagente, OCR/visión local, SDK de proveedores, `pillow-heif`.

## Herramientas externas (no son dependencias Python)

| Herramienta | Uso | Nota |
|---|---|---|
| ngrok / `cloudflared` | Túnel para probar desde el móvil | Instalación local, iniciado a mano por la persona |
| Cuenta y API Key de OpenRouter | Llamadas reales (modo real del laboratorio) | Solo en una variable de entorno de la sesión local |

## Variables de entorno (laboratorio y capa de IA)

No se añaden al `.env.example` compartido sin coordinar con P2: son variables locales de la sesión de P1.

| Variable | Defecto | Rango / valores | Descripción |
|---|---|---|---|
| `AI_LAB_ENABLED` | `false` | `true` | Habilita el laboratorio (AI-003) |
| `AI_LAB_TOKEN` | — | ≥ 16 caracteres | Token del laboratorio |
| `AI_PROVIDER` | `mock` | `mock`, `openrouter` | Proveedor configurado. El laboratorio **siempre inicia en Mock** |
| `AI_LAB_REAL_ENABLED` | `false` | `true` | Habilita el análisis real (sin esto, 403) |
| `OPENROUTER_API_KEY` | — | secreto | Solo en el entorno del servidor; nunca en Git ni en el navegador |
| `AI_PRIMARY_MODEL` | `google/gemini-3.5-flash-lite` | en `AI_ALLOWED_MODELS` | Modelo principal (rol `primario`); AJ-001, tras la primera prueba real |
| `AI_REVIEW_MODEL` | `qwen/qwen3.8-flash` | en `AI_ALLOWED_MODELS` | Modelo de revisión (rol `revision`) |
| `AI_REASONING_EFFORTS` | Gemini `minimal`; resto `low` | `modelo=esfuerzo,…`; esfuerzo: `none`, `minimal`, `low`, `medium`, `high`, `omitir` | Razonamiento por modelo (AJ-002). `omitir` no envía `reasoning`. Si el endpoint no lo admite, `require_parameters` devuelve un error controlado |
| `AI_APP_TITLE` | `Cotiza Carga AI Lab` | ≤ 80 caracteres | Cabecera de atribución `X-Title` de OpenRouter |
| `AI_APP_URL` | vacía | `https://…` | Cabecera `HTTP-Referer` de atribución; solo se envía si se configura (no hay URL pública por defecto) |
| `AI_ALLOWED_MODELS` | los dos anteriores | lista separada por comas | Único conjunto de modelos aceptables; el resto se rechaza |
| `AI_CASCADE_ENABLED` | `false` | — | **Reservado**: AI-004 no implementa escalamiento automático |
| `AI_IMAGE_MAX_SIDE` | `1600` | 256–4096 | Lado mayor tras procesar (px) |
| `AI_IMAGE_JPEG_QUALITY` | `85` | 50–95 | Calidad JPEG |
| `AI_MAX_OUTPUT_TOKENS` | `4000` | 200–16000 | Tope de tokens de salida (incluye razonamiento) |
| `AI_REQUEST_TIMEOUT_S` | `60` | 5–180 | Timeout total de una llamada al proveedor |
| `AI_UPLOAD_TIMEOUT_S` | `60` | 5–300 | Plazo total para recibir el cuerpo de la petición (408) |
| `AI_MAX_RETRIES` | `1` | 0–1 | Reintentos técnicos por llamada (cada uno cuenta como llamada) |
| `AI_MAX_CALLS_PER_QUOTE` | `6` | 1–50 | Llamadas reales por cotización, incluidos reintentos |
| `AI_MAX_CONCURRENT_REQUESTS` | `2` | 1–10 | Análisis reales simultáneos (no hay cola: se rechaza con 429) |
| `AI_MAX_REQUESTS_PER_MINUTE` | `6` | 1–120 | Análisis reales por minuto (global) |
| `AI_MAX_IMAGE_MB` / `AI_MAX_BODY_MB` | `10` / foto + 1 | — | Límites de recepción (AI-003) |
| `AI_USAGE_LOG` | `.local-ai/logs/usage.jsonl` | ruta | Registro de consumo (ignorado por Git) |

Un valor inválido hace fallar el arranque (si el laboratorio está habilitado) o responde 503 `configuracion_invalida` sin revelar valores.

## Dependencias pendientes con otros roles

- P2: integración de `feature/p2-docker-backend`; firmas de funciones de catálogo, estado y consumo.
- P2: instalar `requirements-ai.txt` en Docker (ya previsto en su Dockerfile; ahora incluye Pillow y httpx).
- P4: fotos de referencia y catálogo mínimo.
- P3: pantallas de segunda foto, preguntas y confirmación.
