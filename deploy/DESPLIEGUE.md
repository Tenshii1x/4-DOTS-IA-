# Despliegue de Cotiza Carga en Render (gratis)

Todo queda en **una sola cuenta de Render** con 3 piezas que se crean juntas desde `render.yaml`:

| Pieza | Qué es | Dirección esperada |
|---|---|---|
| `cotiza-carga` | La app (frontend estático) | https://cotiza-carga.onrender.com |
| `cotiza-carga-api` | Backend FastAPI + agente de IA + PDF | https://cotiza-carga-api.onrender.com |
| `cotiza-carga-db` | PostgreSQL | (interna) |

## Límites del plan gratis (léelos antes)

- **El backend se duerme** tras 15 minutos sin visitas y tarda **unos 50 segundos** en despertar. **Ábrelo 2 minutos antes de presentar** (entra a `https://cotiza-carga-api.onrender.com/health`).
- **La base de datos gratis dura 30 días** y no tiene copias de seguridad. Alcanza para el hackathon.
- **Los archivos no son permanentes:** el registro de consumo de IA (`AI_USAGE_LOG`) se borra si el servicio se reinicia. Las cotizaciones sí quedan en la base.
- El backend tiene 512 MB de RAM.

## Pasos (unos 15 minutos)

1. **Fusionar la rama `feature/deploy`** (solo agrega `render.yaml` y la carpeta `deploy/`, no cambia el código) a la rama que se va a presentar (`develop` o `feature/frontend`).
2. Entrar a **render.com** → crear la cuenta con GitHub → dar acceso al repo `Tenshii1x/4-DOTS-IA-`. El dueño del repo puede tener que aprobar el acceso.
3. **New → Blueprint** → elegir el repo y la rama → Render lee `render.yaml` y muestra las 3 piezas → **Apply**.
4. Cuando pida **`OPENROUTER_API_KEY`**, pegar la clave de OpenRouter del equipo. **Nunca va en el repo.**
5. Esperar a que las 3 piezas queden en verde (el backend tarda más la primera vez porque instala WeasyPrint).
6. **Si Render cambió los nombres** (por ejemplo `cotiza-carga-abcd.onrender.com` porque el nombre ya estaba tomado):
   - en `cotiza-carga-api` → Environment → `CORS_ORIGINS` = la dirección real de la app;
   - en `cotiza-carga` → Environment → `VITE_API_BASE_URL` = `https://<api-real>/api` y `VITE_API_URL` = `https://<api-real>`, y luego **Manual Deploy** del frontend (Vite lee estas variables al compilar).
7. El **token del panel** lo genera Render solo: `cotiza-carga-api` → Environment → `PANEL_TOKEN` → copiarlo y pasarlo **solo** a quien use el panel de administración.

## Prueba de aceptación (desde el celular)

1. `https://cotiza-carga-api.onrender.com/health` responde OK.
2. Abrir `https://cotiza-carga.onrender.com` en el celular → crear una cotización → subir la foto del caso 1 (`docs/p4-producto-demo/casos_demo/fotos/`) → ver el inventario.
3. Caso 3: responder el contenido de las cajas → ver la cotización → descargar el PDF → solicitar servicio → ver el código.
4. Panel de administración con el `PANEL_TOKEN` → ver la solicitud y el costo de IA.

## Seguridad

- El archivo `.env` quedó subido en `feature/frontend` (commit `3149266`), con `POSTGRES_PASSWORD` y `PANEL_TOKEN` de pruebas. **No se usan en producción**: Render genera los suyos. Conviene borrarlo del repo y cambiar esos valores en local.
- La clave de OpenRouter solo va en Render (Environment). Conviene ponerle un **límite de gasto** en OpenRouter.

## Volver a simulación (sin gastar IA)

En `cotiza-carga-api` → Environment: `AI_LAB_REAL_ENABLED=false` (o `AI_PROVIDER=mock`) → Save. Se reinicia solo.
