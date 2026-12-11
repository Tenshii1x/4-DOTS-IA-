"""Reglas de cálculo (CT-005) con datos fijos, y el cálculo integrado al confirmar."""

from decimal import Decimal
from pathlib import Path

import pytest

from app.config import get_settings
from app.errors import AppError
from app.schemas.contrato import ObjetoInventario, SolicitudCotizacion, Traslado
from app.seed import cargar
from app.services import calculo
from app.services import cotizaciones as servicio
from app.services.calculo import ReferenciaCatalogo, TarifaDatos, VehiculoDatos

D = Decimal

# Datos fijos (iguales al seed de muestra) para que las pruebas no cambien si P4 edita el seed.
VEHICULOS = [
    VehiculoDatos("camioneta", "Camioneta", (D(300), D(180), D(170)), D(9), D(1500), D(900), D(18), 1),
    VehiculoDatos("camion-3-5", "Camión 3.5 t", (D(450), D(220), D(210)), D(20), D(3500), D(1800), D(28), 2),
    VehiculoDatos("rabon", "Rabón", (D(700), D(240), D(240)), D(40), D(8000), D(3500), D(40), 3),
]
TARIFA = TarifaDatos(
    moneda="MXN",
    costo_ayudante=D(450),
    costo_piso_sin_elevador=D(150),
    tarifa_kg=D(0),
    factor_servicio=D(1),
    margen_volumen=D("0.15"),
    rango_bajo=D("0.10"),
    rango_alto=D("0.15"),
    redondeo=D(50),
    factores_acceso={"normal": D(1), "restringido": D("1.1")},
)
CATALOGO = {
    "sofa-3-plazas": ReferenciaCatalogo(peso_max_kg=D("58.5"), requiere_2_personas=True),
    "caja-mediana": ReferenciaCatalogo(peso_max_kg=D(30), requiere_2_personas=False),
}
TRASLADO = Traslado(origen="A", destino="B", distancia_km=20, piso_origen=2)


def objeto(nombre, medidas, cantidad=1, peso=None, catalogo_id=None) -> ObjetoInventario:
    return ObjetoInventario(
        nombre=nombre,
        cantidad=cantidad,
        catalogo_id=catalogo_id,
        medidas_cm=medidas,
        origen_medidas="catalogo" if medidas else "desconocido",
        peso_unitario_kg=peso,
        origen_peso="catalogo" if peso else "desconocido",
    )


SOFA = objeto(
    "Sofá 3 plazas", (210, 90, 85), peso={"min": 31.5, "estimado": 45, "max": 58.5}, catalogo_id="sofa-3-plazas"
)
CAJAS_ROPA = objeto("Caja con ropa", (50, 40, 40), cantidad=10, peso={"estimado": 9, "max": 12})


def calcular(inventario, traslado=TRASLADO, tarifa=TARIFA):
    return calculo.calcular(inventario, traslado, VEHICULOS, tarifa, CATALOGO)


# --- Reglas -----------------------------------------------------------------------


def test_mudanza_completa_con_numeros_exactos():
    r = calcular([SOFA, CAJAS_ROPA])

    assert r.motivos == []
    assert r.volumen_m3 == D("2.4065")  # 1.6065 del sofá + 10 × 0.08 de cajas
    assert r.volumen_con_margen_m3 == D("2.767475")  # margen de 15 % una sola vez
    assert r.peso_estimado_kg == D(135)
    assert r.peso_maximo_estimado_kg == D("178.5")
    assert r.vehiculo.codigo == "camioneta"
    assert r.ayudantes == 2  # el sofá es de dos personas
    # 900 base + 20 km × 18 + 2 × 450 ayudantes + 2 pisos × 150 = 2460
    assert r.desglose["subtotal"] == D(2460)
    assert (r.precio_min, r.precio_max) == (D(2200), D(2850))  # 2214 ↓50 y 2829 ↑50


def test_factor_de_acceso_multiplica_el_total():
    r = calcular([SOFA, CAJAS_ROPA], TRASLADO.model_copy(update={"acceso": "restringido"}))

    assert r.desglose["total"] == D("2706.0")
    assert (r.precio_min, r.precio_max) == (D(2400), D(3150))


