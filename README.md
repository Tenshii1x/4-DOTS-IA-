# Cotiza Carga

Aplicación web para solicitud y cotización de mudanzas/transporte, con análisis asistido por IA, cálculo, PDF y panel del negocio.

## Estructura

- `frontend/`: interfaz web para cliente y panel de negocio.
- `backend/`: API FastAPI, persistencia, catálogo, cálculo, PDF, casos y consumo de IA.
- `database/`: datos semilla del catálogo y tarifas.
- `integrations/`: integraciones externas.
- `docs/`: contratos, guías y arquitectura.
- `experiments/ai/`: laboratorio experimental del agente.

## Levantar el proyecto

Con Docker Desktop:

```bash
docker compose up -d --build db backend
docker compose up -d frontend
docker compose --profile tools up -d  # opcional: Adminer
```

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
