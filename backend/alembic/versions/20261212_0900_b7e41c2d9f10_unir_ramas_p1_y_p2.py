"""unir las ramas de migraciones de P1 y P2 (INT-002)

P1 (`5a1d0a9e0009`: ai_estados_grupo y ai_operaciones) y P2 (`874901d0481d`: solicitudes_idempotentes y grupos.analizando_desde) parten de la
misma revisión `91d139ed14bb`. Esta revisión solo las une en un único head: no crea, cambia ni borra nada.

Revision ID: b7e41c2d9f10
Revises: 5a1d0a9e0009, 874901d0481d
Create Date: 2026-12-12 09:00:00
"""
from collections.abc import Sequence

revision: str = "b7e41c2d9f10"
down_revision: str | Sequence[str] | None = ("5a1d0a9e0009", "874901d0481d")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
