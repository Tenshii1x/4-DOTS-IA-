from pathlib import Path

import pytest

from app.config import get_settings
from app.schemas.contrato import ObjetoInventario, OrigenDato
from app.seed import cargar
from app.services.catalogo import buscar_objeto, enriquecer_objeto


@pytest.fixture(autouse=True)
def catalogo_cargado(db_session):
    """Carga los seeds dentro de la transacción de la prueba (se revierte al final)."""
    cargar(db_session, Path(get_settings().seeds_dir))


# --- buscar_objeto (CT-003) ---------------------------------------------------


@pytest.mark.parametrize(
    ("nombre", "esperado"),
    [
        ("Sofá 3 plazas", "sofa-3-plazas"),
        ("sofá", "sofa-3-plazas"),
        ("sillón gris de tres plazas", "sofa-3-plazas"),
        ("refrigerador de 2 puertas", "refrigerador-2-puertas"),
        ("refri", "refrigerador-1-puerta"),
        ("TV", "television"),
        ("televisión de 50 pulgadas", "television"),
        ("clóset", "ropero"),
        ("mesa de centro", "mesa-centro"),
        ("cama matrimonial", "cama-matrimonial"),
        ("lavadora automática", "lavadora"),
        ("caja", "caja-mediana"),
        ("caja de libros", "caja-mediana-libros"),
    ],
)
def test_buscar_objeto_encuentra_el_mejor(db_session, nombre, esperado):
    item = buscar_objeto(db_session, nombre)

    assert item is not None
    assert item.id == esperado
    assert 0 < item.coincidencia <= 1


def test_buscar_objeto_usa_el_contenido_de_la_caja(db_session):
    item = buscar_objeto(db_session, "caja", categoria="cajas", contenido="Ropa")

    assert item.id == "caja-mediana-ropa"
    assert item.peso_unitario_kg.estimado == 9


def test_buscar_objeto_sin_coincidencia_devuelve_none(db_session):
    assert buscar_objeto(db_session, "piano de cola") is None
    assert buscar_objeto(db_session, "   ") is None


def test_buscar_objeto_respeta_el_tipo_de_servicio(db_session):
    item = buscar_objeto(db_session, "bulto de cemento", tipo_servicio="materiales")

    assert item.id == "bulto-cemento-50"
    assert buscar_objeto(db_session, "bulto de cemento", tipo_servicio="mudanza") is None


def test_item_tiene_formato_ct003(db_session):
    item = buscar_objeto(db_session, "sofá").model_dump()

    assert item["medidas_cm"] == (210, 90, 85)
    assert item["peso_unitario_kg"] == {"min": 31.5, "estimado": 45, "max": 58.5}
    assert item["fuente"] == "dato de ejemplo"
    assert item["volumen_m3"] == pytest.approx(1.6065, abs=1e-4)


# --- enriquecer_objeto --------------------------------------------------------


def test_enriquecer_completa_desde_el_catalogo(db_session):
    objeto = enriquecer_objeto(db_session, ObjetoInventario(nombre="refri", cantidad=1))

    assert objeto.catalogo_id == "refrigerador-1-puerta"
    assert objeto.origen_medidas is OrigenDato.CATALOGO
    assert objeto.origen_peso is OrigenDato.CATALOGO
    assert objeto.medidas_cm == (65, 60, 150)
    assert objeto.requiere_revision is False


def test_enriquecer_no_pisa_lo_que_corrigio_el_usuario(db_session):
    corregido = ObjetoInventario(
        nombre="sofá",
        medidas_cm=(180, 85, 80),
        origen_medidas=OrigenDato.USUARIO,
    )

    objeto = enriquecer_objeto(db_session, corregido)

    assert objeto.medidas_cm == (180, 85, 80)
    assert objeto.origen_medidas is OrigenDato.USUARIO
    assert objeto.origen_peso is OrigenDato.CATALOGO


