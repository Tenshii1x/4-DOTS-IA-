"""AI-009.A: tablas PROPIAS de P1 (`ai_*`). No duplican el inventario ni las acciones, que siguen en las tablas de P2
(`inventario_items`, `acciones`, `grupos`, `consumo_ia`): aquí solo se guarda lo que P2 no modela.

- `ai_estados_grupo`: el `EstadoGrupo` del agente (tomas con su huella, respuestas, datos que dijo la persona, coincidencias con el
  catálogo…) para recuperar el análisis tras reiniciar el backend. Una fila por (cotización, grupo).
- `ai_operaciones`: una fila por petición de análisis aceptada. Es el registro de idempotencia (clave + huella), de la reserva atómica
  de fotografías y de llamadas reales, y del resultado externo desconocido. `UNIQUE (cotizacion_id, clave)` es lo que impide dos
  ejecuciones de la misma operación aunque haya varios procesos o reinicios.
"""

from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.ai_agents.operacion import ESTADOS_OPERACION
from app.db import Base


class AIEstadoGrupo(Base):
    __tablename__ = "ai_estados_grupo"
    __table_args__ = (UniqueConstraint("cotizacion_id", "grupo_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cotizacion_id: Mapped[int] = mapped_column(ForeignKey("cotizaciones.id", ondelete="CASCADE"), index=True)
    grupo_id: Mapped[str] = mapped_column(String(60))
    estado: Mapped[dict] = mapped_column(JSONB)  # `EstadoGrupo.model_dump(mode="json")`
    # Objetos (códigos obj-NNN) cuyo enriquecimiento con el catálogo quedó pendiente porque PostgreSQL falló: solo ellos se reintentan.
    reenriquecer: Mapped[list] = mapped_column(JSONB, server_default="[]")
    version: Mapped[int] = mapped_column(Integer, server_default="1")
    actualizado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class AIOperacion(Base):
    __tablename__ = "ai_operaciones"
    __table_args__ = (
        UniqueConstraint("cotizacion_id", "clave"),
        UniqueConstraint("request_id"),
        CheckConstraint("estado IN (" + ", ".join(f"'{e}'" for e in ESTADOS_OPERACION) + ")", name="estado_valido"),
        CheckConstraint("llamadas_reservadas >= 0 AND (llamadas_realizadas IS NULL OR llamadas_realizadas >= 0)", name="llamadas_no_negativas"),
        Index("ix_ai_operaciones_grupo_estado", "cotizacion_id", "grupo_id", "estado"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cotizacion_id: Mapped[int] = mapped_column(ForeignKey("cotizaciones.id", ondelete="CASCADE"))
    grupo_id: Mapped[str] = mapped_column(String(60))
    clave: Mapped[str] = mapped_column(String(128))  # Idempotency-Key (o una generada por el servidor si el cliente no mandó ninguna)
    huella: Mapped[str] = mapped_column(String(64))  # sha256 de (cotización, grupo, acción, imagen)
    sha256_imagen: Mapped[str] = mapped_column(String(64))
    accion_id: Mapped[str | None] = mapped_column(String(20))
    estado: Mapped[str] = mapped_column(String(30))
    intento: Mapped[int | None] = mapped_column(Integer)  # toma del grupo que P2 asignó (1 o 2)
    proveedor: Mapped[str] = mapped_column(String(60))
    modelo: Mapped[str] = mapped_column(String(120))
    simulado: Mapped[bool] = mapped_column(Boolean)
    request_id: Mapped[str] = mapped_column(String(100))  # base del request_id de CT-006
    llamadas_reservadas: Mapped[int] = mapped_column(Integer, server_default="0")  # llamadas REALES apartadas del tope por cotización
    llamadas_realizadas: Mapped[int | None] = mapped_column(Integer)
    foto_contada: Mapped[bool] = mapped_column(Boolean, server_default="false")  # la foto está contada en P2 (se devuelve si falla)
    codigo_error: Mapped[str | None] = mapped_column(String(60))
    http_status: Mapped[int | None] = mapped_column(Integer)  # estado HTTP que se devolvió (se repite en la reproducción)
    respuesta: Mapped[dict | None] = mapped_column(JSONB)  # cuerpo devuelto (ResultadoAnalisis o error): se repite sin ejecutar nada
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    actualizado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
