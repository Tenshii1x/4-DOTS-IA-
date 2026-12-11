# Cotiza Carga

Proyecto Cotiza Carga. Este repositorio contiene la estructura inicial para el desarrollo del proyecto.

## Estructura

- `backend/`: API en Python 3.12 + FastAPI (catálogo, cálculo y tarifas, PDF y casos).
- `frontend/`: aplicación e interfaz de usuario.
- `database/`: esquema, migraciones y recursos de datos.
- `integrations/`: integraciones con servicios externos.
- `docs/`: documentación del proyecto.
- `.github/`: configuración y automatizaciones de GitHub.
- `docker-compose.yml`: punto de partida para servicios locales.

## Cómo levantar el proyecto

Solo necesitas Docker Desktop. No hace falta instalar Python, Node ni Postgres.

```bash
docker compose up -d --build db backend   # base de datos + API
docker compose up -d frontend             # interfaz (cuando exista frontend/package.json)
docker compose --profile tools up -d      # opcional: adminer para ver la BD
```

| Servicio | URL |
|---|---|
| API y documentación interactiva | http://localhost:8000/docs |
| Estado de la API y la BD | http://localhost:8000/health |
| Frontend | http://localhost:5173 |
| Adminer (servidor `db`, usuario `cotiza`) | http://localhost:8080 |

- Los valores por defecto ya funcionan; copia `.env.example` a `.env` solo si necesitas cambiar algo.
- El panel del negocio (`GET /api/cotizaciones`) pide el encabezado `X-Panel-Token`. Define `PANEL_TOKEN` en tu `.env` (sin él, el panel responde 503) y luego `docker compose up -d backend`.
- Las migraciones de la BD corren solas al arrancar el backend.
- Pruebas del backend: `docker compose exec backend pytest`
- Dependencias de Python: `backend/requirements.txt` (backend), `backend/requirements-ai.txt` (agente, P1) y `backend/requirements-dev.txt` (pruebas). Tras cambiarlas: `docker compose up -d --build backend`.
- Agente de IA (P1): arranca en simulación; para usar el modelo real, la llave `OPENROUTER_API_KEY` va solo en tu `.env`. El registro de consumo vive en el volumen `ai_usage`. Guía: [docs/ia-en-docker.md](docs/ia-en-docker.md).
- Borrar la BD local y empezar de cero: `docker compose down -v` (ojo: también borra el registro de consumo de IA; respáldalo antes)

## Cómo trabajamos en git

- Ramas desde `develop`: `feature/p1-...`, `feature/p2-...`, etc. PR a `develop` al cerrar cada bloque.
- Un commit por paso, con [Conventional Commits](https://www.conventionalcommits.org/es/): `feat(api): ...`, `fix(docker): ...`.
- Antes de abrir un PR: `git pull --rebase origin develop`.
- Cambios en `docker-compose.yml`, `.env.example` o el contrato JSON (`backend/app/schemas/contrato.py`) se avisan al equipo.
- Plan del backend: [docs/plan-p2-datos-backend.md](docs/plan-p2-datos-backend.md).

## Estado

- Backend: esqueleto con `/health`, formato de errores y esquemas de los contratos CT-001 a CT-006 de P1 (`backend/app/schemas/contrato.py`). `POST /api/contrato/validar` comprueba una respuesta CT-002.
- Pendiente: catálogo y vehículos, persistencia de cotizaciones, cálculo, PDF, casos y consumo de IA (ver el plan de P2).
