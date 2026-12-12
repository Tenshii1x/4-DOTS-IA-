"""AI-010.B: tarifas EXPERIMENTALES del hackathon (viaje privado) con las seeds reales, sobre la transacción que se revierte.

Estructura (database/seeds): 60 / 90 / 135 / 180 USD de base por vehículo, 15 km incluidos, USD 1.25 / 1.75 / 2.25 / 3.00 por km adicional,
ayudante adicional 20, piso sin elevador 5. La base incluye conductor, los ayudantes_base del vehículo y los primeros 15 km. No son precios
comerciales definitivos: las referencias (USD 43–90) son orientación del MVP, no una tarifa regional oficial.
"""

from pathlib import Path

import pytest

from app.config import get_settings
from app.schemas.contrato import ObjetoInventario, SolicitudCotizacion, Traslado
from app.seed import cargar
from app.services import casos
from app.services import cotizaciones as servicio
from app.services import pdf

MINIMO_PRIVADO = 60


@pytest.fixture
def db(db_session):
    cargar(db_session, Path(get_settings().seeds_dir))
    return db_session


def obj(nombre="Bulto", medidas=(60, 40, 40), cantidad=1, peso_max=20) -> ObjetoInventario:
    return ObjetoInventario(nombre=nombre, cantidad=cantidad, medidas_cm=medidas, origen_medidas="usuario",
                            peso_unitario_kg={"min": None, "estimado": peso_max / 2, "max": peso_max}, origen_peso="usuario")


def cotizar(db, inventario, **traslado):
    datos = dict(origen="Origen de prueba", destino="Destino de prueba", distancia_km=12, piso_origen=0, piso_destino=0, acceso="normal")
    datos.update(traslado)
    cid = servicio.crear_cotizacion(db, SolicitudCotizacion(traslado=Traslado(**datos))).cotizacion_id
    servicio.confirmar_inventario(db, cid, inventario)
    return cid, servicio.obtener_resultado(db, cid)


def rango(r):
    return (float(r.precio.min), float(r.precio.max))


def cuerpo_desglose(db, cid):
    return {k: float(v) for k, v in servicio.cargar(db, cid).resultado["desglose"].items() if isinstance(v, (str, int, float))}


# A, B, C: flete pequeño con el vehículo menor ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("km,esperado,adicionales", [(12, (60, 70), 0), (15, (60, 70), 0), (20, (60, 80), 5)])
def test_a_b_c_flete_pequeno_no_baja_de_60_y_cobra_solo_los_km_sobre_15(db, km, esperado, adicionales):
    cid, r = cotizar(db, [obj()], distancia_km=km)
    assert r.estado == "completed" and r.vehiculo.id == "camioneta" and r.ayudantes == 1
    assert rango(r) == esperado and rango(r)[0] >= MINIMO_PRIVADO
    d = cuerpo_desglose(db, cid)
    assert d["base_vehiculo"] == 60 and d["km_adicionales"] == adicionales and d["distancia"] == adicionales * 1.25
    assert d["ayudantes"] == 0 and d["ayudantes_cobrados"] == 0  # el ayudante base ya va en la tarifa: no se cobra dos veces


# D, E: vehículo mediano y grande ---------------------------------------------------------------------------------------------------


def test_d_carga_mediana_usa_el_camion_de_15_pies_con_su_tarifa(db):
    cid, r = cotizar(db, [obj("Bultos grandes", (200, 100, 100), cantidad=6, peso_max=40)])  # 12 m³ (13.8 con margen): no cabe en 10.6 m³
    assert r.vehiculo.id == "camion-3-5" and r.ayudantes == 2
    assert rango(r) == (90, 110) and cuerpo_desglose(db, cid)["base_vehiculo"] == 90  # 90 base (2 ayudantes y 15 km incluidos): 81 ↓ 80 → mínimo 90; 103.5 ↑ 110


def test_e_carga_grande_usa_el_rabon_con_su_tarifa(db):
    cid, r = cotizar(db, [obj("Bultos grandes", (200, 100, 100), cantidad=15, peso_max=40)])  # 30 m³ (34.5 con margen)
    assert r.vehiculo.id == "rabon" and r.ayudantes == 3
    assert rango(r) == (135, 160) and cuerpo_desglose(db, cid)["base_vehiculo"] == 135


