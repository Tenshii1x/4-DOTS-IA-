# Laboratorio del agente de IA (AI-002)

FastAPI independiente: solo `MockProvider` + `FakeBackendTools`. Sin red, sin PostgreSQL, sin Docker, sin credenciales.
No se expone por Cloudflare (AI-003 en adelante) y no modifica `backend/app/main.py` de P2.

## Preparar el entorno (una vez, desde la raíz del repositorio)

```bash
python3.12 -m venv backend/.venv            # si no existe
backend/.venv/bin/pip install -r backend/requirements-ai-dev.txt
```

## Iniciar el servidor (puerto 7860)

```bash
PYTHONPATH=backend backend/.venv/bin/python -m uvicorn server:app \
  --app-dir experiments/ai/lab --host 127.0.0.1 --port 7860
```

Swagger: http://127.0.0.1:7860/docs · Salud: http://127.0.0.1:7860/health

## Pruebas manuales

```bash
curl -s http://127.0.0.1:7860/health

# Éxito: sala_cajas (escenario por defecto)
curl -s -X POST http://127.0.0.1:7860/analizar-simulado -H 'Content-Type: application/json' \
  -d '{"cotizacion_id":"COT-001","grupo_id":"sala-01"}'

# Errores controlados: error_conexion (503), error_autenticacion (503), error_cuota (429), respuesta_invalida (503)
curl -si -X POST http://127.0.0.1:7860/analizar-simulado -H 'Content-Type: application/json' \
  -d '{"cotizacion_id":"COT-001","grupo_id":"sala-01","escenario":"error_cuota"}'

# Escenario inexistente (422) y entrada inválida (422)
curl -s -X POST http://127.0.0.1:7860/analizar-simulado -H 'Content-Type: application/json' \
  -d '{"cotizacion_id":"COT-001","grupo_id":"sala-01","escenario":"no_existe"}'
curl -s -X POST http://127.0.0.1:7860/analizar-simulado -H 'Content-Type: application/json' \
  -d '{"cotizacion_id":"COT-001","grupo_id":"sala-01","intento":3}'
```

Cada respuesta lleva la cabecera `X-Simulado: true` y `meta.simulado = true`.

## Pruebas automatizadas

```bash
backend/.venv/bin/python -m pytest -c experiments/ai/pytest.ini
```
