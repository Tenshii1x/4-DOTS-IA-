"""Interfaz de las herramientas del backend que usa el agente.

Refleja `buscar_objeto` y `enriquecer_objeto` de P2 (`origin/feature/p2-catalogo` @ 724683e,
`app.services.catalogo`), que reciben una sesión SQLAlchemy `db` como primer argumento. El agente NO conoce
la sesión: el adaptador real (futuro, fuera de AI-002) la recibirá del backend y la enlazará.
"""

from typing import Protocol

from app.ai_agents.schemas.catalogo import ItemCatalogo
from app.ai_agents.schemas.contrato import ObjetoInventario


class BackendTools(Protocol):
    def buscar_objeto(
        self,
        nombre: str,
        categoria: str | None = None,
        contenido: str | None = None,
        tipo_servicio: str = "mudanza",
    ) -> ItemCatalogo | None:
        """Mejor coincidencia del catálogo, o None (el dato queda desconocido; nunca se inventa)."""
        ...

    def enriquecer_objeto(self, objeto: ObjetoInventario, tipo_servicio: str = "mudanza") -> ObjetoInventario:
        """Completa medidas y peso desde el catálogo sin pisar datos del usuario."""
        ...