def test_enriquecer_caja_cerrada_no_inventa_el_peso(db_session):
    objeto = enriquecer_objeto(db_session, ObjetoInventario(nombre="caja mediana", cantidad=5))

    assert objeto.catalogo_id == "caja-mediana"
    assert objeto.medidas_cm == (50, 40, 40)
    assert objeto.peso_unitario_kg is None
    assert objeto.origen_peso is OrigenDato.DESCONOCIDO
    assert objeto.requiere_revision is True


def test_enriquecer_caja_cerrada_descarta_el_peso_de_la_ia(db_session):
    con_peso_ia = ObjetoInventario(
        nombre="caja mediana",
        cantidad=5,
        peso_unitario_kg={"estimado": 12},
        origen_peso="estimacion_ia",
    )

    objeto = enriquecer_objeto(db_session, con_peso_ia)

    assert objeto.peso_unitario_kg is None
    assert objeto.origen_peso is OrigenDato.DESCONOCIDO
    assert objeto.requiere_revision is True


def test_enriquecer_caja_cerrada_conserva_el_peso_del_usuario(db_session):
    pesada_por_el_usuario = ObjetoInventario(
        nombre="caja mediana",
        cantidad=5,
        peso_unitario_kg={"estimado": 14},
        origen_peso="usuario",
    )

    objeto = enriquecer_objeto(db_session, pesada_por_el_usuario)

    assert objeto.peso_unitario_kg.estimado == 14
    assert objeto.origen_peso is OrigenDato.USUARIO


def test_enriquecer_sin_coincidencia_pide_revision(db_session):
    objeto = enriquecer_objeto(db_session, ObjetoInventario(nombre="piano de cola"))

    assert objeto.catalogo_id is None
    assert objeto.requiere_revision is True


# --- Endpoints ----------------------------------------------------------------


def test_tipos_servicio(client):
    respuesta = client.get("/api/tipos-servicio")

    assert respuesta.status_code == 200
    assert {t["codigo"] for t in respuesta.json()} >= {"mudanza", "materiales"}


def test_listar_catalogo_y_filtrar_por_categoria(client):
    todos = client.get("/api/catalogo").json()
    cajas = client.get("/api/catalogo", params={"categoria": "cajas"}).json()

    assert len(todos) >= 15
    assert cajas and all(item["categoria"] == "cajas" for item in cajas)


def test_listar_catalogo_con_busqueda_ordena_por_parecido(client):
    resultados = client.get("/api/catalogo", params={"q": "refrigerador"}).json()

    assert resultados[0]["id"].startswith("refrigerador")
    assert resultados[0]["coincidencia"] >= resultados[-1]["coincidencia"]


def test_tipo_servicio_inexistente_responde_404(client):
    respuesta = client.get("/api/catalogo", params={"tipo_servicio": "cohetes"})

    assert respuesta.status_code == 404
    assert respuesta.json()["error"]["codigo"] == "tipo_servicio_no_encontrado"


def test_buscar_por_http(client):
    encontrado = client.get("/api/catalogo/buscar", params={"nombre": "clóset"})
    sin_match = client.get("/api/catalogo/buscar", params={"nombre": "piano de cola"})

    assert encontrado.json()["id"] == "ropero"
    assert sin_match.status_code == 200
    assert sin_match.json() is None


def test_enriquecer_por_http(client):
    respuesta = client.post(
        "/api/catalogo/enriquecer",
        json={"objetos": [{"nombre": "sofá", "cantidad": 1}, {"nombre": "caja", "cantidad": 3}]},
    )

    objetos = respuesta.json()["objetos"]
    assert respuesta.status_code == 200
    assert objetos[0]["catalogo_id"] == "sofa-3-plazas"
    assert objetos[1]["requiere_revision"] is True


def test_vehiculos_ordenados_por_tamano(client):
    vehiculos = client.get("/api/vehiculos").json()

    assert [v["id"] for v in vehiculos] == ["camioneta", "camion-3-5", "rabon"]
    assert vehiculos[0]["dimensiones_interiores_cm"] == [302, 190, 185]
    assert isinstance(vehiculos[0]["tarifa_base"], float)
