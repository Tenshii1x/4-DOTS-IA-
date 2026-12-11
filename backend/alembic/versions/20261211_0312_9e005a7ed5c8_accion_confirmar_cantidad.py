"""accion confirmar_cantidad

Nuevo tipo de acción: la IA no sabe si un objeto es nuevo o el mismo de otra foto
(observación de P1, D-03). Solo cambia el check de acciones.tipo.

Revision ID: 9e005a7ed5c8
Revises: 4de0169f74b7
Create Date: 2026-12-11 03:12:00.103089
"""
from collections.abc import Sequence

from alembic import op


revision: str = '9e005a7ed5c8'
down_revision: str | None = '4de0169f74b7'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


ANTES = ("otra_fotografia", "confirmar_contenido", "confirmar_peso", "confirmar_medidas")
DESPUES = (*ANTES, "confirmar_cantidad")


def _check(tipos: tuple[str, ...]) -> str:
    return "tipo IN (" + ", ".join(f"'{t}'" for t in tipos) + ")"


def upgrade() -> None:
    op.drop_constraint(op.f("ck_acciones_tipo_valido"), "acciones", type_="check")
    op.create_check_constraint(op.f("ck_acciones_tipo_valido"), "acciones", _check(DESPUES))


def downgrade() -> None:
    # No se borran ni se reescriben datos: si ya hay acciones de este tipo, se detiene.
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM acciones WHERE tipo = 'confirmar_cantidad') THEN
                RAISE EXCEPTION 'Hay acciones confirmar_cantidad; resuélvelas antes de bajar la versión';
            END IF;
        END $$;
        """
    )
    op.drop_constraint(op.f("ck_acciones_tipo_valido"), "acciones", type_="check")
    op.create_check_constraint(op.f("ck_acciones_tipo_valido"), "acciones", _check(ANTES))
