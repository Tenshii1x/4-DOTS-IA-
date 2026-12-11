# Changelog del agente de IA (P1)

Formato: más reciente primero. Cada feature agrega una entrada.

## [Sin publicar]

### AI-002 — Python, contratos y Mocks (2026-12-10)
- Añadido `backend/app/ai_agents/`: `schemas/` (réplica provisional de CT-002 y de `ItemCatalogo`, más modelos internos `SolicitudAnalisis`, `Deteccion`, `ConsumoProveedor`, `MetaEjecucion`, `RespuestaAgente`), `providers/` (interfaz `VisionProvider`, `ErrorProveedor`, `MockProvider`), `tools/` (interfaz `BackendTools`, `FakeBackendTools`), `agents/` (`AgenteAnalisis` mínimo) y `tests/` (37 pruebas).
- Añadido `experiments/ai/lab/` (FastAPI independiente, puerto 7860: `/health`, `POST /analizar-simulado`, Swagger en `/docs`; 10 pruebas) y `experiments/ai/pytest.ini`.
- Añadido `backend/requirements-ai.txt` (`fastapi`, `uvicorn`, `pydantic`, con los mismos rangos que P2) y `backend/requirements-ai-dev.txt` (`pytest`, `httpx`). Sin SDK de proveedor ni Pillow (AI-004).
- Decisiones: los metadatos de ejecución (`simulado`, proveedor, escenario) viven en `RespuestaAgente.meta`, fuera del contrato público (pendiente D-06); `schemas/contrato.py` importa los esquemas de P2 si existen y, si no, usa la réplica provisional; las pruebas viven dentro del módulo y se ejecutan con un `pytest.ini` propio para no depender de `backend/tests/conftest.py` de P2 (requiere PostgreSQL).
- No se modificó ningún archivo de P2 ni `backend/app/main.py`. Sin llamadas externas, sin PostgreSQL, sin Docker.

### AI-001 — Ajustes finales previos al commit (2026-12-10)
- `p2-catalogo` @ `724683e` inspeccionada: `docs/contracts/API_CONTRACTS.md` actualiza §0, §2, §5, D-10 y D-14 (CT-003: esquemas y funciones `buscar_objeto`/`enriquecer_objeto` disponibles en la rama, no integrados ni probados por P1).
- Las diferencias abiertas quedan en D-01…D-14.
- Puerto del laboratorio independiente unificado en 7860.

### AI-001 — Correcciones COR-002 a COR-006 (2026-12-10)
- COR-002: reglas de consolidación entre fotografías del mismo grupo (`ARCHITECTURE.md` §6.3, `API_CONTRACTS.md` §4.3); escenario de 8 objetos (no 13) en los criterios y pruebas de AI-008 y AI-009.
- COR-003: localizado y leído `.local-ai/context/Cotiza_Carga_Contratos_MVP_v0.1.md`; cotejo con los esquemas de `origin/feature/p2-docker-backend` @ `8f08f28` por lectura Git; 14 diferencias abiertas (D-01…D-14), sin afirmar compatibilidad total.
- COR-004: CT-001 (solicitud, grupo, fotografía, `accion_id`) y CT-004 (responder y confirmar) completados con los campos del original; estados `[PROPUESTO]` / `[ESQUEMA P2]` / `[IMPLEMENTADO]` diferenciados.
- COR-005: lógica de segunda toma insuficiente y separación calidad de imagen vs. suficiencia de información (`ARCHITECTURE.md` §6.2; criterios de AI-007).
- COR-006: rangos de peso alineados con `PesoRango` de P2 (`estimado` obligatorio, `min`/`max` opcionales, nunca 0); estados desconocido/estimado/confirmado.
- Se documenta la separación cliente/negocio. COR-001 sin cambios. Sin código, dependencias ni llamadas externas.

### AI-001 — Contexto y arquitectura (2026-12-10)
- Añadido: `docs/ai/CONTEXT.md`, `ARCHITECTURE.md`, `FEATURES.md`, `DEPENDENCIES.md`, `CHANGELOG.md`.
- Añadido: `docs/contracts/API_CONTRACTS.md` como **propuesta** derivada de los esquemas de P2 (`origin/feature/p2-docker-backend`).
- Cambiado: `.gitignore` ahora excluye `.local-ai/` (fotos, logs y prompts privados).
- Decisiones: módulo en `backend/app/ai_agents/` (alineado con P2); proveedor principal propuesto Gemini Flash-Lite, decisión final en AI-004; laboratorio HTML ligero en FastAPI (sin Gradio); Mock marcado `simulado=true`; registro de consumo para el panel del negocio.
- Ajuste COR-001 (misma fecha): AI-004 incorpora límites técnicos y manejo de errores; AI-005 define el registro de consumo y costos de IA para el panel del negocio. La gestión financiera de presupuestos queda fuera del MVP.
- Sin código de producción ni llamadas a APIs externas.
