# Cotiza Carga

Aplicación web para solicitud y cotización de mudanzas/transporte, con análisis asistido por IA, cálculo, PDF y panel del negocio. Proyecto del equipo **4dotsIA** para la Deskathon de Pasho (Deska), tema «Agentes para todos».

## Pruébalo ahora (sin iniciar sesión)

| | Enlace |
| --- | --- |
| **Demo en vivo** | https://cotiza-carga.onrender.com/ |
| API (documentación) | https://cotiza-carga-api.onrender.com/docs |
| **Video de presentación (menos de 2 min, sin iniciar sesión)** | https://drive.google.com/file/d/1azRCzeOfGjtvObLNOt5mbtqbNTwhU6Em/view |
| Carpeta del video | https://drive.google.com/drive/folders/1G0WRefaqxzfd5-0nv3KT3Roh17IpGN7z?usp=drive_link |

> ⏳ **Aviso:** la demo está en el plan gratuito de Render y se duerme sin uso. **La primera visita puede tardar ~50 segundos** en despertar; las siguientes responden en segundos. Si ves «API conectada» en la cabecera, ya está lista.

> 🤖 **La demo pública usa la IA real.** El paso «foto → lista de objetos» lo hace un modelo de visión real vía OpenRouter (`google/gemini-3.5-flash-lite`): reconoce lo que hay en **tu** foto. La respuesta trae la cabecera `X-Simulado: false` (comprobado el 12/12/2026 con una foto de sala: reconoció sofá, lámpara de pie y plantas, y preguntó lo que no sabía). Para cuidar el gasto, el backend limita 6 fotos por cotización y 6 solicitudes por minuto.

## Para el jurado: pruébalo en 2 minutos

1. Abre la **demo** (si tarda, espera ~50 s a que despierte) → elige **Mudanza** → escribe origen, destino y distancia → **Comenzar**.
2. Sube **una foto real de una sala o un dormitorio** (puede ser tuya). El agente lista lo que ve.
3. Si hay **cajas cerradas**, te pregunta qué tienen: responde «3 con ropa y 2 con libros».
4. Revisa y **confirma**: verás volumen, vehículo, ayudantes y rango de precio (tarifas de ejemplo en US$).
5. Descarga el **PDF** y abre el **seguimiento del caso** con su código.
6. En **Deska**: el panel «Cotiza Carga» expone 5 acciones para que cualquier agente cotice sin abrir la web (ver más abajo).

**En qué se diferencia:** no adivina. Si la foto no sirve, pide otra; si no sabe qué hay en una caja, pregunta; si le falta un dato crítico, no da precio y lo manda a revisión con el motivo.

## Qué hace el agente, paso a paso

1. **Solicitud.** La persona indica origen, destino, distancia, pisos, elevador y tipo de acceso. Si falta la distancia, no se inventa: la cotización pasará a revisión.
2. **Fotos.** Sube o toma hasta 2 fotos por área (sala, cocina, bodega…) y 6 por cotización (JPEG, PNG o WebP).
3. **Reconoce.** Un modelo de visión identifica objetos y cantidades. Cada objeto se cruza con un **catálogo de 66 artículos de mudanza** para obtener medidas y un rango de peso (mínimo / estimado / máximo). Lo que no está en el catálogo queda como **desconocido**: nunca se rellena con ceros ni con datos inventados.
4. **Decide si le falta algo y pregunta.**
   - Si la foto no sirve (oscura, borrosa, tapada) pide **otra foto** y explica por qué (máximo 2 por área).
   - Si hay **cajas cerradas**, pregunta qué contienen: se puede responder con texto («3 con ropa y 2 con libros»), con un peso o con «no sé». Las cajas se separan por contenido y toman el peso de catálogo de esa clase.
   - Si un objeto no tiene medidas o peso, lo pregunta o lo marca para revisión.
5. **La persona confirma.** Revisa el inventario, corrige cantidades, agrega o quita líneas y confirma.
6. **Calcula.** Volumen (con 15 % de margen), peso, **vehículo recomendado** (4 opciones, de camioneta a semirremolque), **número de ayudantes** y un **rango de precio**. Si quedan datos críticos sin resolver, **no da precio**: pasa a *revisión manual* con el motivo.
7. **Entrega.** PDF de la cotización, **código de caso** (`CASO-000002`) y enlace público de seguimiento.
8. **Panel del negocio** (protegido con `PANEL_TOKEN`): lista de casos, resolución de revisiones manuales y **consumo y costo de las llamadas a IA**.

## Panel de Deska

En `docs/p4-producto-demo/panel_deska/cotiza-carga/` hay un panel de Deska (permiso `agent`, sdk 8) con 5 acciones para el agente: `buscar_objeto`, `cotizar`, `guardar_cotizacion` (con código `CC-AAAAMMDD-NNN`), `ver_recorrido` (recorrido real de la app, caso CASO-000007) y `listar_cotizaciones`. Instalado y probado en Deska el 12/12/2026. Usa el mismo catálogo, los mismos vehículos y las mismas tarifas de `database/seeds/`, y funciona sin internet. Para cargarlo: Deska → Marketplace → Tuyos → Crear un panel → Cargar una carpeta ([LEEME](docs/p4-producto-demo/panel_deska/LEEME.md)).

## Qué es real y qué es ilustrativo

