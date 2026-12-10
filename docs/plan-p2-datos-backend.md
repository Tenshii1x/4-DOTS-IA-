# Plan P2 — Datos y backend (Cotiza Carga)

Responsable: P2 · Presupuesto: 10 h · Stack acordado: **Python 3.12 + FastAPI + PostgreSQL 16**, todo en Docker.

## 1. Qué le toca a P2 dentro del agente

El agente tiene 6 pasos. P2 construye las herramientas de los pasos 3 a 6:

| Paso del agente | Herramienta | Endpoint de P2 |
|---|---|---|
| 3. Busca las medidas | Catálogo de medidas | `POST /api/v1/catalogo/match` |
| 4. Calcula y decide | Calculadora y tarifas | `POST /api/v1/cotizaciones/calcular` |
| 5. Genera el PDF | Generador de PDF | `GET /api/v1/casos/{numero}/pdf` |
| 6. Registra el caso | Bandeja de casos | `POST /api/v1/casos`, `GET /api/v1/casos/{numero}` |

Pasos 1–2 (visión y segunda toma) son de P1; las pantallas son de P3; las medidas reales y fotos son de P4.

## 2. Docker: nadie instala nada más que Docker

`docker compose up` levanta estos servicios:

| Servicio | Imagen | Puerto | Qué hace al arrancar |
|---|---|---|---|
| `db` | `postgres:16-alpine` | 5432 | Healthcheck con `pg_isready`, datos en volumen `db_data` |
| `backend` | build de `backend/Dockerfile` (python:3.12-slim + libs de WeasyPrint) | 8000 | Espera a `db` sano → `alembic upgrade head` → seed → `uvicorn --reload` |
| `frontend` | `node:22-alpine` (ya existe) | 5173 | Recibe `VITE_API_URL=http://localhost:8000` |
| `adminer` (perfil `tools`) | `adminer` | 8080 | Ver la BD en el navegador: `docker compose --profile tools up` |

- Código montado como volumen: los cambios se ven sin reconstruir.
- Variables en `.env` (copiar de `.env.example`); ningún secreto en el repo.
- Documentación viva de la API en `http://localhost:8000/docs` (OpenAPI).

## 3. Modelo de datos (PostgreSQL)

Diseñado para que **un nuevo tipo de servicio sea solo datos** (materiales, flete) sin pantallas nuevas.

```
tipos_servicio   (id, codigo 'mudanza'|'materiales', nombre, modo_tarifa 'volumen'|'peso', activo)
catalogo_items   (id, tipo_servicio_id, codigo, nombre, sinonimos text[], categoria,
                  largo_cm, ancho_cm, alto_cm, volumen_m3 GENERATED, peso_kg,
                  requiere_2_personas, UNIQUE(tipo_servicio_id, codigo))
vehiculos        (id, codigo, nombre, capacidad_m3, capacidad_kg, tarifa_base, tarifa_km, ayudantes_base, orden)
tarifas          (id, tipo_servicio_id, costo_ayudante, costo_piso_sin_elevador, tarifa_kg,
                  factor_servicio, margen_volumen 0.15, rango_bajo 0.10, rango_alto 0.15, moneda, vigente_desde)
casos            (id uuid, numero 'CC-000123' por SEQUENCE, token_seguimiento, estado,
                  tipo_servicio_id, origen, destino, distancia_km, pisos_origen, pisos_destino,
                  elevador_origen, elevador_destino, volumen_m3, volumen_con_margen, peso_kg,
                  vehiculo_id, viajes, ayudantes, precio_min, precio_max, moneda,
                  snapshot_calculo jsonb, created_at, updated_at)
caso_items       (id, caso_id, catalogo_item_id NULL, nombre, cantidad, largo_cm, ancho_cm, alto_cm,
                  peso_kg, estimado bool, corregido bool)
caso_eventos     (id, caso_id, estado, nota, created_at)   -- historial para el seguimiento
```

Decisiones clave:
- **`pg_trgm` + `sinonimos`**: el nombre que devuelve la visión ("sillón 3 plazas") se cruza por similitud con el catálogo; si no hay coincidencia, el objeto se marca `estimado=true` para que la persona lo corrija.
- **`snapshot_calculo`**: cada caso guarda las tarifas y entradas usadas, así el PDF y el seguimiento no cambian si luego se ajustan tarifas.
- **`numero` legible + `token_seguimiento` aleatorio**: el número se muestra; el enlace de seguimiento usa el token para que no se puedan adivinar casos ajenos.
- Dinero en `NUMERIC(12,2)`, nunca `float`.
- Seeds en `database/seeds/*.json` (catálogo mudanza, catálogo materiales, vehículos, tarifas): **P4 edita las medidas reales ahí sin tocar código**.

## 4. Lógica de cálculo (funciones puras con pruebas)

1. `volumen = Σ cantidad × largo × ancho × alto`; `volumen_con_margen = volumen × 1.15`.
2. Vehículo = el más chico de los 3 con `capacidad_m3 ≥ volumen_con_margen` y `capacidad_kg ≥ peso`. Si ninguno alcanza: el más grande y `viajes = ⌈volumen / capacidad⌉`.
3. Ayudantes = `ayudantes_base` del vehículo, +1 si hay objetos de 2 personas, +1 si hay más de 2 pisos sin elevador (con tope).
4. Precio = `(tarifa_base + distancia_km × tarifa_km) × viajes + ayudantes × costo_ayudante + pisos_sin_elevador × costo_piso`, × `factor_servicio`. En modo `peso` (materiales) se usa `peso × tarifa_kg`.
5. Rango = `[precio × 0.90, precio × 1.15]`, redondeado a múltiplos de 50.

Todo parámetro sale de la tabla `tarifas`, no del código.

