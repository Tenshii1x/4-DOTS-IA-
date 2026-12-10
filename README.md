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
- Las migraciones de la BD corren solas al arrancar el backend.
- Pruebas del backend: `docker compose exec backend pytest`
- Borrar la BD local y empezar de cero: `docker compose down -v`

## Cómo trabajamos en git

- Ramas desde `develop`: `feature/p1-...`, `feature/p2-...`, etc. PR a `develop` al cerrar cada bloque.
- Un commit por paso, con [Conventional Commits](https://www.conventionalcommits.org/es/): `feat(api): ...`, `fix(docker): ...`.
- Antes de abrir un PR: `git pull --rebase origin develop`.
- Cambios en `docker-compose.yml`, `.env.example` o el contrato JSON (`backend/app/schemas/contrato.py`) se avisan al equipo.
- Plan del backend: [docs/plan-p2-datos-backend.md](docs/plan-p2-datos-backend.md).

## Estado

- Backend: esqueleto con `/health`, formato de errores y contrato JSON (`POST /api/v1/contrato/validar`).
- Pendiente: catálogo, cálculo y tarifas, PDF y casos (ver el plan de P2).
