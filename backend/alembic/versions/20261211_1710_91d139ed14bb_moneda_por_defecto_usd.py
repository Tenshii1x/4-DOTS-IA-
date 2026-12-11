"""moneda por defecto usd: el equipo cotiza en dólares

Revision ID: 91d139ed14bb
Revises: a9d05c6a97fa
Create Date: 2026-12-11 17:10:13.704117
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '91d139ed14bb'
down_revision: str | None = 'a9d05c6a97fa'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column('tarifas', 'moneda', server_default='USD')
    op.alter_column('tarifas', 'redondeo', server_default='10')  # 10 USD; 50 era para MXN


def downgrade() -> None:
    op.alter_column('tarifas', 'moneda', server_default='MXN')
    op.alter_column('tarifas', 'redondeo', server_default='50')
