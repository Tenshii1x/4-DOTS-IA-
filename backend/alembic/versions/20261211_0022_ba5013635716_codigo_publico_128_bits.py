"""codigo publico de 128 bits

El código público funciona como llave de acceso (sin login, quien lo tiene ve y
cambia la cotización), así que pasa a 26 caracteres de un alfabeto de 31
(≈128 bits) y la columna se ensancha a 40.

Además, las cotizaciones con códigos anteriores (el consecutivo COT-000123 o
el de 12 caracteres) reciben uno nuevo: ningún código adivinable o corto sigue
sirviendo. La aleatoriedad viene de gen_random_bytes (pgcrypto).

Revision ID: ba5013635716
Revises: ce50d5000482
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "ba5013635716"
down_revision: str | None = "ce50d5000482"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ALFABETO = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
LARGO = 26


def upgrade() -> None:
    op.alter_column(
        "cotizaciones", "codigo", type_=sa.String(length=40), existing_type=sa.String(length=20)
    )
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")
    # La condición c.id IS NOT NULL hace que la subconsulta se evalúe por fila
    # (si no, Postgres la calcularía una sola vez y todas tendrían el mismo código).
    op.execute(
        f"""
        UPDATE cotizaciones c
        SET codigo = 'COT-' || (
            SELECT string_agg(substr('{ALFABETO}', get_byte(r.b, i) % {len(ALFABETO)} + 1, 1), '' ORDER BY i)
            FROM (SELECT gen_random_bytes({LARGO}) AS b WHERE c.id IS NOT NULL) r,
                 generate_series(0, {LARGO - 1}) AS i
        )
        WHERE length(c.codigo) <> {len("COT-") + LARGO}
        """
    )


def downgrade() -> None:
    # Los códigos nuevos no caben en 20: se recortan a COT- + 16 (sigue siendo aleatorio).
    op.execute("UPDATE cotizaciones SET codigo = left(codigo, 20) WHERE length(codigo) > 20")
    op.alter_column(
        "cotizaciones", "codigo", type_=sa.String(length=20), existing_type=sa.String(length=40)
    )
