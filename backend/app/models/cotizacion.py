"""Estado persistente de una cotización (CT-001, CT-002 y CT-004).

Una cotización se puede pausar y reanudar: todo lo que el agente sabe vive aquí,
no en memoria. Los IDs públicos (COT-…, obj-001, act-001) son cadenas
opacas; los asigna el servidor. obj-/act- solo valen dentro de su cotización.
"""

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.models.catalogo import TipoServicio

if TYPE_CHECKING:
    from app.models.caso import Caso

ESTADOS = (
    "awaiting_images",
    "analyzing",
    "awaiting_information",
    "awaiting_confirmation",
    "manual_review",
    "calculating",
    "completed",
    "failed",
)
ORIGENES = ("catalogo", "estimacion_ia", "usuario", "desconocido")
TIPOS_ACCION = (
    "otra_fotografia",
    "confirmar_contenido",
    "confirmar_peso",
    "confirmar_medidas",
    "confirmar_cantidad",
)
# Un grupo nunca está en calculating ni completed: esos son de la cotización entera.
ESTADOS_GRUPO = tuple(e for e in ESTADOS if e not in ("calculating", "completed"))
MAX_INTENTOS_USUARIO = 2


def _en(valores: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in valores)


class Cotizacion(Base):
    __tablename__ = "cotizaciones"
    __table_args__ = (
        CheckConstraint(f"estado IN ({_en(ESTADOS)})", name="estado_valido"),
        CheckConstraint("version >= 1", name="version_positiva"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # ID público aleatorio de 128 bits: funciona como llave de acceso, no se puede adivinar.
    # Lo genera el servicio al crear la cotización. Para humanos (PDF, caso) usar `folio`.
    codigo: Mapped[str] = mapped_column(String(40), unique=True)
    # El MVP usa la empresa "demo"; nunca se toma del cliente.
    empresa_id: Mapped[str] = mapped_column(String(40), server_default="demo", index=True)
    tipo_servicio_id: Mapped[int] = mapped_column(ForeignKey("tipos_servicio.id", ondelete="RESTRICT"))
    estado: Mapped[str] = mapped_column(String(30), server_default="awaiting_images", index=True)
    motivo: Mapped[str | None] = mapped_column(Text)
    # Traslado de CT-001 tal cual (origen, destino, distancia_km, pisos, elevadores, acceso).
    traslado: Mapped[dict] = mapped_column(JSONB)

    # Cualquier cambio al inventario o al traslado sube la versión; la confirmación
    # solo vale para la versión confirmada.
    version: Mapped[int] = mapped_column(Integer, server_default="1")
    confirmado_version: Mapped[int | None] = mapped_column(Integer)
    confirmado_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # Resultado del cálculo (CT-005); lo llena el bloque de cálculo.
    resultado: Mapped[dict | None] = mapped_column(JSONB)

    # Contadores para obj-NNN y act-NNN: nunca se reutiliza un ID borrado.
    contador_objetos: Mapped[int] = mapped_column(Integer, server_default="0")
    contador_acciones: Mapped[int] = mapped_column(Integer, server_default="0")

    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    tipo_servicio: Mapped[TipoServicio] = relationship()
    grupos: Mapped[list["Grupo"]] = relationship(
        back_populates="cotizacion", cascade="all, delete-orphan", order_by="Grupo.id"
    )
    items: Mapped[list["InventarioItem"]] = relationship(
        back_populates="cotizacion", cascade="all, delete-orphan", order_by="InventarioItem.id"
    )
    acciones: Mapped[list["Accion"]] = relationship(
        back_populates="cotizacion", cascade="all, delete-orphan", order_by="Accion.id"
    )
    # Se registra al completar (app.services.casos); None mientras tanto.
    caso: Mapped[Optional["Caso"]] = relationship(back_populates="cotizacion")
    revisiones: Mapped[list["RevisionManual"]] = relationship(
        back_populates="cotizacion", cascade="all, delete-orphan", order_by="RevisionManual.id"
    )

    @property
    def folio(self) -> str:
        """Número consecutivo legible para el PDF y el caso. Nunca se usa para buscar."""
        return f"{self.id:06d}"

    @property
    def confirmada(self) -> bool:
        return self.confirmado_version is not None and self.confirmado_version == self.version


class Grupo(Base):
    """Habitación o conjunto de objetos; máximo dos tomas del usuario por grupo."""

    __tablename__ = "grupos"
    __table_args__ = (
        UniqueConstraint("cotizacion_id", "grupo_id"),
        CheckConstraint(
            f"intentos_usuario BETWEEN 0 AND {MAX_INTENTOS_USUARIO}", name="intentos_usuario_rango"
        ),
        CheckConstraint("reintentos_tecnicos >= 0", name="reintentos_tecnicos_positivos"),
        CheckConstraint(f"estado IS NULL OR estado IN ({_en(ESTADOS_GRUPO)})", name="estado_grupo_valido"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cotizacion_id: Mapped[int] = mapped_column(ForeignKey("cotizaciones.id", ondelete="CASCADE"))
    grupo_id: Mapped[str] = mapped_column(String(60))
    intentos_usuario: Mapped[int] = mapped_column(Integer, server_default="0")
    # Un fallo del proveedor de IA no cuenta como toma del usuario.
    reintentos_tecnicos: Mapped[int] = mapped_column(Integer, server_default="0")
    # Estado del análisis de este grupo (NULL = aún sin fotos). El de la cotización lo resume:
    # un grupo en análisis, fallido o en revisión manual no se pierde porque otro termine después.
    estado: Mapped[str | None] = mapped_column(String(30))
    motivo: Mapped[str | None] = mapped_column(Text)
    # Cuándo empezó el análisis en curso: si el proceso muere a media llamada, el grupo no
    # se queda en analyzing para siempre (ver cotizaciones.liberar_analisis_vencidos).
    analizando_desde: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    cotizacion: Mapped[Cotizacion] = relationship(back_populates="grupos")


class InventarioItem(Base):
    """Una línea del inventario con los campos de ObjetoInventario (CT-002)."""

    __tablename__ = "inventario_items"
    __table_args__ = (
        UniqueConstraint("cotizacion_id", "codigo"),
        CheckConstraint("cantidad BETWEEN 1 AND 500", name="cantidad_rango"),
        CheckConstraint(f"origen_medidas IN ({_en(ORIGENES)})", name="origen_medidas_valido"),
        CheckConstraint(f"origen_peso IN ({_en(ORIGENES)})", name="origen_peso_valido"),
        # Medidas: las tres o ninguna, y null si y solo si el origen es desconocido.
        CheckConstraint("num_nulls(largo_cm, ancho_cm, alto_cm) IN (0, 3)", name="medidas_completas"),
        CheckConstraint(
            "(largo_cm IS NULL) = (origen_medidas = 'desconocido')", name="medidas_coherentes"
        ),
        CheckConstraint(
            "(peso_estimado_kg IS NULL) = (origen_peso = 'desconocido')", name="peso_coherente"
        ),
        CheckConstraint(
            "(peso_min_kg IS NULL OR peso_min_kg <= peso_estimado_kg)"
            " AND (peso_max_kg IS NULL OR peso_max_kg >= peso_estimado_kg)",
            name="peso_rango_valido",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cotizacion_id: Mapped[int] = mapped_column(ForeignKey("cotizaciones.id", ondelete="CASCADE"), index=True)
    codigo: Mapped[str] = mapped_column(String(20))
    # Null: línea agregada a mano por el usuario, sin foto.
    grupo_id: Mapped[str | None] = mapped_column(String(60))
    # Código del catálogo como referencia (no FK: el catálogo puede cambiar después).
    catalogo_id: Mapped[str | None] = mapped_column(String(80))  # igual que catalogo_items.codigo
    nombre: Mapped[str] = mapped_column(String(120))
    categoria: Mapped[str | None] = mapped_column(String(60))
    cantidad: Mapped[int] = mapped_column(Integer, server_default="1")
    largo_cm: Mapped[Decimal | None] = mapped_column(Numeric(7, 1))
    ancho_cm: Mapped[Decimal | None] = mapped_column(Numeric(7, 1))
    alto_cm: Mapped[Decimal | None] = mapped_column(Numeric(7, 1))
    origen_medidas: Mapped[str] = mapped_column(String(20), server_default="desconocido")
    contenido: Mapped[str | None] = mapped_column(String(200))
    peso_min_kg: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    peso_estimado_kg: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    peso_max_kg: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    origen_peso: Mapped[str] = mapped_column(String(20), server_default="desconocido")
    requiere_revision: Mapped[bool] = mapped_column(Boolean, server_default="false")

    cotizacion: Mapped[Cotizacion] = relationship(back_populates="items")


class Accion(Base):
    """Pregunta o pedido de evidencia que el agente le hace al usuario (CT-002/CT-004)."""

    __tablename__ = "acciones"
    __table_args__ = (
        UniqueConstraint("cotizacion_id", "codigo"),
        CheckConstraint(f"tipo IN ({_en(TIPOS_ACCION)})", name="tipo_valido"),
        CheckConstraint("cardinality(metodos_permitidos) >= 1", name="metodos_no_vacios"),
        CheckConstraint("resuelta OR resuelta_en IS NULL", name="resuelta_coherente"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cotizacion_id: Mapped[int] = mapped_column(ForeignKey("cotizaciones.id", ondelete="CASCADE"), index=True)
    codigo: Mapped[str] = mapped_column(String(20))
    grupo_id: Mapped[str] = mapped_column(String(60))
    # Código obj-NNN; null en acciones de grupo como "otra_fotografia".
    objeto_id: Mapped[str | None] = mapped_column(String(20))
    tipo: Mapped[str] = mapped_column(String(30))
    pregunta: Mapped[str] = mapped_column(String(500))
    metodos_permitidos: Mapped[list[str]] = mapped_column(ARRAY(String(20)))
    bloquea_cotizacion: Mapped[bool] = mapped_column(Boolean, server_default="true")
    resuelta: Mapped[bool] = mapped_column(Boolean, server_default="false")
    # Respuesta del usuario tal cual (metodo, descripcion, peso…), para auditoría.
    respuesta: Mapped[dict | None] = mapped_column(JSONB)
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    resuelta_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    cotizacion: Mapped[Cotizacion] = relationship(back_populates="acciones")


DECISIONES_REVISION = ("recalcular", "precio_manual")


class RevisionManual(Base):
    """Cada vez que el negocio resuelve una revisión manual (historial: no se reescribe)."""

    __tablename__ = "revisiones_manuales"
    __table_args__ = (
        CheckConstraint(f"decision IN ({_en(DECISIONES_REVISION)})", name="decision_valida"),
        CheckConstraint(f"estado_resultante IN ({_en(ESTADOS)})", name="estado_resultante_valido"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cotizacion_id: Mapped[int] = mapped_column(ForeignKey("cotizaciones.id", ondelete="CASCADE"), index=True)
    decision: Mapped[str] = mapped_column(String(30))
    # Interna: nunca va al cliente (ni al PDF ni a las rutas públicas).
    nota: Mapped[str] = mapped_column(Text)
    motivo_previo: Mapped[str | None] = mapped_column(Text)
    estado_resultante: Mapped[str] = mapped_column(String(30))
    version: Mapped[int] = mapped_column(Integer)
    revisado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    cotizacion: Mapped[Cotizacion] = relationship(back_populates="revisiones")


OPERACIONES_IDEMPOTENTES = ("analizar", "responder", "confirmar")


class SolicitudIdempotente(Base):
    """Respuesta guardada de una acción del cliente que trajo Idempotency-Key.

    Si el cliente reintenta la misma acción (se cortó la red y no supo si llegó), recibe
    la misma respuesta en vez de repetirla: no gasta otra foto del grupo, no vuelve a
    llamar a la IA y no falla porque la pregunta ya estaba respondida.
    """

    __tablename__ = "solicitudes_idempotentes"
    __table_args__ = (
        CheckConstraint(f"operacion IN ({_en(OPERACIONES_IDEMPOTENTES)})", name="operacion_valida"),
    )

    cotizacion_id: Mapped[int] = mapped_column(
        ForeignKey("cotizaciones.id", ondelete="CASCADE"), primary_key=True
    )
    clave: Mapped[str] = mapped_column(String(100), primary_key=True)
    operacion: Mapped[str] = mapped_column(String(20))
    # sha256 de lo que se pidió: la misma llave con otra petición es un error del cliente.
    huella: Mapped[str] = mapped_column(String(64))
    # NULL = la acción sigue en curso: un reintento con la misma llave espera (409) en vez de repetirla.
    respuesta: Mapped[dict | None] = mapped_column(JSONB)
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