| Parte | Estado |
| --- | --- |
| Flujo completo, catálogo, cálculo de volumen/peso/vehículo/ayudantes, PDF, códigos de caso, seguimiento y panel | **Real**: corre en el backend desplegado (comprobado de punta a punta el 12/12/2026 con la API en vivo) |
| Reconocimiento con IA | **Real, activo en la demo pública.** Modelo principal: `google/gemini-3.5-flash-lite` vía **OpenRouter**. `qwen/qwen3.8-flash` está configurado como modelo de revisión, pero la cascada automática **no está activa** (`AI_CASCADE_ENABLED` está reservado): hoy solo se llama al modelo principal. |
| Precisión del reconocimiento | **Sin métricas publicadas.** No afirmamos una precisión medida. |
| Pesos y medidas del catálogo | **Referencias** (parte con fuente pública, parte estimadas; ver `docs/p4-producto-demo/datos_referencia/FUENTES.md`), no mediciones. |
| **Tarifas y precios** | **Ilustrativos.** Son tarifas de ejemplo en **dólares (US$)** (p. ej. ayudante US$ 20, camioneta con base US$ 60 + US$ 1.25/km) definidas por el equipo para demostrar el cálculo. No son precios comerciales ni de Perú. |
| Costos de IA del panel | Reales cuando se usa OpenRouter (tokens y costo reportado). En modo simulación se registran aparte y no suman gasto. |

## Stack

React + Vite + TypeScript (frontend) · FastAPI + SQLAlchemy + Alembic (backend) · PostgreSQL · OpenRouter (modelos de visión) · Docker Compose · Render (despliegue).

## Cómo correrlo localmente

Requisitos: Docker Desktop. No necesitas ninguna clave: por defecto todo arranca en **simulación**.

```bash
git clone https://github.com/Tenshii1x/4-DOTS-IA-.git
cd 4-DOTS-IA-
git checkout feature/frontend        # rama con la versión final del MVP
docker compose up -d --build db backend
docker compose up -d frontend
```

Abre http://localhost:5173 (el primer arranque del frontend instala dependencias; espera un minuto). Las migraciones y los datos base se aplican solos al iniciar el backend.

Para usar la IA real, define en tu `.env` local (nunca en el repositorio) `OPENROUTER_API_KEY`, `AI_PROVIDER=openrouter` y `AI_LAB_REAL_ENABLED=true`, y ejecuta `docker compose up -d backend`. Para abrir el panel del negocio define también `PANEL_TOKEN` con un valor propio.

## Estructura

- `frontend/`: interfaz web para cliente y panel de negocio.
- `backend/`: API FastAPI, persistencia, catálogo, cálculo, PDF, casos y consumo de IA.
- `database/`: datos semilla del catálogo y tarifas.
- `integrations/`: integraciones externas.
- `docs/`: contratos, guías y arquitectura.
- `experiments/ai/`: laboratorio experimental del agente.

## Servicios locales y notas

Opcional: `docker compose --profile tools up -d` levanta Adminer (visor de la base).

| Servicio | URL |
| --- | --- |
| Frontend | http://localhost:5173 |
| API y documentación | http://localhost:8000/docs |
| Estado de API/BD | http://localhost:8000/health |
| Adminer opcional | http://localhost:8080 |

El frontend inicia en modo API con `VITE_API_BASE_URL=http://localhost:8000/api`. El catálogo y los servicios vienen de la base del backend, no de listas locales. Contrato de la API: [frontend/API_INTEGRATION.md](frontend/API_INTEGRATION.md) y [docs/contracts/API_CONTRACTS.md](docs/contracts/API_CONTRACTS.md).

Las migraciones y los datos base se aplican al iniciar el backend. El panel del negocio requiere `PANEL_TOKEN`; si no se define, permanece cerrado. La llave `OPENROUTER_API_KEY` es solo para el backend y solo debe guardarse en `.env`. Los eventos de consumo de IA se guardan en el volumen `ai_usage`.

Pruebas del backend: `docker compose exec backend pytest`. Para borrar los datos locales: `docker compose down -v`; esto también elimina el registro persistente de consumo IA.

## Git

Las ramas de trabajo se integran mediante pull requests a `develop`. Usa commits convencionales, por ejemplo `feat(api): ...` o `fix(frontend): ...`. Coordina cambios a `docker-compose.yml`, `.env.example` y contratos JSON con el equipo.

## Estado

**MVP completo de punta a punta** (INT-004, commit `4680373`): fotografía → reconocimiento con IA → aclaraciones (otra foto si la toma no sirve, contenido de cajas cerradas) → confirmación del inventario → cálculo de volumen, peso, vehículo, ayudantes y rango de precio → PDF → registro del caso con código de seguimiento → panel del negocio con el consumo de IA.

- Rutas del agente registradas en FastAPI: `POST /api/ai/cotizaciones/{id}/analizar` (P1), `/responder` y `/confirmar` (P2).
- Probado desde Android (modo simulación) y desde escritorio con OpenRouter real.
- Validación: 1803 pruebas independientes del backend, 30 del frontend y 48 de integración del frontend; 76 artículos de catálogo y 346 nombres y alias evaluados, con 0 asignaciones incorrectas.
- Sin `OPENROUTER_API_KEY` el backend funciona en **simulación** (`AI_PROVIDER=mock`). Para la IA real: `AI_PROVIDER=openrouter` y `AI_LAB_REAL_ENABLED=true` ([docs/ia-en-docker.md](docs/ia-en-docker.md)).
- Las tarifas son **de ejemplo** y sirven para demostrar el cálculo; no son precios comerciales.
