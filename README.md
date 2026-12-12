<div align="center">

<img src="docs/p4-producto-demo/video/public/marca/cotiza_carga_cabecera.png" alt="Cotiza Carga" width="560">

### Cotización inteligente de mudanzas a partir de fotografías

Fotografías → inventario confirmado → vehículo, ayudantes y rango de precio → PDF y seguimiento.

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![Pydantic](https://img.shields.io/badge/Pydantic-2-E92063?logo=pydantic&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)
![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)
![TypeScript](https://img.shields.io/badge/TypeScript-5.6-3178C6?logo=typescript&logoColor=white)
![Vite](https://img.shields.io/badge/Vite-6-646CFF?logo=vite&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)
![OpenRouter](https://img.shields.io/badge/IA-OpenRouter-6467F2)
![Render](https://img.shields.io/badge/Despliegue-Render-46E3B7?logo=render&logoColor=black)

<sub>Proyecto del equipo <b>4 DOTS IA</b> para un hackathon · MVP experimental</sub>

</div>

---

## Contenido

[Problema](#el-problema) · [Propuesta de valor](#propuesta-de-valor) · [Características](#características-implementadas) · [Flujo](#flujo-de-cotización) · [Arquitectura](#arquitectura) · [Stack](#stack-tecnológico) · [Capturas](#capturas) · [Instalación local](#instalación-local-con-docker-compose) · [Variables](#variables-de-entorno) · [Render](#despliegue-temporal-en-render) · [Documentación](#documentación-técnica) · [Pruebas](#resultados-verificables) · [Equipo](#distribución-de-responsabilidades) · [Limitaciones](#limitaciones-actuales) · [Roadmap](#roadmap)

## El problema

Cotizar una mudanza suele exigir llamadas, visitas o formularios largos en los que la persona tiene que adivinar volúmenes y pesos. El transportista, por su parte, recibe información incompleta (¿cuántas cajas?, ¿qué contienen?, ¿hay elevador?) y repite las mismas preguntas en cada caso.

## Propuesta de valor

Cotiza Carga convierte **fotografías de lo que se va a trasladar** en una cotización revisable:

- Un agente de IA reconoce los objetos y **pregunta lo que no puede saber** (por ejemplo, qué contienen las cajas) en lugar de inventarlo.
- Las **medidas y los pesos salen de un catálogo de referencia** o de lo que la persona confirma; nunca se presentan como mediciones físicas de la foto.
- El **backend calcula** volumen, peso, vehículo, ayudantes y rango de precio. El frontend no replica ninguna regla de negocio.
- Si faltan datos críticos (distancia, peso o medidas), la solicitud pasa a **revisión manual con el motivo** y no se genera un precio.

## Características implementadas

- Solicitud de **mudanza privada** con traslado: origen, destino, distancia, pisos, elevadores y tipo de acceso.
- **Carga de fotografías por área** (hasta 2 por área y 6 por cotización), con cámara o galería desde el móvil.
- Reconocimiento y conteo de objetos, evaluación de calidad de la evidencia y **aclaraciones guiadas** por el backend (contenido de cajas, variante de un mueble, cantidades).
- **Inventario editable** (cantidades, agregar o quitar artículos del catálogo) y confirmación con protección contra pérdida de datos.
- Recuperación de **peso y medidas faltantes**, incluso desde texto libre (`180 x 90 x 76 cm`, `pesa 45 kg`), siempre confirmado por la persona.
- **Catálogo de 76 artículos de referencia** (66 de mudanza y 10 de materiales) con pesos y medidas.
- Recomendación de **vehículo** y **ayudantes**, y **rango de precio en USD** con tarifas experimentales calculadas por el backend.
- **PDF de la cotización**, código de caso y seguimiento.
- **Panel del negocio** protegido con token: solicitudes, casos, revisiones manuales y **consumo de IA** (costo por llamada y por cotización).
- Idempotencia en las operaciones sensibles, mensajes de error por código y aviso visible **«Modo demostración — Datos simulados»** cuando la IA es simulada.
- Proveedor de IA intercambiable: **Mock** (sin costo, determinista) u **OpenRouter** (real), con límites de llamadas.

## Flujo de cotización

```mermaid
flowchart TD
    A([Solicitud + datos del traslado]) --> B[Fotografías por área]
    B --> C{Análisis del agente de IA}
    C -- foto insuficiente --> B
    C -- inventario detectado --> D[Aclaraciones guiadas]
    D --> E[Confirmación del inventario]
    E --> F{¿Datos críticos completos?}
    F -- sí --> G[Cálculo en backend: volumen, peso, vehículo, ayudantes, precio]
    F -- no --> H[Revisión manual con motivo, sin precio]
    H -- la persona completa datos --> E
    G --> I[PDF + código de seguimiento]
    I --> J[Solicitar servicio / caso]
```

## Arquitectura

```mermaid
flowchart LR
    U[Navegador / móvil] -->|HTTPS| FE[Frontend estático<br/>React + Vite]
    FE -->|/api| BE[Backend FastAPI]
    BE --> AG[Agente de IA<br/>orquestación y contratos]
    AG -->|Mock| M[(Proveedor simulado)]
    AG -.->|solo si se activa| OR[OpenRouter]
    BE --> DB[(PostgreSQL 16)]
    BE --> PDF[Generador de PDF<br/>WeasyPrint]
    DB --- CAT[Catálogo, tarifas, cotizaciones,<br/>casos y consumo de IA]
```

- El **backend es la fuente de verdad**: estado de la cotización, acciones pendientes, cálculo y PDF.
- El **agente de IA** vive dentro del backend (`backend/app/ai_agents`) y se comunica con el resto mediante contratos Pydantic.
- Las llaves de IA **solo las recibe el backend**; nunca se exponen al navegador (no existe ninguna variable `VITE_*` para ellas).
- Migraciones con **Alembic** y carga idempotente del catálogo (`python -m app.seed`).

## Stack tecnológico

| Capa | Tecnología |
|---|---|
| Frontend | React 18, TypeScript, Vite 6, npm |
| Backend | Python 3.12, FastAPI, Pydantic 2, SQLAlchemy 2, Alembic |
| Base de datos | PostgreSQL 16 (psycopg 3) |
| IA | OpenRouter (modelos configurables) o proveedor Mock; Pillow para procesar las fotos |
| PDF | Jinja2 + WeasyPrint |
| Infraestructura | Docker y Docker Compose (local); Render (despliegue temporal) |
| Pruebas | pytest (backend) y el ejecutor nativo de Node `node:test` (frontend) |

## Capturas

Todavía no hay capturas reales de la aplicación en el repositorio. Se incorporarán cuando el equipo las publique. Mientras tanto, los recursos de marca y los casos de demostración están en [`docs/p4-producto-demo`](docs/p4-producto-demo/casos_demo/LEEME.md).

<div align="center">
<img src="docs/p4-producto-demo/video/public/marca/equipo_4dotsia_logo.png" alt="4 DOTS IA" width="260">
</div>

## Instalación local con Docker Compose

Requisitos: Docker con Docker Compose.

```bash
git clone <URL-de-este-repositorio>
cd <carpeta-del-repositorio>

# Opcional: variables propias (el compose ya trae valores por defecto para desarrollo)
cp .env.example .env

docker compose up -d --build db backend
docker compose up -d frontend
```

| Servicio | URL |
|---|---|
| Aplicación (frontend) | http://localhost:5173 |
| API y documentación | http://localhost:8000/docs |
| Estado de API y BD | http://localhost:8000/health |
| Adminer (opcional) | `docker compose --profile tools up -d` → http://localhost:8080 |

- Las **migraciones y el catálogo se aplican solos** al iniciar el backend.
- Por defecto la IA queda **simulada (Mock)**, sin llave y sin costo.
- El panel del negocio queda **cerrado** hasta que definas `PANEL_TOKEN` en tu `.env`. Para generar uno:
  `python -c "import secrets; print(secrets.token_urlsafe(24))"`
- Para usar IA real, define `OPENROUTER_API_KEY` **solo en tu `.env`**, `AI_PROVIDER=openrouter` y `AI_LAB_REAL_ENABLED=true`. Guía: [docs/ia-en-docker.md](docs/ia-en-docker.md).
- Pruebas del backend: `docker compose exec backend pytest`.
- Borrar los datos locales: `docker compose down -v` (también elimina el registro persistente de consumo de IA).

## Variables de entorno

Plantilla completa y comentada: [`.env.example`](.env.example). **Nunca subas un `.env` con valores reales.**

| Variable | Dónde | Descripción |
|---|---|---|
| `DATABASE_URL` | backend | Conexión a PostgreSQL (`postgresql+psycopg://…`). En Render se convierte automáticamente. |
| `CORS_ORIGINS` | backend | Orígenes permitidos del navegador, separados por coma. **No es autenticación.** |
| `PUBLIC_BASE_URL` | backend | URL pública del backend; se usa en los enlaces del PDF y del seguimiento. |
| `PANEL_TOKEN` | backend | Token del panel del negocio. Vacío = panel cerrado. |
| `AI_PROVIDER` | backend | `mock` (por defecto) u `openrouter`. |
| `AI_LAB_REAL_ENABLED` | backend | Interruptor de las llamadas reales (`false` por defecto). |
| `OPENROUTER_API_KEY` | backend | Llave de OpenRouter. Secreta; solo en el entorno del backend. |
| `AI_MAX_CALLS_PER_QUOTE`, `AI_MAX_CONCURRENT_REQUESTS`, `AI_MAX_REQUESTS_PER_MINUTE` | backend | Límites técnicos de la IA real. |
| `VITE_API_BASE_URL` | frontend (compilación) | URL base de la API, p. ej. `http://localhost:8000/api`. |

## Despliegue temporal en Render

El repositorio incluye un Blueprint ([`render.yaml`](render.yaml)) para un despliegue **gratuito y temporal**: un Web Service (backend en Docker) y un Static Site (frontend), conectados a una base PostgreSQL de Render ya existente. El despliegue público **queda en modo Mock** y no necesita ninguna llave de IA.

Guía paso a paso, alternativa manual, límites del plan gratuito, copias de seguridad y cómo apagar la IA real o revocar credenciales: **[deploy/DESPLIEGUE.md](deploy/DESPLIEGUE.md)**.

> El plan gratuito duerme el backend tras 15 minutos sin visitas (el primer acceso tarda alrededor de un minuto) y su base de datos es temporal.

## Documentación técnica

| Documento | Contenido |
|---|---|
| [docs/contracts/API_CONTRACTS.md](docs/contracts/API_CONTRACTS.md) | Contratos de la API |
| [docs/ai/ARCHITECTURE.md](docs/ai/ARCHITECTURE.md) | Arquitectura del agente de IA |
| [docs/ai/CONTEXT.md](docs/ai/CONTEXT.md) | Contexto y decisiones del agente |
| [docs/ai/FEATURES.md](docs/ai/FEATURES.md) | Roadmap de funcionalidades del agente |
| [docs/ai/AI-010-VALIDACION-FINAL.md](docs/ai/AI-010-VALIDACION-FINAL.md) | Validación final del backend |
| [docs/ai/INT-004-INTEGRACION-FRONTEND.md](docs/ai/INT-004-INTEGRACION-FRONTEND.md) | Integración del frontend, escenarios y validaciones |
| [docs/ai/CHANGELOG.md](docs/ai/CHANGELOG.md) | Historial de cambios |
| [docs/ia-en-docker.md](docs/ia-en-docker.md) | IA en Docker (Mock y real) |
| [frontend/API_INTEGRATION.md](frontend/API_INTEGRATION.md) | Rutas del agente consumidas por el frontend |
| [database/seeds/README.md](database/seeds/README.md) | Catálogo, vehículos y tarifas |
| [docs/p4-producto-demo/datos_referencia/LEEME.md](docs/p4-producto-demo/datos_referencia/LEEME.md) | Datos de referencia y fuentes del catálogo |
| [docs/p4-producto-demo/textos/pitch_3min.md](docs/p4-producto-demo/textos/pitch_3min.md) | Pitch de la presentación |

## Resultados verificables

| Verificación | Resultado |
|---|---|
| Backend: pruebas aisladas | **1244** aprobadas |
| Backend: pruebas combinadas con PostgreSQL | **559** aprobadas |
| Frontend: pruebas finales independientes (sin backend) | **30** aprobadas |
| Frontend: la misma suite ejecutada contra un backend Mock con PostgreSQL desechable (integración HTTP, reportada por Claude Code) | **48** aprobadas |
| Catálogo | **76** artículos de referencia · **346** nombres y alias evaluados · **13/13** escenarios funcionales |
| Cotización completa desde Android con Mock | Comprobada |
| Cotización completa desde escritorio con OpenRouter real | Comprobada |
| PDF y registro de consumo de IA | Comprobados |

Notas: las **30** y las **48** pruebas del frontend **no son suites distintas ni se suman**: la segunda es la misma suite con el recorrido HTTP activado. Son pruebas de lógica y de API; no sustituyen una prueba de interfaz automatizada.

### Importante sobre medidas y pesos

Las dimensiones y los pesos son **estimaciones de catálogo o datos confirmados por la persona usuaria**. **No son mediciones físicas extraídas de las fotografías.** Las tarifas y los rangos de precio son **experimentales** y no constituyen una oferta comercial.

## Distribución de responsabilidades

| Rol | Responsabilidad |
|---|---|
| **P1** | Agente de IA, orquestación, consumo de IA, integración del frontend con el backend y validación |
| **P2** | Backend: API, persistencia, cálculo, PDF y casos |
| **P3** | Frontend: interfaz de cliente y panel del negocio |
| **P4** | Datos, catálogo de referencia, casos de demostración y material de presentación |

## Limitaciones actuales

- Alcance comercial: **solo viajes privados de mudanza**. El catálogo de materiales existe, pero la demostración lo marca como fuera de alcance.
- El reconocimiento es de **nivel 1** (reconocimiento visual + catálogo); no hay medición real.
- Las **tarifas son experimentales** y se calculan en el backend.
- El despliegue público usa **IA simulada (Mock)**. La validación móvil con OpenRouter real está pendiente.
- El seguimiento devuelve **JSON de la API**; no hay una página visual de seguimiento.
- Si la cámara entrega **HEIC**, se pide otro formato; no se convierte.
- No se puede **reanudar** una cotización al recargar la página.
- Con una pregunta no bloqueante sin respuesta, la solicitud puede pasar a **revisión manual**; la interfaz permite completar los datos.
- La licencia **aún no está definida** (ver [LICENSE](LICENSE)).

## Roadmap

**Reconocimiento**

| Nivel | Descripción | Estado |
|---|---|---|
| 1 | Reconocimiento visual y catálogo de referencia | ✅ Implementado |
| 2 | Estimación con referencias visuales en la foto | 🔭 Futuro |
| 3 | Medición mediante realidad aumentada o sensores | 🔭 Futuro |

**Ideas posteriores** (sugerencias, **no implementadas**)

- Mejorar la pantalla posterior a «Solicitar servicio» (sugerencia para P3).
- Página visual de seguimiento.
- Mejoras de las gráficas del panel administrativo.
- Desglose del consumo de IA por proveedor y modelo.
- Estadísticas de tiempos y costos promedio.
- Aceptar medidas y peso escritos en las aclaraciones directamente en el agente.
- Protección de autenticación para las rutas de IA real antes de abrirlas al público.

---

<div align="center"><sub>Cotiza Carga · MVP experimental · las estimaciones y tarifas son de demostración</sub></div>
