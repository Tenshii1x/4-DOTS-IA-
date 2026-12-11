"""Consumo de IA (CT-006): una fila por cada llamada real al proveedor, incluidas las fallidas.

- `request_id` UNIQUE: registrar dos veces el mismo evento no lo duplica.
- Lo desconocido es NULL, distinto de 0 (tokens o costo que el proveedor no informó).
- `simulado` separa los mocks del gasto real.
- Dos costos: `costo_reportado_usd` (lo que informa el proveedor) y `costo_estimado_usd`
  (lo que calcula P1). El resumen usa el reportado si existe y si no el estimado.
- `metadatos` (JSONB) guarda los datos técnicos sin una columna por cada uno; SQL NULL si
  no hay.
"""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.models.cotizacion import Cotizacion


class ConsumoIA(Base):
    __tablename__ = "consumo_ia"
    __table_args__ = (
        CheckConstraint(
            "coalesce(tokens_entrada, 0) >= 0 AND coalesce(tokens_salida, 0) >= 0 "
            "AND coalesce(tokens_razonamiento, 0) >= 0",
            name="tokens_no_negativos",
        ),
        CheckConstraint("imagenes >= 0", name="imagenes_no_negativas"),
        CheckConstraint("costo_estimado_usd IS NULL OR costo_estimado_usd >= 0", name="costo_no_negativo"),
        CheckConstraint(
            "costo_reportado_usd IS NULL OR costo_reportado_usd >= 0", name="costo_reportado_no_negativo"
        ),
        CheckConstraint("latencia_ms IS NULL OR latencia_ms >= 0", name="latencia_no_negativa"),
        Index("ix_consumo_ia_empresa_cotizacion", "empresa_id", "cotizacion_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[str] = mapped_column(String(100), unique=True)
    # Puede no haber cotización (p. ej. una prueba del proveedor); si se borra, el gasto queda.
    cotizacion_id: Mapped[int | None] = mapped_column(ForeignKey("cotizaciones.id", ondelete="SET NULL"))
    empresa_id: Mapped[str] = mapped_column(String(40), server_default="demo")
    proveedor: Mapped[str] = mapped_column(String(60))
    modelo: Mapped[str] = mapped_column(String(120))
    tokens_entrada: Mapped[int | None] = mapped_column(Integer)
    tokens_salida: Mapped[int | None] = mapped_column(Integer)
    tokens_razonamiento: Mapped[int | None] = mapped_column(Integer)
    imagenes: Mapped[int] = mapped_column(Integer, server_default="0")
    costo_estimado_usd: Mapped[Decimal | None] = mapped_column(Numeric(14, 8))
    costo_reportado_usd: Mapped[Decimal | None] = mapped_column(Numeric(14, 8))
    version_tarifa: Mapped[str | None] = mapped_column(String(60))
    latencia_ms: Mapped[int | None] = mapped_column(Integer)
    estado: Mapped[str] = mapped_column(String(40))
    simulado: Mapped[bool] = mapped_column(Boolean, server_default="false")
    fecha: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Sin FK a grupos: el evento puede llegar antes de que el grupo se guarde.
    grupo_id: Mapped[str | None] = mapped_column(String(60))
    # none_as_null: sin metadatos es SQL NULL, no el JSON 'null'.
    metadatos: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    registrado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    cotizacion: Mapped[Cotizacion | None] = relationship()