# F, G: ayudantes adicionales y acceso ----------------------------------------------------------------------------------------------


def test_f_los_ayudantes_adicionales_se_cobran_aparte_y_una_sola_vez(db):
    # pieza de 2 personas (≥ 50 kg) → 2 ayudantes; 3 pisos sin elevador (1 + 2) → +1 = 3. La camioneta incluye 1: se cobran 2 × 20.
    cid, r = cotizar(db, [obj("Pieza pesada", (150, 60, 60), peso_max=60)], piso_origen=1, piso_destino=2)
    assert r.vehiculo.id == "camioneta" and r.ayudantes == 3
    d = cuerpo_desglose(db, cid)
    assert (d["ayudantes_cobrados"], d["ayudantes"], d["pisos_sin_elevador"]) == (2, 40, 15)
    assert d["subtotal"] == 60 + 40 + 15 and rango(r) == (100, 140)  # 115 → −10 % = 103.5 ↓ 100; +15 % = 132.25 ↑ 140


def test_g_acceso_dificil_multiplica_el_total_y_el_minimo_privado_se_conserva(db):
    cid, r = cotizar(db, [obj()], acceso="dificil")
    assert cuerpo_desglose(db, cid)["total"] == 75 and rango(r) == (60, 90) and rango(r)[0] >= MINIMO_PRIVADO  # 60 × 1.25; 67.5 ↓ 60; 86.25 ↑ 90


# H, I: revisión manual -------------------------------------------------------------------------------------------------------------


def test_h_sin_distancia_no_hay_precio_y_queda_en_revision_manual(db):
    cid = servicio.crear_cotizacion(db, SolicitudCotizacion(traslado=Traslado(origen="O", destino="D"))).cotizacion_id
    servicio.confirmar_inventario(db, cid, [obj()])
    r = servicio.obtener_resultado(db, cid)
    assert r.estado == "manual_review" and r.precio is None and "distancia" in (r.motivo or "").lower()


def test_i_precio_manual_del_negocio_se_conserva_tal_cual_y_el_pdf_lo_dice(db):
    from app.schemas.cotizacion import ResolucionRevision

    cid = servicio.crear_cotizacion(db, SolicitudCotizacion(traslado=Traslado(origen="O", destino="D"))).cotizacion_id
    servicio.confirmar_inventario(db, cid, [obj()])
    servicio.resolver_revision(db, cid, ResolucionRevision(decision="precio_manual", nota="prueba AI-010.B",
                               precio_manual={"vehiculo_id": "camioneta", "ayudantes": 1, "precio_min": 55, "precio_max": 75}))
    r = servicio.obtener_resultado(db, cid)
    assert rango(r) == (55, 75)  # el negocio manda: la regla del mínimo de 60 es del cálculo automático, no de un precio fijado por personas
    html = pdf.construir_html(casos._datos_pdf(servicio.cargar(db, cid).caso))
    assert "Precio definido por el negocio después de revisar la solicitud." in html and "Estimación preliminar" not in html


# J: coherencia entre API, PDF y seguimiento ----------------------------------------------------------------------------------------


def test_j_el_mismo_precio_en_la_respuesta_el_pdf_y_el_seguimiento(client, db):
    cid, r = cotizar(db, [obj()], distancia_km=20)
    html = pdf.construir_html(casos._datos_pdf(servicio.cargar(db, cid).caso))
    assert f"${rango(r)[0]:,.2f} – ${rango(r)[1]:,.2f} USD" in html
    seguimiento = client.get(r.seguimiento_url).json()
    assert (seguimiento["precio"]["min"], seguimiento["precio"]["max"]) == rango(r)
    assert client.get(f"/api/cotizaciones/{cid}").json()["precio"]["min"] == rango(r)[0]
    assert "Estimación preliminar basada en la información proporcionada" in html  # precio automático


@pytest.mark.parametrize("vehiculo,base", [("camioneta", 60), ("camion-3-5", 90), ("rabon", 135), ("camion-plataforma", 180)])
def test_las_tarifas_de_las_seeds_son_las_acordadas_y_ninguna_base_baja_de_60(db, vehiculo, base):
    from sqlalchemy import select

    from app.models import Vehiculo

    v = db.scalar(select(Vehiculo).where(Vehiculo.codigo == vehiculo))
    assert float(v.tarifa_base) == base and base >= MINIMO_PRIVADO
