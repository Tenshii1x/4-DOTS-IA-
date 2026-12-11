# Changelog del agente de IA (P1)

Formato: más reciente primero. Cada feature agrega una entrada.

## [Sin publicar]

### AI-003 — Correcciones de auditoría de seguridad (2026-12-10)
- **COR-001 (límite del cuerpo HTTP):** middleware ASGI puro `GuardiaLab` en `experiments/ai/lab/server.py`. Rechaza con 413 un `Content-Length` excesivo sin leer nada y cuenta los bytes realmente recibidos (sin `Content-Length`, falso, malformado o `chunked`), cortando la lectura al superar el límite sin almacenar el cuerpo. Límites: foto `AI_MAX_IMAGE_MB` (10, sin cambios), cuerpo completo `AI_MAX_BODY_MB` (foto + 1 MB por defecto; el arranque falla si no es mayor que la foto), 64 KB para rutas JSON, 1 archivo y 8 campos por multipart, 4 KB por campo de texto. Sin respuestas duplicadas ni excepciones ASGI hacia el servidor.
- **COR-002 (autenticación previa):** el token se valida una sola vez, en el middleware, antes de que FastAPI lea el cuerpo (404 deshabilitado → 401/429 → 413). La dependencia de las rutas solo comprueba que el middleware autenticó (falla cerrado) y declara el esquema `X-Lab-Token` en OpenAPI; no vuelve a validar ni a contar fallos. Con 10 fallos/minuto se responde 429 incluso al token correcto. Acceso público únicamente a `/`, `/static/lab.js`, `/static/lab.css`, `/health` y Swagger; `/config`, `/analizar` y `/analizar-simulado` (y cualquier otra ruta) exigen token.
- `/analizar` parsea el multipart con `request.form(max_files, max_fields, max_part_size)` dentro de `async with`, de modo que los archivos temporales se cierran en éxito, rechazo, error o desconexión. Los endpoints son `async` (el laboratorio ya no necesita hilos).
- **COR-003 (suite):** el bloqueo reportado por Codex **no se reproduce**: con las mismas versiones (Python 3.12, FastAPI 0.167.0, Starlette 1.10.0, HTTPX 0.29.0), tanto en el entorno de trabajo como en un entorno virtual limpio creado solo con `requirements-ai-dev.txt`, la suite pasa en menos de 1 s. Como Codex vio el bloqueo incluso con una aplicación mínima, la causa apunta al entorno (probablemente el hilo y el bucle de eventos que `TestClient` arranca por petición). Mitigación: las pruebas del laboratorio dejan de usar `TestClient` (nuevo `lab/tests/asgi_client.py`, sin hilos ni red), se añadió `faulthandler_timeout = 60` y el comando documentado usa `timeout` externo. No se eliminó ninguna prueba.
- **Ajustes menores:** CSP con `frame-ancestors 'none'` y sin `'unsafe-inline'` (el JavaScript y el CSS pasan a `/static/lab.js` y `/static/lab.css`; el HTML ya no lleva código ni estilos en línea); `X-Frame-Options: DENY`; guards contra envíos y conexiones simultáneos; los object URLs se liberan al reemplazar la foto y en `pagehide`.
- Pruebas: 127 (antes 72). Nuevas: autenticación sin lectura del cuerpo, `Content-Length` excesivo/ausente/falso/malformado, chunked, multipart con muchas partes, límites de archivos y campos, archivo individual excesivo, solicitud válida, conservación de 401/404/413/429, cierre de temporales (413, 422, desconexión, éxito, error del proveedor), ausencia de archivos en disco, ausencia de red y de consumo real. Se verificó con mutaciones que cada protección es detectada por alguna prueba.
- Dependencias: sin cambios (`requirements-ai.txt` ni `requirements-ai-dev.txt`); `httpx` solo se usa en pruebas para codificar peticiones.

### AI-003 — Laboratorio básico de pruebas (2026-12-10)
- `experiments/ai/lab/static/index.html`: página móvil sin dependencias externas (viewport responsive, botón «Tomar foto» con `capture="environment"`, selección desde galería, vista previa, insignia SIMULADO/REAL según `meta.simulado`, resumen, tabla de objetos con `null` explícito, preguntas pendientes, consumo y JSON completo).
- `experiments/ai/lab/server.py`: `POST /analizar` (multipart: `imagen`, `cotizacion_id`, `grupo_id`, `intento`, `accion_id`, `escenario`), `GET /` (página), `GET /config`; `POST /analizar-simulado` (JSON) se conserva. Validación de la imagen por firma (JPEG/PNG/WebP) y tamaño (`AI_MAX_IMAGE_MB`, 10 por defecto; 413/422); la foto se analiza en memoria y no se guarda.
- Seguridad: `AI_LAB_ENABLED=false` por defecto (404 en todo salvo `/health`); habilitado exige `AI_LAB_TOKEN` ≥ 16 caracteres o no arranca; token en cabecera `X-Lab-Token` (comparación en tiempo constante; 401; límite de 10 fallos por minuto → 429); cabeceras `Cache-Control: no-store`, `nosniff`, `no-referrer`, CSP restrictiva en la página.
- `backend/requirements-ai.txt`: añade `python-multipart`.
- Pruebas: 72 en total (35 del laboratorio). Sin llamadas externas ni túnel automático; el túnel de Cloudflare lo inicia la persona (instrucciones en `experiments/ai/lab/README.md`).
- Decisiones: el laboratorio vive en `experiments/ai/lab/` (no en `/ai-lab` dentro del backend de P2); una foto por petición, igual que CT-001b (la 2.ª toma es otra petición con `intento=2`).
- Pruebas manuales **exitosas** (validadas por el responsable de P1) en PC y en teléfono: acceso por túnel público, token aceptado, botón «Tomar foto» con vista previa, envío al servidor, resultado Mock con el inventario simulado, segunda toma y error de cuota HTTP 429 simulado.
- Túnel: Cloudflare Quick Tunnel devolvió un error 429 de aprovisionamiento, por lo que se usó **ngrok** como alternativa (`ngrok http http://127.0.0.1:7860 --inspect=false`; el plan gratuito muestra una advertencia inicial y hay que pulsar «Visit Site»). El token del laboratorio sigue siendo obligatorio. Pasos de la prueba móvil y cierre del túnel con `Ctrl+C` documentados en `experiments/ai/lab/README.md`. La documentación no incluye URLs, tokens ni credenciales.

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
