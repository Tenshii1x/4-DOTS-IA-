"""Reglas de cálculo de CT-005, como funciones puras (sin BD) y con Decimal.

Ningún precio vive aquí: tarifas y vehículos llegan como datos (tablas `tarifas` y
`vehiculos`, editables por P4 en database/seeds). Lo único fijo son los criterios
operativos de ayudantes, documentados abajo.

Reglas:
1. Volumen = Σ cantidad × largo × ancho × alto; el margen (15 %) se aplica una sola vez.
2. Peso estimado y máximo solo si se conocen todos los pesos (si no, quedan null).
   Para elegir vehículo se usa el peso conservador: el máximo de cada objeto y, si un
   peso es desconocido, el máximo del catálogo para ese objeto. Sin esa cota no se
   puede asegurar la carga útil → revisión manual.
3. Vehículo = el más chico que cumple volumen con margen, peso conservador y en el que
   cabe cada objeto por sus dimensiones interiores (se permite girarlo).
4. Ayudantes = los del vehículo; mínimo 2 si hay una pieza de dos personas; +1 con
   3 o más pisos sin elevador en total.
5. Precio = (base del vehículo + km adicionales × tarifa_km + ayudantes cobrados + pisos sin
   elevador + kg × tarifa_kg) × factor de servicio × factor de acceso; rango [−rango_bajo,
   +rango_alto] redondeado hacia afuera al múltiplo de `redondeo`.
   AI-010.B (tarifas experimentales del hackathon, viaje privado): la base incluye el conductor, los
   `ayudantes_base` del vehículo y los primeros `km_incluidos`; solo se cobran los km por encima y
   los ayudantes por encima de `ayudantes_base` (nunca dos veces). El límite inferior del rango
   no baja de la base del vehículo: un servicio privado nunca se cotiza por debajo de su mínimo.
6. Cualquier dato crítico faltante deja el precio en null y el motivo en `motivos`.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal

from app.schemas.contrato import ObjetoInventario, Traslado

CM3_POR_M3 = Decimal(1_000_000)
# Criterios operativos (no son precios):
PESO_DOS_PERSONAS_KG = Decimal(50)  # una pieza de 50 kg o más se carga entre dos
PISOS_PARA_AYUDANTE_EXTRA = 3  # pisos sin elevador (origen + destino) que suman un ayudante
MAX_AYUDANTES = 6

Medidas = tuple[Decimal, Decimal, Decimal]


@dataclass(frozen=True)
class VehiculoDatos:
    codigo: str
    nombre: str
    dimensiones_cm: Medidas
    capacidad_m3: Decimal
    carga_util_kg: Decimal
    tarifa_base: Decimal
    tarifa_km: Decimal
    ayudantes_base: int
    km_incluidos: Decimal = Decimal(0)  # km cubiertos por la base (AI-010.B); 0 = se cobra todo el recorrido


@dataclass(frozen=True)
class TarifaDatos:
    moneda: str
    costo_ayudante: Decimal
    costo_piso_sin_elevador: Decimal
    tarifa_kg: Decimal
    factor_servicio: Decimal
    margen_volumen: Decimal
    rango_bajo: Decimal
    rango_alto: Decimal
    redondeo: Decimal
    factores_acceso: dict[str, Decimal]
    ayudantes_base_incluidos: bool = False  # AI-010.B: la base ya incluye los `ayudantes_base`; solo se cobran los adicionales


@dataclass(frozen=True)
class ReferenciaCatalogo:
    """Lo que el catálogo sabe de un objeto aunque el inventario no traiga su peso."""

    peso_max_kg: Decimal | None
    requiere_2_personas: bool


@dataclass
class Calculo:
    moneda: str
    volumen_m3: Decimal | None = None
    volumen_con_margen_m3: Decimal | None = None
    peso_estimado_kg: Decimal | None = None
    peso_maximo_estimado_kg: Decimal | None = None
    vehiculo: VehiculoDatos | None = None
    ayudantes: int | None = None
    precio_min: Decimal | None = None
    precio_max: Decimal | None = None
    desglose: dict[str, Decimal] = field(default_factory=dict)
    motivos: list[str] = field(default_factory=list)

    @property
    def requiere_revision(self) -> bool:
        return bool(self.motivos)


def calcular(
    inventario: list[ObjetoInventario],
    traslado: Traslado,
    vehiculos: list[VehiculoDatos],
    tarifa: TarifaDatos,
    catalogo: dict[str, ReferenciaCatalogo],
) -> Calculo:
    """Aplica las reglas. `vehiculos` va del más chico al más grande."""
    resultado = Calculo(moneda=tarifa.moneda)
    if not inventario:
        resultado.motivos.append("El inventario está vacío")
        return resultado

    sin_medidas = [o.nombre for o in inventario if o.medidas_cm is None]
    if sin_medidas:
        resultado.motivos.append(f"Faltan las medidas de: {_lista(sin_medidas)}")
    else:
        resultado.volumen_m3 = volumen_total(inventario)
        resultado.volumen_con_margen_m3 = resultado.volumen_m3 * (1 + tarifa.margen_volumen)

    resultado.peso_estimado_kg, resultado.peso_maximo_estimado_kg = peso_total(inventario)
    peso_para_vehiculo, sin_cota = peso_conservador(inventario, catalogo)
    if sin_cota:
        resultado.motivos.append(
            f"Falta el peso de: {_lista(sin_cota)}; sin él no se puede asegurar la carga útil"
        )

    if resultado.volumen_con_margen_m3 is not None and not sin_cota:
        vehiculo, motivo = elegir_vehiculo(
            vehiculos, resultado.volumen_con_margen_m3, peso_para_vehiculo, inventario
        )
        if vehiculo is None:
            resultado.motivos.append(motivo)
        else:
            resultado.vehiculo = vehiculo
            resultado.ayudantes = calcular_ayudantes(vehiculo, inventario, catalogo, traslado)

    if traslado.distancia_km is None:
        resultado.motivos.append("Falta la distancia del traslado")
    factor_acceso = tarifa.factores_acceso.get(traslado.acceso)
    if factor_acceso is None:
        resultado.motivos.append(f"El acceso '{traslado.acceso}' no tiene tarifa")
    if tarifa.tarifa_kg > 0 and resultado.peso_estimado_kg is None:
        resultado.motivos.append("La tarifa es por kg y falta el peso de algún objeto")

    if resultado.motivos or resultado.vehiculo is None:
        return resultado

    resultado.precio_min, resultado.precio_max, resultado.desglose = calcular_precio(
        resultado.vehiculo,
        tarifa,
        traslado,
        resultado.ayudantes,
        resultado.peso_estimado_kg,
        factor_acceso,
    )
    return resultado


# --- Reglas -----------------------------------------------------------------------


def volumen_total(inventario: Iterable[ObjetoInventario]) -> Decimal:
    total = Decimal(0)
    for objeto in inventario:
        largo, ancho, alto = _medidas(objeto)
        total += objeto.cantidad * largo * ancho * alto
    return total / CM3_POR_M3


def peso_total(inventario: Iterable[ObjetoInventario]) -> tuple[Decimal | None, Decimal | None]:
    """(estimado, máximo) del inventario, o (None, None) si falta algún peso."""
    estimado = maximo = Decimal(0)
    for objeto in inventario:
        peso = objeto.peso_unitario_kg
        if peso is None:
            return None, None
        estimado += objeto.cantidad * _d(peso.estimado)
        maximo += objeto.cantidad * _d(peso.max if peso.max is not None else peso.estimado)
    return estimado, maximo


def peso_conservador(
    inventario: Iterable[ObjetoInventario], catalogo: dict[str, ReferenciaCatalogo]
) -> tuple[Decimal, list[str]]:
    """Peso para elegir vehículo y los objetos cuyo peso no se puede acotar."""
    total = Decimal(0)
    sin_cota: list[str] = []
    for objeto in inventario:
        unitario = _peso_max_unitario(objeto, catalogo)
        if unitario is None:
            sin_cota.append(objeto.nombre)
        else:
            total += objeto.cantidad * unitario
    return total, sin_cota


def cabe(medidas: Medidas, interior: Medidas) -> bool:
    """El objeto cabe si, girándolo, cada lado entra en el lado correspondiente del interior."""
    return all(o <= v for o, v in zip(sorted(medidas, reverse=True), sorted(interior, reverse=True)))


def elegir_vehiculo(
    vehiculos: list[VehiculoDatos],
    volumen_m3: Decimal,
    peso_kg: Decimal,
    inventario: list[ObjetoInventario],
) -> tuple[VehiculoDatos | None, str | None]:
    for vehiculo in vehiculos:
        if (
            volumen_m3 <= vehiculo.capacidad_m3
            and peso_kg <= vehiculo.carga_util_kg
            and all(cabe(_medidas(o), vehiculo.dimensiones_cm) for o in inventario)
        ):
            return vehiculo, None
    no_caben = [
        o.nombre for o in inventario if not any(cabe(_medidas(o), v.dimensiones_cm) for v in vehiculos)
    ]
    if no_caben:
        return None, f"No cabe en ningún vehículo: {_lista(no_caben)}"
    return None, (
        f"Ningún vehículo alcanza {volumen_m3.quantize(Decimal('0.01'))} m³ "
        f"y {peso_kg.quantize(Decimal('1'))} kg"
    )


def pisos_sin_elevador(traslado: Traslado) -> int:
    origen = 0 if traslado.elevador_origen else traslado.piso_origen
    destino = 0 if traslado.elevador_destino else traslado.piso_destino
    return origen + destino


def calcular_ayudantes(
    vehiculo: VehiculoDatos,
    inventario: Iterable[ObjetoInventario],
    catalogo: dict[str, ReferenciaCatalogo],
    traslado: Traslado,
) -> int:
    ayudantes = vehiculo.ayudantes_base
    if any(_es_de_dos_personas(o, catalogo) for o in inventario):
        ayudantes = max(ayudantes, 2)
    if pisos_sin_elevador(traslado) >= PISOS_PARA_AYUDANTE_EXTRA:
        ayudantes += 1
    return min(ayudantes, MAX_AYUDANTES)


def calcular_precio(
    vehiculo: VehiculoDatos,
    tarifa: TarifaDatos,
    traslado: Traslado,
    ayudantes: int,
    peso_estimado_kg: Decimal | None,
    factor_acceso: Decimal,
) -> tuple[Decimal, Decimal, dict[str, Decimal]]:
    km_adicionales = max(Decimal(0), _d(traslado.distancia_km) - vehiculo.km_incluidos)
    cobrados = max(0, ayudantes - vehiculo.ayudantes_base) if tarifa.ayudantes_base_incluidos else ayudantes
    partes = {
        "base_vehiculo": vehiculo.tarifa_base,
        "distancia": km_adicionales * vehiculo.tarifa_km,
        "ayudantes": cobrados * tarifa.costo_ayudante,
        "pisos_sin_elevador": pisos_sin_elevador(traslado) * tarifa.costo_piso_sin_elevador,
        "peso": (peso_estimado_kg or Decimal(0)) * tarifa.tarifa_kg,
    }
    subtotal = sum(partes.values(), Decimal(0))
    total = subtotal * tarifa.factor_servicio * factor_acceso
    minimo = max(Decimal(0), _redondear(total * (1 - tarifa.rango_bajo), tarifa.redondeo, ROUND_FLOOR))
    maximo = _redondear(total * (1 + tarifa.rango_alto), tarifa.redondeo, ROUND_CEILING)
    minimo = max(minimo, vehiculo.tarifa_base)  # mínimo del servicio privado: el rango no baja de la base del vehículo
    maximo = max(maximo, minimo)
    desglose = {
        **partes,
        "km_adicionales": km_adicionales,
        "ayudantes_cobrados": Decimal(cobrados),
        "subtotal": subtotal,
        "factor_servicio": tarifa.factor_servicio,
        "factor_acceso": factor_acceso,
        "total": total,
    }
    return minimo, maximo, desglose


# --- Internos ---------------------------------------------------------------------


def _d(valor: float | int | Decimal) -> Decimal:
    """float → Decimal sin arrastrar el error binario (45.1 y no 45.100000000000001...)."""
    return valor if isinstance(valor, Decimal) else Decimal(str(valor))


def _medidas(objeto: ObjetoInventario) -> Medidas:
    largo, ancho, alto = objeto.medidas_cm
    return _d(largo), _d(ancho), _d(alto)


def _peso_max_unitario(objeto: ObjetoInventario, catalogo: dict[str, ReferenciaCatalogo]) -> Decimal | None:
    peso = objeto.peso_unitario_kg
    if peso is not None:
        return _d(peso.max if peso.max is not None else peso.estimado)
    referencia = catalogo.get(objeto.catalogo_id) if objeto.catalogo_id else None
    return referencia.peso_max_kg if referencia else None


def _es_de_dos_personas(objeto: ObjetoInventario, catalogo: dict[str, ReferenciaCatalogo]) -> bool:
    referencia = catalogo.get(objeto.catalogo_id) if objeto.catalogo_id else None
    if referencia is not None and referencia.requiere_2_personas:
        return True
    unitario = _peso_max_unitario(objeto, catalogo)
    return unitario is not None and unitario >= PESO_DOS_PERSONAS_KG


def _redondear(valor: Decimal, paso: Decimal, modo: str) -> Decimal:
    return (valor / paso).to_integral_value(rounding=modo) * paso


def _lista(nombres: list[str]) -> str:
    return ", ".join(dict.fromkeys(nombres))
