"""Carga database/seeds/*.json en la BD.

Es idempotente (upsert por código): corre en cada arranque del backend, así
P4 cambia medidas o precios en los JSON y basta con reiniciar. Nunca borra filas,
para no romper casos ya registrados que apunten a un objeto del catálogo: lo que P4
quita de un JSON queda con activo=false y deja de usarse (si vuelve, se reactiva).

Uso manual: docker compose exec backend python -m app.seed
"""

import json
import logging
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import SessionLocal
from app.models import CatalogoItem, Tarifa, TipoServicio, Vehiculo
from app.services.texto import clave_busqueda, normalizar

logger = logging.getLogger("seed")


class SeedModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SeedTipoServicio(SeedModel):
    codigo: str = Field(pattern=r"^[a-z_]+$")
    nombre: str
    modo_tarifa: Literal["volumen", "peso"] = "volumen"
    activo: bool = True


Positivo = Annotated[Decimal, Field(gt=0)]
# Mismos rangos que schemas/contrato.py (Longitud y Kilos): lo que entra al catálogo se puede devolver.
Medida = Annotated[Decimal, Field(ge=Decimal("0.1"), le=2000)]
Peso = Annotated[Decimal, Field(ge=Decimal("0.01"), le=5000)]


class SeedVehiculo(SeedModel):
    codigo: str = Field(pattern=r"^[a-z0-9-]+$")
    nombre: str
    dimensiones_interiores_cm: tuple[Medida, Medida, Medida]
    capacidad_m3: Decimal = Field(gt=0)
    carga_util_kg: Decimal = Field(gt=0)
    tarifa_base: Decimal = Field(ge=0)
    tarifa_km: Decimal = Field(ge=0)
    ayudantes_base: int = Field(ge=0)
    orden: int
    fuente: str = "dato de ejemplo"

    def fila(self) -> dict:
        largo, ancho, alto = self.dimensiones_interiores_cm
        return {
            **self.model_dump(exclude={"dimensiones_interiores_cm"}),
            "largo_interior_cm": largo,
            "ancho_interior_cm": ancho,
            "alto_interior_cm": alto,
            "activo": True,
        }


class SeedTarifa(SeedModel):
    tipo_servicio: str
    moneda: str = Field(default="USD", min_length=3, max_length=3)
    costo_ayudante: Decimal = Field(ge=0)
    costo_piso_sin_elevador: Decimal = Field(ge=0)
    tarifa_kg: Decimal = Field(default=Decimal("0"), ge=0)
    factor_servicio: Decimal = Field(default=Decimal("1"), gt=0)
    margen_volumen: Decimal = Field(default=Decimal("0.15"), ge=0)
    rango_bajo: Decimal = Field(default=Decimal("0.10"), ge=0, lt=1)
    rango_alto: Decimal = Field(default=Decimal("0.15"), ge=0)
    redondeo: Decimal = Field(default=Decimal("10"), gt=0)
    factores_acceso: dict[str, Positivo] = Field(default_factory=lambda: {"normal": Decimal("1")})

    @model_validator(mode="after")
    def _acceso_normal(self) -> "SeedTarifa":
        if "normal" not in self.factores_acceso:
            raise ValueError("factores_acceso debe incluir 'normal'")
        return self

    def fila(self, tipo_servicio_id: int) -> dict:
        fila = self.model_dump(exclude={"tipo_servicio"})
        fila["factores_acceso"] = {k: float(v) for k, v in self.factores_acceso.items()}
        fila["tipo_servicio_id"] = tipo_servicio_id
        return fila


class SeedPeso(SeedModel):
    min: Peso | None = None
    estimado: Peso
    max: Peso | None = None

    @model_validator(mode="after")
    def _orden(self) -> "SeedPeso":
        if self.min is not None and self.min > self.estimado:
            raise ValueError("peso_unitario_kg.min no puede ser mayor que estimado")
        if self.max is not None and self.max < self.estimado:
            raise ValueError("peso_unitario_kg.max no puede ser menor que estimado")
        return self


class SeedItem(SeedModel):
    codigo: str = Field(pattern=r"^[a-z0-9-]+$")
    nombre: str
    categoria: str
    contenido: str | None = None
    medidas_cm: tuple[Medida, Medida, Medida]
    peso_unitario_kg: SeedPeso
    requiere_2_personas: bool = False
    sinonimos: list[str] = Field(default_factory=list)
    fuente: str | None = None

    def sinonimos_normalizados(self) -> list[str]:
        vistos: dict[str, None] = {}
        for texto in [self.nombre, *self.sinonimos]:
            normalizado = clave_busqueda(texto)  # igual que la consulta de buscar_objeto
            if normalizado:
                vistos.setdefault(normalizado, None)
        return list(vistos)


    def fila(self, tipo_servicio_id: int, fuente_archivo: str) -> dict:
        largo, ancho, alto = self.medidas_cm
        return {
            "tipo_servicio_id": tipo_servicio_id,
            "codigo": self.codigo,
            "nombre": self.nombre,
            "categoria": self.categoria,
            "contenido": normalizar(self.contenido) if self.contenido else None,
            "sinonimos": self.sinonimos_normalizados(),
            "largo_cm": largo,
            "ancho_cm": ancho,
            "alto_cm": alto,
            "peso_min_kg": self.peso_unitario_kg.min,
            "peso_estimado_kg": self.peso_unitario_kg.estimado,
            "peso_max_kg": self.peso_unitario_kg.max,
            "requiere_2_personas": self.requiere_2_personas,
            "fuente": self.fuente or fuente_archivo,
            "activo": True,
        }


