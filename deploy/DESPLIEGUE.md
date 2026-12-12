# Despliegue temporal de Cotiza Carga en Render (planes gratuitos)

Este despliegue es **temporal**, pensado para la presentación del hackathon. Queda **siempre en modo Mock** (IA simulada, sin costo y sin ninguna llave de OpenRouter), salvo que alguien lo cambie a propósito (ver [IA real](#ia-real-solo-si-se-decide-activarla)).

| Pieza | Qué es | Cómo se crea | Dirección esperada |
|---|---|---|---|
| `cotiza-carga` | Frontend estático (React + Vite) | Blueprint (`render.yaml`) | `https://cotiza-carga.onrender.com` |
| `cotiza-carga-api` | Backend FastAPI + agente en Mock + PDF (Docker) | Blueprint (`render.yaml`) | `https://cotiza-carga-api.onrender.com` |
| `cotizacarga-db` | PostgreSQL gratuito **ya existente** | **No** la crea el Blueprint | interna (no pública) |

> Las direcciones son las *esperadas*. Si Render asigna otro nombre (por ejemplo `cotiza-carga-ab12.onrender.com` porque el nombre ya estaba ocupado), corrige las URLs como se explica en [Si Render cambia los nombres](#si-render-cambia-los-nombres).

## 0. Antes de empezar (una sola vez)

1. **Región.** El backend y `cotizacarga-db` deben estar en **la misma región**; si no, la URL interna de la base no conecta. `render.yaml` fija `region: virginia`. En Render → `cotizacarga-db` revisa su región; si es otra, cambia `region:` en `render.yaml` antes de crear el Blueprint (o elige la misma región al crear el servicio a mano).
2. **Rama.** `render.yaml` no fija `branch:`: Render usa la rama que elijas al crear el Blueprint, y cada nuevo commit en **esa** rama redespliega. Elige la rama que contiene `render.yaml` y el código de INT-004 (`feature/frontend` + este archivo). **No uses `develop`: está 116 commits por detrás de `feature/frontend`** y desplegaría una versión anterior sin los arreglos de INT-004.
3. **Seguridad del repositorio** (el repo es público): completa la [sección de seguridad](#seguridad-del-repositorio-público) antes de compartir enlaces.

## 1. Configuración mediante Blueprint (recomendada)

1. Render → **New → Blueprint** → conecta el repositorio → elige la rama (ver arriba).
2. Render lee `render.yaml` y muestra **2 servicios** (no muestra ninguna base de datos nueva). Si ve una base, el archivo está desactualizado: detente.
3. Render pide **`DATABASE_URL`** (es `sync: false`). Pega la **Internal Database URL** de `cotizacarga-db` (Render → la base → *Connections* → *Internal Database URL*). Empieza por `postgresql://` o `postgres://`; **no la cambies**: el backend la convierte solo a `postgresql+psycopg://`.
4. **No se pide `OPENROUTER_API_KEY`**: el Blueprint no la declara. No la agregues.
5. **Apply** y espera a que ambos servicios queden en verde. El primer build del backend tarda varios minutos (instala WeasyPrint y Pillow).
6. `PANEL_TOKEN` lo genera Render (valor nuevo y secreto): `cotiza-carga-api` → *Environment* → `PANEL_TOKEN`. Pásalo **solo** a quien use el panel.

### Configuración exacta del Blueprint

**Web Service `cotiza-carga-api`** — Docker, plan Free, región `virginia`, `dockerfilePath: ./deploy/Dockerfile.render`, `dockerContext: .`, `healthCheckPath: /health`.

| Variable | Valor | Notas |
|---|---|---|
| `DATABASE_URL` | *(se pega a mano, `sync: false`)* | URL interna de `cotizacarga-db` |
| `CORS_ORIGINS` | `https://cotiza-carga.onrender.com` | Origen exacto del frontend, sin `/` final. **CORS no es autenticación.** |
| `PANEL_TOKEN` | *(generado por Render)* | Secreto |
| `AI_PROVIDER` | `mock` | IA simulada |
| `AI_LAB_REAL_ENABLED` | `false` | Llamadas reales apagadas |
| `AI_LAB_ENABLED` | `false` | Laboratorio apagado |
| `AI_APP_TITLE` | `Cotiza Carga` | |
| `AI_MAX_CALLS_PER_QUOTE` | `4` | Límite técnico (por si se activa la IA real) |
| `AI_MAX_CONCURRENT_REQUESTS` | `1` | Ídem |
| `AI_MAX_REQUESTS_PER_MINUTE` | `3` | Ídem |

El resto lo fija la imagen o el script de arranque: `SEEDS_DIR=/database/seeds`, `AI_USAGE_LOG=/tmp/ai-usage/usage.jsonl`, `PUBLIC_BASE_URL` (se toma de `RENDER_EXTERNAL_URL`) y `PORT` (lo da Render).

**Static Site `cotiza-carga`** — `rootDir: frontend`, build `npm ci && npm run build`, publicar `dist`, reescritura `/*` → `/index.html`.

| Variable | Valor | Notas |
|---|---|---|
| `NODE_VERSION` | `22` | |
| `VITE_API_BASE_URL` | `https://cotiza-carga-api.onrender.com/api` | Se lee **al compilar**: si cambia, hay que redesplegar el frontend |

## 2. Alternativa: configuración manual (sin Blueprint)

Útil si el Blueprint falla o si Render pide datos de pago al usarlo.

**Backend** — *New → Web Service* → repositorio y rama → **Runtime: Docker**, **Instance Type: Free**, la región de la base, **Dockerfile Path** `./deploy/Dockerfile.render`, **Docker Build Context Directory** `.` (raíz), **Health Check Path** `/health`. En *Environment* crea las variables de la tabla anterior (más `DATABASE_URL` con la URL interna y `PANEL_TOKEN` con un valor propio largo y aleatorio).

**Frontend** — *New → Static Site* → repositorio y rama → **Root Directory** `frontend`, **Build Command** `npm ci && npm run build`, **Publish Directory** `dist`; variables `NODE_VERSION=22` y `VITE_API_BASE_URL=https://<backend>/api`; en *Redirects/Rewrites* agrega **Rewrite** `/*` → `/index.html`.

## 3. Conexión a la PostgreSQL existente

- Usa siempre la **Internal Database URL** entre servicios de Render de la misma región: no necesita SSL.
- Si algún día conectas **desde fuera de Render** (tu equipo, un respaldo), usa la *External Database URL* y agrega **`?sslmode=require`** al final.
- El formato `postgres://…` o `postgresql://…` que entrega Render lo convierte `deploy/arrancar.sh` a `postgresql+psycopg://…` (el driver que usan SQLAlchemy y psycopg 3). No hay que editarlo a mano.
- La base gratuita **vence el 11 de enero de 2027** (según la consola de Render) y no tiene copias de seguridad automáticas.

## 4. Arranque, migraciones y carga del catálogo

Render Free **no da Shell ni pre-deploy commands**. Por eso todo ocurre en el arranque del contenedor (`deploy/arrancar.sh`, que ejecuta la imagen con `CMD ["sh", "/arrancar.sh"]`):

```text
1) convierte DATABASE_URL a postgresql+psycopg://…
2) PUBLIC_BASE_URL = RENDER_EXTERNAL_URL (si no se definió)
3) alembic upgrade head          ← migraciones (idempotente)
4) python -m app.seed            ← catálogo, vehículos y tarifas (idempotente)
5) uvicorn app.main:app --host 0.0.0.0 --port $PORT
```

- **Carga del catálogo:** `python -m app.seed` lee `/database/seeds` (copiado a la imagen). Son **76 artículos** (66 de mudanza y 10 de materiales), 4 vehículos y las tarifas.
- **Es idempotente:** hace *upsert* por código y solo marca como inactivo lo que desaparece del JSON; **no borra cotizaciones, casos ni consumo de IA**. Corre en cada arranque (también cuando el servicio despierta).
- No hay un comando manual separado: si hiciera falta recargar el catálogo, basta **Manual Deploy → Restart** del backend.

## 5. Validación

**Backend**
1. `https://<backend>/health` → `{"status":"ok","db":"ok"}`. Si responde `503`/`degradado`, revisa `DATABASE_URL` y la región.
2. `https://<backend>/api/tipos-servicio` lista los servicios y `https://<backend>/docs` muestra la API.
3. En los *Logs* debe verse la línea `Seeds cargados … 'catalogo_items': 76`.

**Frontend**
1. Abre `https://<frontend>`: debe cargar los servicios y mostrar el aviso **«Modo demostración — Datos simulados»** al analizar.
2. Flujo completo: solicitud con distancia → fotos (`docs/p4-producto-demo/casos_demo/fotos/`) → inventario → confirmar → resultado → **abrir el PDF** → seguimiento.
3. Panel del negocio con el `PANEL_TOKEN` (se escribe en la pantalla; no viaja en el código del sitio).
4. Prueba también desde el celular, que es donde se presentará.

## 6. Límites de Render Free

- **El backend se duerme** tras 15 minutos sin visitas y tarda **~50 s o más** en despertar. **Ábrelo 2 minutos antes** de presentar (`/health`).
- **La base gratuita es temporal** (vence el 11-ene-2027) y sin copias: respalda antes si algo importa (ver [Respaldo](#respaldo-y-migración-a-otro-servidor)).
- El **disco es efímero**: `AI_USAGE_LOG` (`/tmp`) se pierde al reiniciar. El panel de consumo lee de la **tabla de PostgreSQL**, que sí persiste.
- 512 MB de RAM y CPU compartida: el PDF y el análisis pueden tardar más que en local.
- Los límites de peticiones de la IA son **por proceso** y se reinician con él.
- Las horas gratuitas del plan son limitadas por mes; un servicio dormido no las consume.

## 7. Actualización automática

Con `autoDeployTrigger: commit`, cada commit nuevo en la **rama conectada** redespliega el servicio afectado (el backend cuando cambia `backend/`, `database/` o `deploy/`; el frontend cuando cambia `frontend/`). Para ver el estado: *Events* del servicio. Para forzar: **Manual Deploy → Deploy latest commit** (o *Clear build cache & deploy*).

Recuerda: cambiar una variable `VITE_*` **no** actualiza el sitio hasta que se vuelve a compilar (**Manual Deploy** del frontend).

## Si Render cambia los nombres

Si el backend no queda en `cotiza-carga-api.onrender.com` o el frontend en `cotiza-carga.onrender.com`:

1. En el backend → *Environment* → `CORS_ORIGINS` = la dirección **real** del frontend (con `https://`, sin `/` final). Guarda (se reinicia).
2. En el frontend → *Environment* → `VITE_API_BASE_URL` = `https://<backend-real>/api`. Luego **Manual Deploy** del frontend.
3. Si usaste el Blueprint, actualiza también esos dos valores en `render.yaml` para que coincidan con lo desplegado.
4. Comprueba que `https://<backend-real>/health` responde y que el navegador no muestra errores de CORS.

## IA real (solo si se decide activarla)

El despliegue público **no debe** activarla por defecto. Las rutas de creación de cotizaciones y de análisis **son públicas y sin autenticación**; **CORS, ocultar la URL o limitar llamadas no son autenticación**: solo acotan el gasto. Si P1 decide activarla para una ventana corta:

1. Crea en OpenRouter una **clave exclusiva** para la demostración, con **límite de crédito bajo**, y pégala **solo** en `cotiza-carga-api` → *Environment* → `OPENROUTER_API_KEY`.
2. Cambia `AI_PROVIDER=openrouter` y `AI_LAB_REAL_ENABLED=true`. Mantén los límites `AI_MAX_*` bajos.
3. Al terminar, **apaga** la IA real (sección siguiente) y **revoca la clave**.

Para una protección real hará falta autenticación en esas rutas (ver Roadmap del README); eso requiere un cambio de código y no forma parte de este despliegue.

## Apagar la IA real y revocar credenciales

**Apagar la IA real** (inmediato, sin tocar código): `cotiza-carga-api` → *Environment* → `AI_LAB_REAL_ENABLED=false` y `AI_PROVIDER=mock` → *Save* (se reinicia solo). Con eso no se hace ninguna llamada a OpenRouter aunque la clave siga guardada.

**Revocar credenciales**
- **OpenRouter:** en el panel de OpenRouter, revoca/elimina la clave y borra `OPENROUTER_API_KEY` de Render.
- **Token del panel:** *Environment* → `PANEL_TOKEN` → genera/escribe un valor nuevo → *Save*. Las sesiones del panel con el token anterior dejan de funcionar.
- **Contraseña de la base:** Render → `cotizacarga-db` → rota/restablece la contraseña y actualiza `DATABASE_URL` en el backend.
- **Dejar de servir todo:** *Suspend* en el backend y el frontend.

## Respaldo y migración a otro servidor

1. En Render → `cotizacarga-db` → *Connections* copia la **External Database URL** (queda en tu terminal, **no** en el repositorio).
2. Respaldo desde tu equipo (necesita `pg_dump` de PostgreSQL 16):
   ```bash
   pg_dump "<EXTERNAL_DATABASE_URL>?sslmode=require" --format=custom --no-owner --file=cotiza_carga.dump
   ```
3. Restaurar en otro servidor PostgreSQL 16 (vacío):
   ```bash
   pg_restore --no-owner --dbname="<URL_DEL_NUEVO_SERVIDOR>" cotiza_carga.dump
   ```
4. Levanta el backend allí con `deploy/Dockerfile.render` (o `docker compose`, ver el README) y `DATABASE_URL` apuntando al nuevo servidor; `alembic upgrade head` y `python -m app.seed` se ejecutan solos y son seguros sobre datos restaurados.
5. Ajusta `CORS_ORIGINS`, `PUBLIC_BASE_URL` y `VITE_API_BASE_URL` a las nuevas direcciones y recompila el frontend.

## Seguridad del repositorio público

El repositorio es **público**. Estado detectado por la auditoría y acciones **manuales** pendientes (no se reescribió el historial):

1. **`.env` está versionado** (commit «Env para pruebas») y contiene credenciales *locales* de PostgreSQL y un token del panel de pruebas. **No se usan en Render** (Render genera las suyas), pero siguen visibles en el historial público.
2. **P1 debe ejecutar manualmente**, en su copia, para que deje de estar versionado (el archivo local se conserva):
   ```bash
   git rm --cached -- .env
   git commit -m "chore: dejar de versionar .env"
   ```
   `.gitignore` ya excluye `.env` y `.env.*` (salvo `.env.example`), así que no volverá a subirse.
3. **Rotar** cualquier valor de ese `.env` que siga activo fuera de pruebas locales: el token del panel (`PANEL_TOKEN`), la contraseña de PostgreSQL y cualquier otro que se haya usado. Quitar el archivo del árbol **no** borra los valores del historial; por eso se rotan en lugar de reescribir el historial.
4. `OPENROUTER_API_KEY` **no** está en ese `.env` (vacía) y no se encontraron claves de API en el historial; aun así, no la pegues nunca en un archivo del repositorio.
5. Archivos sueltos `docs/sin título`, `frontend/sin título` e `integrations/sin título`: están **vacíos (0 bytes)**, sin información privada; conviene borrarlos.
6. Existe un `.dockerignore` en la raíz: la imagen del backend solo recibe `backend/`, `database/` y `deploy/arrancar.sh`, y el contexto excluye `.git`, `.env*`, `.local-ai`, `frontend/`, `docs/`, `node_modules` y cachés.
