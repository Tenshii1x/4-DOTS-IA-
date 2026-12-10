from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.errors import register_error_handlers
from app.routers import contrato, health

settings = get_settings()

app = FastAPI(
    title="Cotiza Carga API",
    version="0.1.0",
    description="Herramientas del agente: catálogo de medidas, cálculo y tarifas, PDF y casos.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

register_error_handlers(app)

app.include_router(health.router)

# Todas las rutas de negocio cuelgan de /api/v1
api_v1 = APIRouter(prefix="/api/v1")
api_v1.include_router(contrato.router)
app.include_router(api_v1)
