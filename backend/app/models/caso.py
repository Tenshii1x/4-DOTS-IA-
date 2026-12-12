"""Caso registrado al completar una cotización (CT-005) y su historial.

- Un caso por cotización (`cotizacion_id` UNIQUE): reintentar la confirmación no lo duplica.
- `codigo` (CASO-000123) es para humanos: el panel y el PDF. El enlace público de
  seguimiento usa `token_seguimiento`, aleatorio, para que no se puedan adivinar casos ajenos.
- El PDF se guarda aquí: `pdf_url` solo se anuncia cuando el archivo existe de verdad.
"""

from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.models.cotizacion import Cotizacion

ESTADOS_CASO = ("registrado", "contactado", "programado", "en_curso", "completado", "cancelado")
ESTADOS_CASO_FINALES = ("completado", "cancelado")


def _en(valores: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in valores)


class Caso(Base):
    __tablename__ = "casos"
    __table_args__ = (CheckConstraint(f"estado IN ({_en(ESTADOS_CASO)})", name="estado_valido"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    codigo: Mapped[str] = mapped_column(
        String(20), Computed("'CASO-' || lpad(id::text, 6, '0')", persisted=True), unique=True
    )
    cotizacion_id: Mapped[int] = mapped_column(
        ForeignKey("cotizaciones.id", ondelete="CASCADE"), unique=True
    )
    token_seguimiento: Mapped[str] = mapped_column(String(64), unique=True)
    estado: Mapped[str] = mapped_column(String(20), server_default="registrado")
    pdf: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    pdf_generado_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    cotizacion: Mapped[Cotizacion] = relationship(back_populates="caso")
    eventos: Mapped[list["CasoEvento"]] = relationship(
        back_populates="caso", cascade="all, delete-orphan", order_by="CasoEvento.id"
    )


class CasoEvento(Base):
    """Cada cambio de estado del caso, para el seguimiento."""

    __tablename__ = "caso_eventos"
    __table_args__ = (CheckConstraint(f"estado IN ({_en(ESTADOS_CASO)})", name="estado_valido"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    caso_id: Mapped[int] = mapped_column(ForeignKey("casos.id", ondelete="CASCADE"), index=True)
    estado: Mapped[str] = mapped_column(String(20))
    nota: Mapped[str | None] = mapped_column(Text)
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    caso: Mapped[Caso] = relationship(back_populates="eventos")
