"""AI-010: pruebas integrales A, B y D del cierre técnico (PostgreSQL desechable + proveedor Mock, sin red).

El escenario C (contenido de cajas) ya lo cubren, sin duplicarlos aquí, `test_integracion_mvp.py` (reparto explícito, peso manual, contenido
desconocido, COR-017: afirmativas, negadas/inciertas, mixto, «no sé», 13 cajas) y `tests/…/test_enriquecimiento.py` (aisladas).
Los datos del traslado son DE PRUEBA (Origen 1 / Destino 2); nada sale a la red y todo se borra al terminar.
"""

import pytest

pytest.importorskip("sqlalchemy", reason="SQLAlchemy no está instalado: ejecuta estas pruebas en el contenedor del backend")

from sqlalchemy import select  # noqa: E402

from app.config import Settings, get_settings  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Caso  # noqa: E402

from test_endpoint_analizar import cliente, contador_proveedor, cotizaciones_propias, enviar, estado_p2, id_interno, jpeg  # noqa: E402,F401
from test_integracion_mvp import (  # noqa: E402,F401
    accion_de, base, confirmar, con_distancia, flujo_completo, por_nombre, primera_foto, responder, sin_proveedores_en_responder, tablas_agente, total,
)

TOKEN_DE_PRUEBA = "token-de-prueba-ai010"


@pytest.fixture
def panel(cliente):
    app.dependency_overrides[get_settings] = lambda: Settings(panel_token=TOKEN_DE_PRUEBA)
    yield {"X-Panel-Token": TOKEN_DE_PRUEBA}
    app.dependency_overrides.pop(get_settings, None)


def test_a_cotizacion_completa_precio_vehiculo_ayudantes_pdf_caso_y_seguimiento(cliente, cotizaciones_propias, panel, sin_proveedores_en_responder):
    cot = cotizaciones_propias()  # POST /api/cotizaciones con traslado de PRUEBA
    estado = flujo_completo(cliente, cot)  # distancia + 1 foto + aclaraciones de cajas y de la mesa
    assert estado["acciones_pendientes"] == []
    mesa = [o for o in estado["inventario"] if o["catalogo_id"] == "mesa-comedor-6"]
    assert [o["nombre"] for o in mesa] == ["Mesa de comedor 6 personas"] and not any(o["nombre"] == "de 6 personas" for o in estado["inventario"])  # AI-010.B
    assert mesa[0]["id"] == "obj-002" and mesa[0]["cantidad"] == 1 and mesa[0]["origen_peso"] == "catalogo"
    r = confirmar(cliente, cot, estado["inventario"], clave="clave-ai010-a-0001")
    assert r.status_code == 200 and r.json()["estado"] == "completed", r.text
    res = cliente.get(f"/api/cotizaciones/{cot}").json()
    assert res["estado"] == "completed"
    assert res["precio"]["min"] > 0 and res["precio"]["max"] >= res["precio"]["min"] and res["precio"]["moneda"]
    assert res["vehiculo"]["id"] and isinstance(res["ayudantes"], int) and res["ayudantes"] >= 0
    assert res["volumen_m3"] > 0 and res["peso_estimado_kg"] > 0
    pdf = cliente.get(f"/api/cotizaciones/{cot}/pdf")
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf" and pdf.content.startswith(b"%PDF")
    seg = cliente.get(res["seguimiento_url"])
    assert seg.status_code == 200
    with SessionLocal() as db:
        caso = db.scalar(select(Caso).where(Caso.cotizacion_id == id_interno(cot)))
    assert caso is not None
    en_panel = cliente.get("/api/casos", headers=panel)
    assert en_panel.status_code == 200 and any(c["caso_id"] == res["caso_id"] for c in en_panel.json()), en_panel.text
    # confirmar de nuevo con la misma clave no crea otro caso
    assert confirmar(cliente, cot, estado["inventario"], clave="clave-ai010-a-0001").json() == r.json()
    assert sin_proveedores_en_responder == []


