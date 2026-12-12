"""ai: estados de grupo y operaciones de análisis (AI-009.A, tablas de P1)

Solo CREA tablas nuevas con prefijo ai_ (no toca ninguna tabla de P2). Revisada contra el head anterior: un único head.

Revision ID: 5a1d0a9e0009
Revises: 91d139ed14bb
Create Date: 2026-12-11 18:30:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = '5a1d0a9e0009'
down_revision: str | None = '91d139ed14bb'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ESTADOS = ("reservada", "proveedor_en_curso", "completada", "fallida", "resultado_desconocido")


def upgrade() -> None:
    op.create_table(
        'ai_estados_grupo',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('cotizacion_id', sa.Integer(), nullable=False),
        sa.Column('grupo_id', sa.String(length=60), nullable=False),
        sa.Column('estado', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('reenriquecer', postgresql.JSONB(astext_type=sa.Text()), server_default='[]', nullable=False),
        sa.Column('version', sa.Integer(), server_default='1', nullable=False),
        sa.Column('actualizado_en', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['cotizacion_id'], ['cotizaciones.id'], name=op.f('fk_ai_estados_grupo_cotizacion_id_cotizaciones'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_ai_estados_grupo')),
        sa.UniqueConstraint('cotizacion_id', 'grupo_id', name=op.f('uq_ai_estados_grupo_cotizacion_id')),
    )
    op.create_index(op.f('ix_ai_estados_grupo_cotizacion_id'), 'ai_estados_grupo', ['cotizacion_id'], unique=False)
    op.create_table(
        'ai_operaciones',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('cotizacion_id', sa.Integer(), nullable=False),
        sa.Column('grupo_id', sa.String(length=60), nullable=False),
        sa.Column('clave', sa.String(length=128), nullable=False),
        sa.Column('huella', sa.String(length=64), nullable=False),
        sa.Column('sha256_imagen', sa.String(length=64), nullable=False),
        sa.Column('accion_id', sa.String(length=20), nullable=True),
        sa.Column('estado', sa.String(length=30), nullable=False),
        sa.Column('intento', sa.Integer(), nullable=True),
        sa.Column('proveedor', sa.String(length=60), nullable=False),
        sa.Column('modelo', sa.String(length=120), nullable=False),
        sa.Column('simulado', sa.Boolean(), nullable=False),
        sa.Column('request_id', sa.String(length=100), nullable=False),
        sa.Column('llamadas_reservadas', sa.Integer(), server_default='0', nullable=False),
        sa.Column('llamadas_realizadas', sa.Integer(), nullable=True),
        sa.Column('foto_contada', sa.Boolean(), server_default='false', nullable=False),
        sa.Column('codigo_error', sa.String(length=60), nullable=True),
        sa.Column('http_status', sa.Integer(), nullable=True),
        sa.Column('respuesta', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column('creado_en', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('actualizado_en', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("estado IN (" + ", ".join(f"'{e}'" for e in ESTADOS) + ")", name=op.f('ck_ai_operaciones_estado_valido')),
        sa.CheckConstraint('llamadas_reservadas >= 0 AND (llamadas_realizadas IS NULL OR llamadas_realizadas >= 0)', name=op.f('ck_ai_operaciones_llamadas_no_negativas')),
        sa.ForeignKeyConstraint(['cotizacion_id'], ['cotizaciones.id'], name=op.f('fk_ai_operaciones_cotizacion_id_cotizaciones'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_ai_operaciones')),
        sa.UniqueConstraint('cotizacion_id', 'clave', name=op.f('uq_ai_operaciones_cotizacion_id')),
        sa.UniqueConstraint('request_id', name=op.f('uq_ai_operaciones_request_id')),
    )
    op.create_index('ix_ai_operaciones_grupo_estado', 'ai_operaciones', ['cotizacion_id', 'grupo_id', 'estado'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_ai_operaciones_grupo_estado', table_name='ai_operaciones')
    op.drop_table('ai_operaciones')
    op.drop_index(op.f('ix_ai_estados_grupo_cotizacion_id'), table_name='ai_estados_grupo')
    op.drop_table('ai_estados_grupo')
