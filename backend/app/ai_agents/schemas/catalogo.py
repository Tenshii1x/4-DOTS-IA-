"""Réplica PROVISIONAL de `ItemCatalogo` (CT-003) de `origin/feature/p2-catalogo` @ 724683e.

Solo los campos de la respuesta; sin la clase `desde_modelo` (depende de SQLAlchemy). Reemplazar por
`app.schemas.catalogo.ItemCatalogo` cuando P2 integre su rama.
"""

from pydantic import BaseModel, Field

from app.ai_agents.schemas.contrato import MedidasCm, PesoRango


class ItemCatalogo(BaseModel):
    id: str = Field(description="Código estable del objeto, p. ej. 'sofa-3-plazas'.")
    nombre: str
    categoria: str
    contenido: str | None = None
    medidas_cm: MedidasCm
    volumen_m3: float
    peso_unitario_kg: PesoRango
    requiere_2_personas: bool
    fuente: str
    coincidencia: float | None = Field(default=None, description="0–1, solo en búsquedas.")
