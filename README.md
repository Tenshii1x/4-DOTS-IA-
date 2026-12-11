# Cotiza Carga

Proyecto Cotiza Carga. Este repositorio contiene la estructura inicial para el desarrollo del proyecto.

## Estructura

- `backend/`: servicios y lógica del servidor.
- `frontend/`: aplicación e interfaz de usuario.
- `database/`: esquema, migraciones y recursos de datos.
- `integrations/`: integraciones con servicios externos.
- `docs/`: documentación del proyecto.
- `.github/`: configuración y automatizaciones de GitHub.
- `docker-compose.yml`: punto de partida para servicios locales.

## Estado

Frontend web MVP implementado en modo demostración; la conexión real al backend queda pendiente de integrar con su equipo.

## Ejecutar el frontend

Desde la raíz del proyecto, con Docker instalado:

```bash
docker compose up
```

Abre `http://localhost:5173`.

También puedes ejecutarlo directamente con Node.js 22 o superior:

```bash
cd frontend
npm ci
npm run dev
```

El modo de demostración viene activado por defecto. Para conectar el backend, crea `frontend/.env` a partir de `frontend/.env.example`, configura `VITE_API_BASE_URL` y cambia `VITE_API_MODE=api`. Los endpoints y formatos esperados están descritos en [frontend/API_INTEGRATION.md](frontend/API_INTEGRATION.md).
