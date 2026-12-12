"""consumo ia: costo reportado, grupo y metadatos

CT-006, lo que pidió P1 para registrar cada intento al proveedor:
- costo_reportado_usd: el costo que informa el proveedor (OpenRouter), aparte del
  costo_estimado_usd que calcula P1. NULL si no lo informó.
- grupo_id: el grupo de fotos del intento (sin FK: puede llegar antes que el grupo).
- metadatos: datos técnicos escalares (evidencia_id, generation_id, http_status…).
Todo nullable: los eventos existentes quedan en NULL.

Revision ID: 7478a235e734
Revises: 8651d9be7d88
Create Date: 2026-12-11 09:02:44.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = '7478a235e734'
down_revision: str | None = '8651d9be7d88'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('consumo_ia', sa.Column('costo_reportado_usd', sa.Numeric(precision=14, scale=8), nullable=True))
    op.add_column('consumo_ia', sa.Column('grupo_id', sa.String(length=60), nullable=True))
    op.add_column('consumo_ia', sa.Column('metadatos', postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.create_check_constraint(
        op.f('ck_consumo_ia_costo_reportado_no_negativo'),
        'consumo_ia',
        'costo_reportado_usd IS NULL OR costo_reportado_usd >= 0',
    )


def downgrade() -> None:
    op.drop_constraint(op.f('ck_consumo_ia_costo_reportado_no_negativo'), 'consumo_ia', type_='check')
    op.drop_column('consumo_ia', 'metadatos')
    op.drop_column('consumo_ia', 'grupo_id')
    op.drop_column('consumo_ia', 'costo_reportado_usd')
