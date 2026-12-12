# Contexto del agente de IA (P1) — Cotiza Carga

> Estado: **AI-001 (documentación inicial)**. Este documento es la referencia viva del contexto de P1.

## 1. Producto

Cotiza Carga es una aplicación web de cotización inteligente de mudanzas y transporte (hackathon).

1. El cliente fotografía sus objetos desde el teléfono.
2. El agente de IA reconoce objetos, cuenta cantidades y evalúa si la evidencia basta.
3. Si no basta, pide otra fotografía (máx. 2 tomas por grupo) o una descripción, contenido o peso manual.
4. Se prepara un **inventario confirmado** que entra al motor de cotización de P2.
5. El **cliente** recibe cotización, rango de precio y PDF.
6. El **negocio** recibe además vehículo recomendado, ayudantes, peso, volumen y métricas de consumo de IA.

> Las decisiones logísticas (vehículo, ayudantes) son del negocio. **Nunca** se muestran al cliente.

## 2. Entorno

| Elemento | Valor |
|---|---|
| Repositorio | 4-DOTS-IA, `/home/joansamo01/proyectos/4dotsIA` |
| Rama de integración / trabajo | `develop` / `feature/ai-agent` |
| Sistema | Ubuntu 24.04 sobre WSL2, Python 3.12 |
| Backend | FastAPI (compartido con P2) |
| Frontend | Vue 3 + Vuetify (P3) |
| Tiempo objetivo P1 | 10 h (570 min + 30 min de contingencia) |

## 3. Equipo y límites de responsabilidad

| Rol | Responsabilidad | Carpetas que toca |
|---|---|---|
| **P1** | Agente de IA, reconocimiento visual, evidencia, orquestación, consumo y laboratorio | `backend/app/ai_agents/`, `backend/requirements-ai*.txt`, `docs/ai/`, `.local-ai/` |
| **P2** | Backend, catálogos, persistencia, tarifas, vehículos, ayudantes, PDF y casos | `backend/app/` (salvo agente), `database/`, `docker-compose.yml`, `backend/requirements.txt` |
| **P3** | Frontend cliente y panel empresarial | `frontend/` |
| **P4** | Datos de referencia, fotos y demostración | `docs/p4-*`, `database/seeds/` |

Reglas: cambios en `docker-compose.yml`, `.env.example`, `Dockerfile`, `main.py` o `schemas/contrato.py` se avisan antes del PR. Las solicitudes ya fueron enviadas a los integrantes; **los contratos compartidos son propuestas pendientes de validación**.

## 4. Hallazgos de la inspección inicial (AI-001)

- `develop` y `feature/ai-agent` contienen solo la estructura inicial (`First Commit`); `backend/`, `docs/`, etc. solo tienen archivos vacíos `sin título`.
- `.local-ai/` existe (`context`, `drafts`, `images`, `logs`, `prompts`, `results`). En la primera inspección `context/` estaba vacío; **después** apareció `.local-ai/context/Cotiza_Carga_Contratos_MVP_v0.1.md` (208 líneas, sha256 `70bb7853…`, privado y fuera de Git). **Fue leído completo y cotejado** (COR-003) con la documentación de AI-001 y con los esquemas de P2; el resultado y las diferencias abiertas (D-01…D-14) están en `docs/contracts/API_CONTRACTS.md` §0, §8 y §9. No se afirma compatibilidad total.
- Rama remota `origin/feature/p2-docker-backend` (@ `8f08f28`, PR #1 de P2, no integrada; leída con `git show`/`git grep`, sin cambiar de rama): ya define `backend/app/` (FastAPI), Docker, `requirements.txt`, `requirements-dev.txt` y los esquemas Pydantic CT-001…CT-006 en `backend/app/schemas/contrato.py`. Propone el agente en `backend/app/ai_agents/` bajo `/api/ai`, y que P1 llame **funciones Python** de P2, no HTTP.
- Rama remota `origin/feature/p2-catalogo` (@ `724683e`): inspeccionada por lectura Git. Aporta CT-003 (`ItemCatalogo`, `VehiculoCatalogo`, `buscar_objeto(db, …)`, `enriquecer_objeto(db, …)`, endpoints de catálogo y vehículos, seeds y pruebas). Es **código disponible** en una rama remota, **no integrado en `develop`** ni probado por P1.
- Ramas de P4: `origin/feature/p4-producto-demo` **fue eliminada**; ahora `origin/feature/productodemo` @ `6c507bf` (casos de demo, escenarios y esperados, video) y `origin/feature/p4-seeds` @ `41e1927` (catálogo de 66 objetos, categoría `recamara`). Rama de P2 consolidada: `origin/feature/backend` @ `664b6a2`. Sin cambios de código de P1.
- `.gitignore` **no excluía `.local-ai/`** (riesgo de publicar fotos privadas): se añadió `.local-ai/` (único cambio a un archivo compartido). Observación sin corregir: la línea ` dist/` tiene un espacio inicial y no surte efecto; avisar a P2.
- No hay código del agente, ni `.github/`, ni `requirements-ai*.txt`.

### Cliente y negocio

| Cliente | Negocio |
|---|---|
| Captura fotografías; responde solicitudes de información; revisa y confirma su inventario; recibe cotización, precio estimado y PDF | Consulta el inventario completo; consulta volumen y peso; recibe recomendaciones de vehículo y ayudantes; consulta alertas logísticas; consulta consumo y costos de IA |

Las decisiones logísticas corresponden al negocio, no al cliente.

## 5. Principios de diseño del MVP

1. **Honestidad de datos**: cada dato tiene origen `desconocido`, `estimacion_ia`, `catalogo` o `usuario` (desconocido / estimado / confirmado). Desconocido es `null`, nunca `0`. La calidad de la foto no equivale a suficiencia de información.
2. **No inventar**: el contenido de cajas cerradas no se deduce; se pregunta.
3. **Mock ≠ real**: todo resultado Mock lleva `simulado=true`; la interfaz y el consumo lo distinguen.
4. **Simplicidad**: Python puro y un proveedor. Sin Redis, Celery, multiprocessing, PyTorch, 3D ni frameworks multiagente.
5. **Privacidad y trazabilidad**: fotos y logs en `.local-ai/` (fuera de Git); consumo de IA registrado por llamada para el panel del negocio; sin claves en repositorio ni logs.

## 6. Seguridad

- Límites técnicos de solicitudes, tokens de salida y reintentos (ver ARCHITECTURE §9). La gestión financiera de presupuestos está fuera del alcance del MVP.
- Claves solo en `.env` local (`AI_API_KEY`), nunca en Git, logs ni respuestas de error.
- Fotografías de prueba únicamente en `.local-ai/images/`.
- El laboratorio y cualquier endpoint que invoque un modelo de pago exigen un token de acceso si se expone por Cloudflare Tunnel; no se publican sin protección.
- AI-001 **no realiza llamadas a modelos ni a APIs externas**.

## 7. Reglas de Git para P1

Trabajar solo en `feature/ai-agent`; un commit por feature con el mensaje indicado en FEATURES.md; sin push ni merge automáticos; `git pull --rebase origin develop` antes de cada PR; no avanzar a la siguiente feature sin revisión.

## 8. Pendientes de coordinación

Ver `docs/ai/ARCHITECTURE.md` §12 y `docs/contracts/API_CONTRACTS.md` §7.
