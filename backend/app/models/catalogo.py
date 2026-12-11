"""Datos de referencia: tipos de servicio, catálogo de medidas, vehículos y tarifas.

Un tipo de servicio nuevo (materiales, flete…) se agrega solo con datos:
filas en tipos_servicio, catalogo_items y tarifas. No hacen falta pantallas nuevas.
"""

from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Computed,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class TipoServicio(Base):
    __tablename__ = "tipos_servicio"
    __table_args__ = (
        CheckConstraint("modo_tarifa IN ('volumen', 'peso')", name="modo_tarifa_valido"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    codigo: Mapped[str] = mapped_column(String(40), unique=True)
    nombre: Mapped[str] = mapped_column(String(80))
    # volumen: mudanza (se cobra por m³ y vehículo); peso: materiales (se cobra por kg)
    modo_tarifa: Mapped[str] = mapped_column(String(10), server_default="volumen")
    activo: Mapped[bool] = mapped_column(Boolean, server_default="true")

    items: Mapped[list["CatalogoItem"]] = relationship(back_populates="tipo_servicio")
    tarifa: Mapped["Tarifa | None"] = relationship(back_populates="tipo_servicio", uselist=False)


class CatalogoItem(Base):
    __tablename__ = "catalogo_items"
    __table_args__ = (
        UniqueConstraint("tipo_servicio_id", "codigo"),
        CheckConstraint("largo_cm > 0 AND ancho_cm > 0 AND alto_cm > 0", name="medidas_positivas"),
        CheckConstraint(
            "peso_estimado_kg > 0"
            " AND (peso_min_kg IS NULL OR (peso_min_kg > 0 AND peso_min_kg <= peso_estimado_kg))"
            " AND (peso_max_kg IS NULL OR peso_max_kg >= peso_estimado_kg)",
            name="peso_rango_valido",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tipo_servicio_id: Mapped[int] = mapped_column(
        ForeignKey("tipos_servicio.id", ondelete="RESTRICT"), index=True
    )
    # codigo es el "id" del objeto en los contratos (CT-003): p. ej. "sofa-3-plazas"
    codigo: Mapped[str] = mapped_column(String(80))
    nombre: Mapped[str] = mapped_column(String(120))
    categoria: Mapped[str] = mapped_column(String(60))
    # Para cajas: ropa, libros, cocina… cambia el peso. NULL = contenido desconocido.
    contenido: Mapped[str | None] = mapped_column(String(60))
    # Nombre y sinónimos normalizados (minúsculas, sin acentos) para el match por similitud.
    sinonimos: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")
    largo_cm: Mapped[Decimal] = mapped_column(Numeric(7, 1))
    ancho_cm: Mapped[Decimal] = mapped_column(Numeric(7, 1))
    alto_cm: Mapped[Decimal] = mapped_column(Numeric(7, 1))
    volumen_m3: Mapped[Decimal] = mapped_column(
        Numeric(10, 4),
        Computed("round(largo_cm * ancho_cm * alto_cm / 1000000.0, 4)", persisted=True),
    )
    # Peso unitario en rango (CT-003): min <= estimado <= max
    peso_min_kg: Mapped[Decimal | None] = mapped_column(Numeric(9, 2))
    peso_estimado_kg: Mapped[Decimal] = mapped_column(Numeric(9, 2))
    peso_max_kg: Mapped[Decimal | None] = mapped_column(Numeric(9, 2))
    requiere_2_personas: Mapped[bool] = mapped_column(Boolean, server_default="false")
    # De dónde sale el dato: "dato de ejemplo", "medición P4", ficha del fabricante…
    fuente: Mapped[str] = mapped_column(String(120), server_default="dato de ejemplo")
    # False si P4 lo quitó del JSON: no se borra (cotizaciones viejas lo citan), solo deja de usarse.
    activo: Mapped[bool] = mapped_column(Boolean, server_default="true")

    tipo_servicio: Mapped[TipoServicio] = relationship(back_populates="items")


class Vehiculo(Base):
    __tablename__ = "vehiculos"
    __table_args__ = (
        CheckConstraint("capacidad_m3 > 0 AND carga_util_kg > 0", name="capacidad_positiva"),
        CheckConstraint(
            "largo_interior_cm > 0 AND ancho_interior_cm > 0 AND alto_interior_cm > 0",
            name="dimensiones_positivas",
        ),
        CheckConstraint("tarifa_base >= 0 AND tarifa_km >= 0", name="tarifas_no_negativas"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    codigo: Mapped[str] = mapped_column(String(40), unique=True)
    nombre: Mapped[str] = mapped_column(String(80))
    largo_interior_cm: Mapped[Decimal] = mapped_column(Numeric(7, 1))
    ancho_interior_cm: Mapped[Decimal] = mapped_column(Numeric(7, 1))
    alto_interior_cm: Mapped[Decimal] = mapped_column(Numeric(7, 1))
    capacidad_m3: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    # Carga útil, no peso bruto vehicular
    carga_util_kg: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    tarifa_base: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    tarifa_km: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    ayudantes_base: Mapped[int] = mapped_column(Integer)
    # Orden de tamaño: el cálculo elige el primero que alcance.
    orden: Mapped[int] = mapped_column(Integer)
    activo: Mapped[bool] = mapped_column(Boolean, server_default="true")
    fuente: Mapped[str] = mapped_column(String(120), server_default="dato de ejemplo")


class Tarifa(Base):
    """Parámetros de precio por tipo de servicio. Ningún número de tarifa vive en el código."""

    __tablename__ = "tarifas"
    __table_args__ = (
        CheckConstraint(
            "margen_volumen >= 0 AND rango_bajo >= 0 AND rango_alto >= 0", name="margenes_no_negativos"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tipo_servicio_id: Mapped[int] = mapped_column(
        ForeignKey("tipos_servicio.id", ondelete="CASCADE"), unique=True
    )
    moneda: Mapped[str] = mapped_column(String(3), server_default="USD")
    costo_ayudante: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    costo_piso_sin_elevador: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    tarifa_kg: Mapped[Decimal] = mapped_column(Numeric(10, 4), server_default="0")
    factor_servicio: Mapped[Decimal] = mapped_column(Numeric(5, 2), server_default="1")
    margen_volumen: Mapped[Decimal] = mapped_column(Numeric(4, 3), server_default="0.15")
    rango_bajo: Mapped[Decimal] = mapped_column(Numeric(4, 3), server_default="0.10")
    rango_alto: Mapped[Decimal] = mapped_column(Numeric(4, 3), server_default="0.15")
    redondeo: Mapped[Decimal] = mapped_column(Numeric(10, 2), server_default="10")
    # Multiplicador del precio por tipo de acceso: {"normal": 1.0, "dificil": 1.25}
    factores_acceso: Mapped[dict[str, float]] = mapped_column(
        JSONB, server_default='{"normal": 1.0}'
    )

    tipo_servicio: Mapped[TipoServicio] = relationship(back_populates="tarifa")
