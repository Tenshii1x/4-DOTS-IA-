"""codigo publico aleatorio

El ID público de la cotización deja de ser el consecutivo (COT-000123, adivinable)
y pasa a ser aleatorio; lo genera la aplicación al crear la cotización.
Las filas existentes conservan su código.

Revision ID: ce50d5000482
Revises: 3c0d8d02ca24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'ce50d5000482'
down_revision: str | None = '3c0d8d02ca24'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # PostgreSQL 13+: la columna conserva sus valores y deja de calcularse.
    op.execute("ALTER TABLE cotizaciones ALTER COLUMN codigo DROP EXPRESSION")


def downgrade() -> None:
    op.drop_constraint(op.f("uq_cotizaciones_codigo"), "cotizaciones", type_="unique")
    op.drop_column("cotizaciones", "codigo")
    op.add_column(
        "cotizaciones",
        sa.Column(
            "codigo",
            sa.String(length=20),
            sa.Computed("'COT-' || lpad(id::text, 6, '0')", persisted=True),
            nullable=False,
        ),
    )
    op.create_unique_constraint(op.f("uq_cotizaciones_codigo"), "cotizaciones", ["codigo"])
