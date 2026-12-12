"""Respuestas del catálogo de objetos y vehículos (CT-003)."""

from pydantic import BaseModel, Field

from app.models import CatalogoItem, TipoServicio, Vehiculo
from app.schemas.contrato import Dinero, MedidasCm, ObjetoInventario, PesoRango


class TipoServicioOut(BaseModel):
    codigo: str
    nombre: str
    modo_tarifa: str

    @classmethod
    def desde_modelo(cls, tipo: TipoServicio) -> "TipoServicioOut":
        return cls(codigo=tipo.codigo, nombre=tipo.nombre, modo_tarifa=tipo.modo_tarifa)


class ItemCatalogo(BaseModel):
    id: str = Field(description="Código estable del objeto, p. ej. 'sofa-3-plazas'.")
    nombre: str
    categoria: str
    contenido: str | None = None
    medidas_cm: MedidasCm
    volumen_m3: float
    peso_unitario_kg: PesoRango
    requiere_2_personas: bool
    fuente: str
    coincidencia: float | None = Field(
        default=None, description="0–1, qué tan parecido es al nombre buscado (solo en búsquedas)."
    )

    @classmethod
    def desde_modelo(cls, item: CatalogoItem, coincidencia: float | None = None) -> "ItemCatalogo":
        return cls(
            id=item.codigo,
            nombre=item.nombre,
            categoria=item.categoria,
            contenido=item.contenido,
            medidas_cm=(float(item.largo_cm), float(item.ancho_cm), float(item.alto_cm)),
            volumen_m3=float(item.volumen_m3),
            peso_unitario_kg=PesoRango(
                min=float(item.peso_min_kg) if item.peso_min_kg is not None else None,
                estimado=float(item.peso_estimado_kg),
                max=float(item.peso_max_kg) if item.peso_max_kg is not None else None,
            ),
            requiere_2_personas=item.requiere_2_personas,
            fuente=item.fuente,
            coincidencia=coincidencia,
        )


class VehiculoCatalogo(BaseModel):
    id: str
    nombre: str
    dimensiones_interiores_cm: MedidasCm
    capacidad_m3: float
    carga_util_kg: float
    tarifa_base: Dinero
    tarifa_km: Dinero
    ayudantes_base: int
    fuente: str

    @classmethod
    def desde_modelo(cls, vehiculo: Vehiculo) -> "VehiculoCatalogo":
        return cls(
            id=vehiculo.codigo,
            nombre=vehiculo.nombre,
            dimensiones_interiores_cm=(
                float(vehiculo.largo_interior_cm),
                float(vehiculo.ancho_interior_cm),
                float(vehiculo.alto_interior_cm),
            ),
            capacidad_m3=float(vehiculo.capacidad_m3),
            carga_util_kg=float(vehiculo.carga_util_kg),
            tarifa_base=vehiculo.tarifa_base,
            tarifa_km=vehiculo.tarifa_km,
            ayudantes_base=vehiculo.ayudantes_base,
            fuente=vehiculo.fuente,
        )


class SolicitudEnriquecer(BaseModel):
    tipo_servicio: str = Field(default="mudanza", pattern=r"^[a-z_]+$")
    objetos: list[ObjetoInventario] = Field(min_length=1, max_length=200)


class RespuestaEnriquecer(BaseModel):
    objetos: list[ObjetoInventario]
