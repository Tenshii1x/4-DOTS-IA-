"""Laboratorio de desarrollo del agente de IA (AI-002): FastAPI independiente, solo Mock.

NO forma parte de `backend/app/main.py` de P2. Sin interfaz gráfica (AI-003), sin proveedores reales, sin
credenciales. Escucha solo en 127.0.0.1 (ver README.md). Swagger en /docs.
"""

from fastapi import Depends, FastAPI, Request, Response
from fastapi.responses import JSONResponse

from app.ai_agents.agents import AgenteAnalisis
from app.ai_agents.providers import ErrorProveedor, MockProvider
from app.ai_agents.providers.mock import ESCENARIOS
from app.ai_agents.schemas.analisis import RespuestaAgente, SolicitudAnalisis
from app.ai_agents.schemas.contrato import FUENTE_CONTRATO
from app.ai_agents.tools import FakeBackendTools

app = FastAPI(
    title="Cotiza Carga — Laboratorio del agente de IA (P1)",
    version="0.1.0-ai002",
    description="Solo MockProvider y FakeBackendTools. Todo resultado es SIMULADO.",
)

# Mismo formato de error que P2: {"error": {"codigo", "mensaje", "detalles"}}
_HTTP_POR_TIPO = {
    "conexion": 503,
    "autenticacion": 503,  # no se expone al cliente que es un problema de credenciales
    "cuota": 429,
    "respuesta_invalida": 503,
    "escenario_desconocido": 422,
}


def get_agente() -> AgenteAnalisis:
    return AgenteAnalisis(MockProvider(), FakeBackendTools())


@app.exception_handler(ErrorProveedor)
async def _error_proveedor(_: Request, exc: ErrorProveedor) -> JSONResponse:
    detalles = {"simulado": True}
    if exc.consumo is not None:
        detalles["consumo"] = exc.consumo.model_dump(mode="json")
    return JSONResponse(
        status_code=_HTTP_POR_TIPO[exc.tipo],
        content={"error": {"codigo": f"proveedor_{exc.tipo}", "mensaje": exc.mensaje, "detalles": detalles}},
        headers={"X-Simulado": "true"},
    )


@app.get("/health", summary="Estado del laboratorio")
def health() -> dict:
    return {
        "estado": "ok",
        "servicio": "ai-lab",
        "proveedor": "mock",
        "simulado": True,
        "contrato": FUENTE_CONTRATO,
        "escenarios": list(ESCENARIOS),
    }


@app.post(
    "/analizar-simulado",
    response_model=RespuestaAgente,
    summary="Ejecuta el agente con MockProvider (resultado SIMULADO)",
    description="Escenarios: " + ", ".join(ESCENARIOS) + ". Sin `escenario` se usa `sala_cajas`.",
)
def analizar_simulado(
    solicitud: SolicitudAnalisis, response: Response, agente: AgenteAnalisis = Depends(get_agente)
) -> RespuestaAgente:
    response.headers["X-Simulado"] = "true"
    return agente.analizar(solicitud)
