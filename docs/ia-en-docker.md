# El agente de IA dentro de Docker (guía para P1)

Tu código (`backend/app/ai_agents/`) corre dentro del servicio `backend` de `docker-compose.yml`. Solo ese
servicio recibe tus variables; el `frontend` no recibe ninguna (todo lo `VITE_*` acaba público en el navegador).

Sin configurar nada, el backend arranca en **simulación**: sin llave, `AI_PROVIDER=mock` y
`AI_LAB_REAL_ENABLED=false`. Los valores por defecto del compose son los mismos de tu código
(`config.py` y `experiments/ai/lab/server.py`), salvo `AI_USAGE_LOG`, que se fija a propósito en el volumen
(ver sección 2). En `.env.example` están todos explicados.

## 1. Poner tu llave

1. En la raíz del repo, si aún no tienes `.env`: `cp .env.example .env` (`.env` está en `.gitignore`).
2. Edita `.env` con tu editor (no con `echo`, que deja la llave en el historial de la terminal):

   ```dotenv
   OPENROUTER_API_KEY=tu_llave
   AI_PROVIDER=openrouter
   AI_LAB_REAL_ENABLED=true
   ```

   Recomendado: crea en OpenRouter una llave solo para este proyecto y ponle un límite de crédito.
3. Aplica el cambio (recrea solo el backend): `docker compose up -d backend`
4. Comprueba que llegó **sin mostrarla**:

   ```bash
   docker compose exec backend python -c "import os; print('llave configurada:', bool(os.environ.get('OPENROUTER_API_KEY')))"
   ```

No pegues en el chat ni en issues la salida de `docker compose config` ni de `docker inspect`: muestran la llave.
Para volver a simulación, borra la llave o deja `AI_LAB_REAL_ENABLED=false` y repite el paso 3.

## 2. El registro de consumo (JSONL)

| | Dónde |
|---|---|
| Dentro del contenedor | `/data/ai-usage/usage.jsonl` (`AI_USAGE_LOG`, fijo en el compose) |
| Fuera del contenedor | Volumen de Docker `cotiza-carga_ai_usage` (vive en Docker Desktop, no en una carpeta de Windows) |

Sobrevive a `restart`, `stop`/`up`, `up --build` y a recrear el contenedor. **`docker compose down -v` lo borra**
(junto con la base de datos): respáldalo antes. Para borrar solo la base de datos:
`docker compose down` y luego `docker volume rm cotiza-carga_db_data`.

Formato: una línea JSON por evento, solo se agregan líneas. Por cada llamada real hay dos líneas con el mismo
`intento_id`: `tipo="reserva"` (antes de llamar) y `tipo="resultado"` (tokens, costo, latencia, estado). No guarda
imágenes, prompts, respuestas ni llaves. El archivo queda con permisos `0600`.

Leerlo:

```bash
docker compose exec backend tail -n 20 /data/ai-usage/usage.jsonl
docker compose exec backend wc -l /data/ai-usage/usage.jsonl
```

Respaldarlo (copia a tu máquina, fuera del repo; también sirve para analizarlo):

```bash
mkdir -p ~/respaldos-ia
docker compose cp backend:/data/ai-usage/usage.jsonl ~/respaldos-ia/usage-$(date +%Y%m%d-%H%M).jsonl
```

Restaurarlo (con el backend detenido para que nadie escriba a la vez):

```bash
docker compose stop backend
docker compose cp ~/respaldos-ia/usage-AAAAMMDD-HHMM.jsonl backend:/data/ai-usage/usage.jsonl
docker compose start backend
```

Tras restaurar desde Windows, el archivo puede quedar con permisos `0755`; tu código lo vuelve a `0600` en la
siguiente escritura.

No guardes respaldos dentro del repo. `.local-ai/` ya está en el `.gitignore`.

## 3. Dependencias de Python al integrar tu rama

El `backend/Dockerfile` ya instala `backend/requirements-ai.txt` si existe, así que basta con traer el tuyo. Lo
que falta hoy en la imagen:

| Paquete | Rango | Para qué | Hoy en la imagen |
|---|---|---|---|
| `Pillow` | `>=11,<13` (probado con 12.3.0) | Validar, orientar y redimensionar fotos | No |
| `httpx` | `>=0.28,<1` | Cliente de OpenRouter | Solo en `requirements-dev.txt` (pruebas); hace falta en producción |
| `python-multipart` | `>=0.0.12,<1` | Recibir fotos (multipart) | No |

`fastapi`, `uvicorn` y `pydantic` ya están en `requirements.txt` con los mismos rangos; `pytest`, en
`requirements-dev.txt`. Tras cambiar dependencias: `docker compose up -d --build backend`.

**Pruebas en el entorno integrado.** `docker compose exec backend pytest` recoge todo lo que hay bajo `backend/`,
también `app/ai_agents/tests`. Si tu `conftest.py` importa algo de `experiments/ai/lab/tests`, fallará al
recoger: esa carpeta no está en la imagen ni montada. Antes de integrar, haz que las pruebas del agente solo
dependan de lo que vive dentro de `backend/`.

## 4. Variables que no están en el compose

- `AI_LAB_ENABLED` está fijo en `false` y `AI_LAB_TOKEN` no se pasa: el laboratorio (`experiments/ai/lab`) no está
  dentro de la imagen (se construye solo con `backend/`) y el puerto del backend se publica en la red local.
- `AI_MODEL` y `AI_API_KEY` ya no existen: los reemplazan `AI_PRIMARY_MODEL` y `OPENROUTER_API_KEY`.
- Si agregas una variable nueva, añádela al servicio `backend` del compose y a `.env.example` (nunca a `frontend`).
