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

El frontend inicia en modo demostración. Para conectar el API, configura `VITE_API_MODE=api` y `VITE_API_BASE_URL=http://localhost:8000/api` en `.env` o en el entorno. Contrato frontend: [frontend/API_INTEGRATION.md](frontend/API_INTEGRATION.md).

Las migraciones y los datos base se aplican al iniciar el backend. El panel del negocio requiere `PANEL_TOKEN`; si no se define, permanece cerrado. La llave `OPENROUTER_API_KEY` es solo para el backend y solo debe guardarse en `.env`. Los eventos de consumo de IA se guardan en el volumen `ai_usage`.

Pruebas del backend: `docker compose exec backend pytest`. Para borrar los datos locales: `docker compose down -v`; esto también elimina el registro persistente de consumo IA.

## Git

Las ramas de trabajo se integran mediante pull requests a `develop`. Usa commits convencionales, por ejemplo `feat(api): ...` o `fix(frontend): ...`. Coordina cambios a `docker-compose.yml`, `.env.example` y contratos JSON con el equipo.

## Estado

El frontend y las ramas de IA y backend están disponibles en el proyecto. Las rutas de IA están en `docs/contracts/API_CONTRACTS.md`; rutas de cálculo, PDF y panel se detallan en el contrato correspondiente. Confirma con el equipo los contratos activos al completar la integración.