def test_tarifa_por_kg_para_materiales():
    tarifa = TarifaDatos(**{**TARIFA.__dict__, "tarifa_kg": D("0.35")})
    bultos = objeto("Bulto de cemento", (60, 40, 12), cantidad=20, peso={"estimado": 50})

    r = calcular([bultos], tarifa=tarifa)

    assert r.desglose["peso"] == D("350.00")


def test_peso_desconocido_acotado_por_el_catalogo_no_bloquea():
    cajas_cerradas = objeto("Caja mediana", (50, 40, 40), cantidad=5, catalogo_id="caja-mediana")

    r = calcular([SOFA, cajas_cerradas])

    assert r.motivos == []
    assert r.peso_estimado_kg is None  # no se inventa
    assert r.peso_maximo_estimado_kg is None
    assert r.vehiculo.codigo == "camioneta"
    assert r.precio_min is not None


def test_peso_desconocido_sin_cota_pasa_a_revision():
    misterio = objeto("Bulto sin identificar", (80, 60, 60))

    r = calcular([SOFA, misterio])

    assert r.requiere_revision
    assert "Falta el peso de: Bulto sin identificar" in r.motivos[0]
    assert r.vehiculo is None
    assert r.precio_min is None


def test_vehiculo_mas_grande_por_volumen():
    cajas = objeto("Caja", (50, 40, 40), cantidad=100, peso={"estimado": 5})  # 8 m³ → 9.2 con margen

    assert calcular([cajas]).vehiculo.codigo == "camion-3-5"


def test_vehiculo_mas_grande_por_peso_maximo():
    caja_fuerte = objeto("Caja fuerte", (60, 60, 80), peso={"estimado": 1200, "max": 1600})

    r = calcular([caja_fuerte])

    assert r.vehiculo.codigo == "camion-3-5"  # 1600 kg > 1500 de carga útil de la camioneta
    assert r.ayudantes == 2


def test_objeto_que_cabe_girado():
    tablero = objeto("Tablero", (100, 290, 50), peso={"estimado": 30})

    assert calcular([tablero]).vehiculo.codigo == "camioneta"


def test_objeto_que_no_cabe_en_ningun_vehiculo():
    varilla = objeto("Varilla de 12 m", (1200, 2, 2), peso={"estimado": 11})

    r = calcular([varilla])

    assert r.motivos == ["No cabe en ningún vehículo: Varilla de 12 m"]


def test_ningun_vehiculo_alcanza():
    cajas = objeto("Caja", (50, 40, 40), cantidad=500, peso={"estimado": 5})  # 46 m³ con margen

    assert "Ningún vehículo alcanza" in calcular([cajas]).motivos[0]


def test_sin_distancia_da_vehiculo_pero_no_precio():
    r = calcular([SOFA], TRASLADO.model_copy(update={"distancia_km": None}))

    assert r.motivos == ["Falta la distancia del traslado"]
    assert r.vehiculo.codigo == "camioneta"
    assert r.precio_min is None


def test_acceso_sin_tarifa_pasa_a_revision():
    r = calcular([SOFA], TRASLADO.model_copy(update={"acceso": "helicoptero"}))

    assert r.motivos == ["El acceso 'helicoptero' no tiene tarifa"]


def test_faltan_medidas_o_inventario_vacio():
    sin_medidas = objeto("Bicicleta", None, peso={"estimado": 12})

    assert calcular([sin_medidas]).motivos[0] == "Faltan las medidas de: Bicicleta"
    assert calcular([]).motivos == ["El inventario está vacío"]


@pytest.mark.parametrize(
    ("cambios", "esperado"),
    [
        ({"piso_origen": 2, "piso_destino": 3}, 3),  # 5 pisos sin elevador: +1
        ({"piso_origen": 2, "piso_destino": 3, "elevador_destino": True}, 2),
        ({"piso_origen": 0, "piso_destino": 0}, 2),
    ],
)
def test_ayudantes_por_pisos_sin_elevador(cambios, esperado):
    assert calcular([SOFA], TRASLADO.model_copy(update=cambios)).ayudantes == esperado


def test_objeto_ligero_usa_los_ayudantes_del_vehiculo():
    lampara = objeto("Lámpara", (40, 40, 160), peso={"estimado": 8})

    assert calcular([lampara], TRASLADO.model_copy(update={"piso_origen": 0})).ayudantes == 1


# --- Integrado al flujo de la cotización -------------------------------------------


@pytest.fixture
def con_catalogo(db_session):
    cargar(db_session, Path(get_settings().seeds_dir))
    return db_session