class SeedCatalogo(SeedModel):
    tipo_servicio: str
    fuente: str = "dato de ejemplo"
    nota: str | None = None
    items: list[SeedItem]

    @model_validator(mode="after")
    def _codigos_unicos(self) -> "SeedCatalogo":
        codigos = [item.codigo for item in self.items]
        repetidos = sorted({c for c in codigos if codigos.count(c) > 1})
        if repetidos:
            raise ValueError(f"códigos repetidos: {', '.join(repetidos)}")
        return self


def _leer(archivo: Path, modelo):
    try:
        datos = json.loads(archivo.read_text(encoding="utf-8"))
        if isinstance(datos, list):
            return [modelo.model_validate(fila) for fila in datos]
        return modelo.model_validate(datos)
    except (json.JSONDecodeError, ValidationError) as error:
        raise ValueError(f"Error en {archivo.name}: {error}") from error


def _upsert(db: Session, modelo, filas: list[dict], claves: list[str]) -> None:
    if not filas:
        return
    sentencia = insert(modelo).values(filas)
    columnas = {
        columna: sentencia.excluded[columna] for columna in filas[0] if columna not in claves
    }
    db.execute(sentencia.on_conflict_do_update(index_elements=claves, set_=columnas))


def _retirar(db: Session, modelo, *condiciones) -> None:
    """Desactiva lo que ya no está en el JSON (no lo borra)."""
    db.execute(update(modelo).where(*condiciones, modelo.activo).values(activo=False))


def cargar(db: Session, carpeta: Path) -> dict[str, int]:
    """Carga todos los seeds de la carpeta. No hace commit: lo decide quien llama."""
    tipos: list[SeedTipoServicio] = _leer(carpeta / "tipos_servicio.json", SeedTipoServicio)
    _upsert(db, TipoServicio, [t.model_dump() for t in tipos], ["codigo"])
    _retirar(db, TipoServicio, TipoServicio.codigo.not_in([t.codigo for t in tipos]))

    ids_tipo = {codigo: id_ for codigo, id_ in db.execute(select(TipoServicio.codigo, TipoServicio.id))}

    def id_tipo(codigo: str, archivo: str) -> int:
        if codigo not in ids_tipo:
            raise ValueError(f"Error en {archivo}: tipo_servicio '{codigo}' no está en tipos_servicio.json")
        return ids_tipo[codigo]

    vehiculos: list[SeedVehiculo] = _leer(carpeta / "vehiculos.json", SeedVehiculo)
    _upsert(db, Vehiculo, [v.fila() for v in vehiculos], ["codigo"])
    _retirar(db, Vehiculo, Vehiculo.codigo.not_in([v.codigo for v in vehiculos]))

    tarifas: list[SeedTarifa] = _leer(carpeta / "tarifas.json", SeedTarifa)
    filas_tarifa = [t.fila(id_tipo(t.tipo_servicio, "tarifas.json")) for t in tarifas]
    _upsert(db, Tarifa, filas_tarifa, ["tipo_servicio_id"])

    total_items = 0
    for archivo in sorted(carpeta.glob("catalogo_*.json")):
        catalogo: SeedCatalogo = _leer(archivo, SeedCatalogo)
        tipo_id = id_tipo(catalogo.tipo_servicio, archivo.name)
        filas_item = [item.fila(tipo_id, catalogo.fuente) for item in catalogo.items]
        _upsert(db, CatalogoItem, filas_item, ["tipo_servicio_id", "codigo"])
        _retirar(
            db,
            CatalogoItem,
            CatalogoItem.tipo_servicio_id == tipo_id,
            CatalogoItem.codigo.not_in([f["codigo"] for f in filas_item]),
        )
        total_items += len(filas_item)

    db.flush()
    return {
        "tipos_servicio": len(tipos),
        "vehiculos": len(vehiculos),
        "tarifas": len(tarifas),
        "catalogo_items": total_items,
    }


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s [seed] %(message)s")
    carpeta = Path(get_settings().seeds_dir)
    with SessionLocal() as db:
        resumen = cargar(db, carpeta)
        db.commit()
    logger.info("Seeds cargados desde %s: %s", carpeta, resumen)


if __name__ == "__main__":
    main()