## 5. API (v1)

| Método | Ruta | Uso |
|---|---|---|
| GET | `/health` | Healthcheck (Docker y frontend) |
| GET | `/api/v1/tipos-servicio` | Lista de servicios activos |
| GET | `/api/v1/catalogo?tipo=mudanza&q=sofa` | Buscar en el catálogo (corrección manual en P3) |
| POST | `/api/v1/catalogo/match` | Lista de objetos de la visión → medidas del catálogo o `estimado` |
| POST | `/api/v1/cotizaciones/calcular` | Objetos confirmados + ruta → volumen, vehículo, ayudantes, rango (no guarda) |
| POST | `/api/v1/casos` | Guarda la cotización confirmada → `numero`, `url_seguimiento`, `url_pdf` |
| GET | `/api/v1/casos/{numero}?token=…` | Seguimiento del caso |
| PATCH | `/api/v1/casos/{numero}/estado` | Cambiar estado (agrega un evento) |
| GET | `/api/v1/casos/{numero}/pdf?token=…` | Descarga el PDF (se genera al vuelo desde el caso) |

Errores en un formato único: `{"error": {"codigo": "...", "mensaje": "..."}}`. CORS abierto a `http://localhost:5173`.

### Contrato JSON compartido (se acuerda en la hora 1 con P1 y P3)

```json
{
  "tipo_servicio": "mudanza",
  "calidad": "ok",
  "motivo": null,
  "objetos": [
    { "nombre": "sofá 3 plazas", "cantidad": 1,
      "medidas": { "largo_cm": 210, "ancho_cm": 90, "alto_cm": 85 },
      "peso_kg": 45, "estimado": false }
  ]
}
```
`calidad` es `"ok"` o `"repetir"`; `motivo` explica qué foto falta. P2 lo define como modelos Pydantic en `backend/app/schemas/contrato.py`; P3 puede generar tipos TypeScript desde `/openapi.json`.

## 6. Estructura del backend

```
backend/
  Dockerfile
  requirements.txt
  alembic.ini
  alembic/versions/
  app/
    main.py  config.py  db.py
    models/        # SQLAlchemy 2.0
    schemas/       # Pydantic v2 (contrato.py, catalogo.py, cotizacion.py, caso.py)
    routers/       # catalogo.py, cotizaciones.py, casos.py
    services/      # matching.py, calculo.py, pdf.py, casos.py
    templates/     # cotizacion.html (Jinja2 → WeasyPrint)
    seed.py
  tests/           # pytest: cálculo, match, endpoints
database/seeds/    # JSON editables por P4
```

## 7. Orden de trabajo y commits

Rama por bloque desde `develop`, un commit por petición/paso y PR a `develop` al cerrar cada bloque. Mensajes con Conventional Commits.

| # | Rama | Horas | Commits (uno por petición) |
|---|---|---|---|
| 0 | `feature/p2-docker-backend` | colchón | `chore(docker): agrega db postgres y backend fastapi` · `feat(api): esqueleto fastapi con /health y CORS` · `chore(env): variables en .env.example` · `feat(api): contrato JSON en pydantic` |
| 1 | `feature/p2-catalogo` | 2 h | `feat(db): esquema tipos_servicio, catalogo_items, vehiculos, tarifas` · `feat(db): seed mudanza y materiales` · `feat(api): GET /catalogo` · `feat(api): POST /catalogo/match` |
| 2 | `feature/p2-calculo` | 3 h | `feat(calculo): volumen con margen 15%` · `feat(calculo): elección entre 3 vehículos` · `feat(calculo): tarifa por distancia, pisos, ayudantes y tipo` · `feat(api): POST /cotizaciones/calcular` |
| 3 | `feature/p2-casos` | 1 h | `feat(db): tablas casos, caso_items, caso_eventos` · `feat(api): POST /casos con número` |
| 4 | `feature/p2-pdf` | 3 h | `feat(pdf): plantilla de cotización` · `feat(pdf): inventario, vehículo y rango de precio` · `feat(api): GET /casos/{numero}/pdf` |
| 5 | `feature/p2-seguimiento` | 1 h | `feat(api): GET /casos/{numero} con token` · `feat(api): PATCH estado y eventos` |

El "crear caso" va antes del PDF porque el PDF muestra el número de caso. Meta: endpoints 1–4 listos antes de la **hora 20** (foto → PDF → caso).

Si falta tiempo, se recorta en este orden (según el contexto del proyecto): seguimiento/estados primero; el PDF no se recorta.

## 8. Reglas para trabajar 4 personas a la vez

- Cada persona toca **sus carpetas**: P2 `backend/` (salvo `app/agent/`), `database/`, `docker-compose.yml`; P1 `backend/app/agent/` o `integrations/`; P3 `frontend/`; P4 `docs/` y `database/seeds/` (medidas reales).
- Cambios en `docker-compose.yml`, `.env.example` o el contrato JSON → avisar en el chat del equipo antes del PR.
- `git pull --rebase origin develop` antes de abrir cada PR; PRs chicos, uno por bloque.
- Nada de `.env` ni llaves en commits.

## 9. Pendientes que P2 necesita confirmar

- [ ] ¿El agente de P1 vive dentro del backend (Python, `app/agent/`) o es otro servicio que llama a la API?
- [ ] ¿De dónde sale `distancia_km`: la escribe la persona, la calcula el frontend o integramos un API de mapas?
- [ ] País y moneda de las tarifas (¿MXN?) y los 3 vehículos de la demo (p. ej. camioneta, camión 3.5 t, rabón).
- [ ] Medidas reales de P4 para el catálogo (mientras tanto se usan valores de muestra).
- [ ] Enlace al documento "Plan de trabajo: Cotiza Carga" (tiene el contrato de datos original).