def _cotizacion(db, **traslado) -> str:
    datos = {"origen": "A", "destino": "B", "distancia_km": 20, "piso_origen": 2, **traslado}
    return servicio.crear_cotizacion(db, SolicitudCotizacion(traslado=Traslado(**datos))).cotizacion_id


def test_confirmar_calcula_y_completa(con_catalogo):
    db = con_catalogo
    cotizacion_id = _cotizacion(db)

    estado = servicio.confirmar_inventario(db, cotizacion_id, [SOFA, CAJAS_ROPA])
    resultado = servicio.obtener_resultado(db, cotizacion_id)

    assert estado.estado == "completed"
    assert resultado.estado == "completed"
    assert resultado.volumen_m3 == pytest.approx(2.4065)
    assert resultado.vehiculo.id == "camioneta"
    assert resultado.ayudantes == 2
    assert resultado.precio.min <= resultado.precio.max
    assert resultado.precio.moneda == "MXN"
    assert resultado.pdf_url == f"/api/cotizaciones/{cotizacion_id}/pdf"
    assert resultado.caso_id.startswith("CASO-")
    assert len(resultado.inventario) == 2


def test_sin_distancia_queda_en_revision_manual(con_catalogo):
    db = con_catalogo
    cotizacion_id = _cotizacion(db, distancia_km=None)

    estado = servicio.confirmar_inventario(db, cotizacion_id, [SOFA])
    resultado = servicio.obtener_resultado(db, cotizacion_id)

    assert estado.estado == "manual_review"
    assert estado.motivo == "Falta la distancia del traslado"
    assert resultado.precio is None
    assert resultado.volumen_m3 == pytest.approx(1.6065)


def test_completar_la_distancia_y_reconfirmar(con_catalogo):
    db = con_catalogo
    cotizacion_id = _cotizacion(db, distancia_km=None)
    servicio.confirmar_inventario(db, cotizacion_id, [SOFA])

    servicio.actualizar_traslado(
        db, cotizacion_id, Traslado(origen="A", destino="B", distancia_km=15, piso_origen=2)
    )
    viejo = servicio.obtener_resultado(db, cotizacion_id)
    inventario = servicio.recuperar_estado(db, cotizacion_id).inventario
    estado = servicio.confirmar_inventario(db, cotizacion_id, inventario)

    assert viejo.volumen_m3 is None  # el resultado de la versión anterior no se muestra
    assert estado.estado == "completed"
    assert servicio.obtener_resultado(db, cotizacion_id).precio is not None


def test_recalcular_requiere_inventario_confirmado(con_catalogo):
    cotizacion_id = _cotizacion(con_catalogo)

    with pytest.raises(AppError) as error:
        servicio.calcular_cotizacion(con_catalogo, cotizacion_id)

    assert (error.value.status_code, error.value.codigo) == (409, "estado_incompatible")


def test_no_se_recalcula_una_cotizacion_completada(con_catalogo):
    cotizacion_id = _cotizacion(con_catalogo)
    servicio.confirmar_inventario(con_catalogo, cotizacion_id, [SOFA])

    with pytest.raises(AppError) as error:
        servicio.calcular_cotizacion(con_catalogo, cotizacion_id)

    assert error.value.status_code == 409


def test_recalcular_en_revision_manual(con_catalogo):
    cotizacion_id = _cotizacion(con_catalogo)
    misterio = objeto("Bulto sin identificar", (80, 60, 60))
    servicio.confirmar_inventario(con_catalogo, cotizacion_id, [SOFA, misterio])

    resultado = servicio.calcular_cotizacion(con_catalogo, cotizacion_id)

    assert resultado.estado == "manual_review"
    assert "Bulto sin identificar" in resultado.motivo


def test_resultado_por_http_con_precio_como_numero(client, con_catalogo):
    cotizacion_id = _cotizacion(con_catalogo)
    servicio.confirmar_inventario(con_catalogo, cotizacion_id, [SOFA, CAJAS_ROPA])

    cuerpo = client.get(f"/api/cotizaciones/{cotizacion_id}").json()

    assert cuerpo["estado"] == "completed"
    assert isinstance(cuerpo["precio"]["min"], float)
    assert cuerpo["vehiculo"]["id"] == "camioneta"
    assert "desglose" not in cuerpo
