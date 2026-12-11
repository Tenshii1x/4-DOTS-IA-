from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.errors import register_error_handlers
from app.routers import casos, catalogo, consumo_ia, contrato, cotizaciones, health, ia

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

# Todas las rutas de negocio cuelgan de /api; las del agente de IA, de /api/ai
api = APIRouter(prefix="/api")
api.include_router(contrato.router)
api.include_router(catalogo.router)
api.include_router(cotizaciones.router)
api.include_router(casos.router)
api.include_router(consumo_ia.router)
api.include_router(ia.router)
app.include_router(api)
