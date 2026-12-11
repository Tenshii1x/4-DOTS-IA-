# Dependencias del agente de IA

> **No se modifica `backend/requirements.txt` (P2).** Los archivos ya existen desde AI-002 con el contenido mínimo que ese bloque necesita (`fastapi`, `uvicorn`, `pydantic`, `python-multipart`, `pytest`, `httpx`); `pillow` y el SDK del proveedor se añaden en AI-004. Las correcciones de seguridad de AI-003 no cambiaron dependencias (`httpx` se usa solo en pruebas, para codificar peticiones; las pruebas del laboratorio ya no usan `starlette.testclient`). Lo que sigue de este bloque es la propuesta original. El Dockerfile de P2 ya instala `requirements-ai.txt` si existe; `requirements-ai-dev.txt` no se instala en producción. Los archivos se crean en **AI-002**; AI-001 solo los define.

## `backend/requirements-ai.txt` (producción de IA)

```
# Dependencias del agente de IA (P1)
pillow>=11,<12          # procesamiento de imágenes
google-genai>=1,<2      # SDK del proveedor principal propuesto (Gemini Flash-Lite); se confirma en AI-004
python-multipart>=0.0.12  # subida de archivos en FastAPI
```

Ya cubiertas por `requirements.txt` de P2 (no se duplican): `fastapi`, `uvicorn`, `pydantic>=2.9`, `pydantic-settings`.
Si Qwen reemplaza a Gemini en AI-004, se sustituye el SDK (`openai` compatible con DashScope u oficial) — solo uno de los dos.
Los rangos de versión se verifican con `pip index versions` al crear el archivo en AI-002.

## `backend/requirements-ai-dev.txt` (laboratorio y pruebas)

```
-r requirements-ai.txt
pytest>=8.3,<9          # igual que requirements-dev.txt de P2
pytest-asyncio>=0.24,<1 # solo si hay código async
httpx>=0.28,<1          # TestClient (ya en requirements-dev de P2)
```

El laboratorio **no añade dependencias**: es HTML estático servido por FastAPI. Gradio queda descartado (peso, tema móvil, segunda superficie).

## Excluido en el MVP

Redis, Celery, multiprocessing, PyTorch/torch, reconstrucción 3D, LangChain/CrewAI/AutoGen u otros frameworks multiagente, OCR/visión local.

## Herramientas externas (no son dependencias Python)

| Herramienta | Uso | Nota |
|---|---|---|
| `cloudflared` | Túnel para probar desde el móvil | Instalación local; túnel efímero con token del laboratorio |
| Clave API del proveedor | Llamadas reales (AI-004 en adelante) | Solo en `.env` local (`AI_API_KEY`) |

## Variables de entorno propuestas (se añadirán a `.env.example` con aviso a P2)

`AI_PROVIDER=mock`, `AI_MODEL=`, `AI_API_KEY=` (solo `.env` local), `AI_MAX_IMAGE_MB=10`, `AI_MAX_CALLS_PER_QUOTE=12`, `AI_MAX_OUTPUT_TOKENS`, `AI_MAX_RETRIES=1`, `AI_REQUEST_TIMEOUT_S`, `AI_LAB_ENABLED=false`, `AI_LAB_TOKEN=`, `AI_LOCAL_DIR=.local-ai`.

## Dependencias pendientes con otros roles

- P2: integración de `feature/p2-docker-backend`; firmas de funciones de catálogo, estado y consumo.
- P2: instalar `requirements-ai.txt` en Docker (ya previsto en su Dockerfile).
- P4: fotos de referencia y catálogo mínimo.
- P3: pantallas de segunda foto, preguntas y confirmación.