def test_b_dos_fotografias_del_mismo_grupo_consolidan_sin_duplicar_y_la_tercera_se_rechaza(cliente, cotizaciones_propias, contador_proveedor, monkeypatch):
    cot = cotizaciones_propias()
    a = primera_foto(cliente, cot, 40, grupo="sala")
    caja = next(o for o in a["objetos"] if o["nombre"] == "Caja cerrada")
    responder(cliente, cot, accion_de(a, "confirmar_contenido", caja["id"])["id"], descripcion="2 de ropa, 2 de libros y 1 de utensilios de cocina")
    antes = estado_p2(cliente, cot)["inventario"]
    sofa_id = por_nombre(antes, "Sofá de tres plazas")[0]["id"]
    assert total([o for o in antes if o["categoria"] == "cajas"]) == 5

    monkeypatch.setenv("AI_MOCK_SCENARIO", "sala_cajas_toma2_contenido")  # el mismo mueble y las mismas cajas, ahora con contenido visible
    r = enviar(cliente, cot, "sala", jpeg(41), clave="clave-ai010-b-0002")
    assert r.status_code == 200, r.text
    despues = estado_p2(cliente, cot)["inventario"]
    assert [o["id"] for o in por_nombre(despues, "Sofá de tres plazas")] == [sofa_id]  # el objeto compartido no se duplica y conserva su id
    assert total([o for o in despues if o["categoria"] == "cajas"]) == 5  # ni 5 + 5 ni 6
    assert {o["catalogo_id"] for o in despues if o["categoria"] == "cajas"} == {"caja-mediana-ropa", "caja-mediana-libros", "caja-mediana-cocina"}  # la aclaración sobrevive
    assert all(o["origen_peso"] in ("catalogo", "usuario") for o in despues if o["categoria"] == "cajas")
    assert {o["grupo_id"] for o in despues if o["id"] == sofa_id} == {"sala"}
    assert len(contador_proveedor) == 2  # una llamada (simulada) por fotografía
    r3 = enviar(cliente, cot, "sala", jpeg(42), clave="clave-ai010-b-0003")
    assert r3.status_code == 409 and r3.json()["error"]["codigo"] == "limite_de_fotos" and len(contador_proveedor) == 2


def test_d_revision_manual_sin_precio_inventado_y_resolucion_con_los_mecanismos_de_p2(cliente, cotizaciones_propias, panel):
    cot = cotizaciones_propias()
    a = primera_foto(cliente, cot, 50)  # sin distancia y con preguntas abiertas: no alcanza para cotizar
    r = confirmar(cliente, cot, a["objetos"], clave="clave-ai010-d-0001")
    assert r.status_code == 200 and r.json()["estado"] == "manual_review" and r.json()["motivo"], r.text
    res = cliente.get(f"/api/cotizaciones/{cot}").json()
    assert res.get("precio") is None and res.get("vehiculo") is None  # ningún precio ni vehículo inventados
    assert cliente.get(f"/api/cotizaciones/{cot}/pdf").status_code == 404
    assert cliente.post(f"/api/cotizaciones/{cot}/revision", json={"decision": "recalcular", "nota": "x"}).status_code == 401  # exige el panel
    veh = cliente.get("/api/vehiculos").json()
    assert veh, "el catálogo de vehículos debe estar sembrado"
    manual = {"decision": "precio_manual", "nota": "Precio fijado por el negocio (prueba AI-010)",
              "precio_manual": {"vehiculo_id": veh[0]["id"], "ayudantes": 2, "precio_min": 1500, "precio_max": 1800}}
    r2 = cliente.post(f"/api/cotizaciones/{cot}/revision", json=manual, headers=panel)
    assert r2.status_code == 200, r2.text
    fin = r2.json()["resultado"]
    assert fin["estado"] == "completed" and fin["vehiculo"]["id"] == veh[0]["id"] and fin["ayudantes"] == 2
    assert float(fin["precio"]["min"]) == 1500 and float(fin["precio"]["max"]) == 1800 and fin["pdf_url"] and fin["caso_id"]
    assert cliente.get(f"/api/cotizaciones/{cot}/pdf").status_code == 200
    hist = cliente.get(f"/api/cotizaciones/{cot}/revisiones", headers=panel).json()
    assert len(hist) == 1 and hist[0]["decision"] == "precio_manual"
    assert tablas_agente(cot)["estado"] in ("completed", "manual_review", "awaiting_confirmation")  # el agente no queda en un estado inexistente
