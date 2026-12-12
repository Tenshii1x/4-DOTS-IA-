import json
from pathlib import Path

import pytest

from app.config import get_settings
from app.schemas.contrato import ObjetoInventario, OrigenDato
from app.seed import SeedItem, cargar
from app.services.catalogo import buscar_objeto, enriquecer_objeto, listar_catalogo
from app.services.texto import clave_busqueda


SEEDS = Path(get_settings().seeds_dir)


def _seed(archivo: str):
    """Lo que dice el JSON del seed: las pruebas no fijan datos que P4 puede cambiar."""
    return json.loads((SEEDS / archivo).read_text(encoding="utf-8"))


def _item_seed(codigo: str) -> dict:
    return next(i for i in _seed("catalogo_mudanza.json")["items"] if i["codigo"] == codigo)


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
    item = buscar_objeto(db_session, "sofá 3 plazas").model_dump()
    seed = _item_seed("sofa-3-plazas")
    largo, ancho, alto = seed["medidas_cm"]

    assert item["id"] == "sofa-3-plazas"
    assert item["medidas_cm"] == tuple(seed["medidas_cm"])
    assert item["peso_unitario_kg"] == seed["peso_unitario_kg"]
    assert item["fuente"] == seed["fuente"]
    assert item["volumen_m3"] == pytest.approx(largo * ancho * alto / 1_000_000, abs=1e-4)


def test_cada_objeto_se_encuentra_por_su_nombre(db_session):
    for tipo, archivo in (("mudanza", "catalogo_mudanza.json"), ("materiales", "catalogo_materiales.json")):
        for seed in _seed(archivo)["items"]:
            item = buscar_objeto(db_session, seed["nombre"], contenido=seed.get("contenido"), tipo_servicio=tipo)
            assert item is not None and item.id == seed["codigo"], (seed["nombre"], item and item.id)


def test_cada_sinonimo_lleva_a_un_objeto_que_lo_tiene(db_session):
    """Un sinónimo puede ser de varios objetos ("sofa"), pero nunca debe dar uno que no lo tenga."""
    for tipo, archivo in (("mudanza", "catalogo_mudanza.json"), ("materiales", "catalogo_materiales.json")):
        items = [SeedItem.model_validate(i) for i in _seed(archivo)["items"]]
        duenos: dict[str, set[str]] = {}
        for item in items:
            for clave in item.sinonimos_normalizados():
                duenos.setdefault(clave, set()).add(item.codigo)
        for item in items:
            for sinonimo in item.sinonimos:
                encontrado = buscar_objeto(db_session, sinonimo, contenido=item.contenido, tipo_servicio=tipo)
                assert encontrado is not None, (item.codigo, sinonimo)
                assert encontrado.id in duenos[clave_busqueda(sinonimo)], (item.codigo, sinonimo, encontrado.id)


@pytest.mark.parametrize("nombre", ["sofa en u", "sillon en u", "sofa grande en u", "rinconera en u"])
def test_la_forma_en_u_distingue_el_sofa(db_session, nombre):
    assert buscar_objeto(db_session, nombre).id == "sofa-seccional-u"


@pytest.mark.parametrize(
    ("texto", "clave"),
    [
        ("Caja de libros", "caja libros"),
        ("Sofá en U", "sofa u"),
        ("Varilla 3/8", "varilla 3/8"),
        ("de la", "de la"),  # solo palabras vacías: no se vacía
        ("¿?", ""),
        ("", ""),
    ],
)
def test_clave_busqueda(texto, clave):
    assert clave_busqueda(texto) == clave


# --- enriquecer_objeto --------------------------------------------------------




@pytest.mark.parametrize("categoria", [None, "recamara", "Recámara", "sala"])
@pytest.mark.parametrize("nombre", ["cama de perro", "cama para perro", "cama de gato", "cama elastica"])
def test_un_nombre_que_el_catalogo_no_explica_entero_no_es_coincidencia_exacta(db_session, nombre, categoria):
    """Caso de AI-008: 'cama de perro' contiene el sinónimo 'cama', pero el catálogo no explica
    'perro'. La coincidencia queda parcial (el agente valida si es compatible); nunca 1.0,
    tampoco con la categoría."""
    encontrado = buscar_objeto(db_session, nombre, categoria)
    assert encontrado is None or encontrado.coincidencia <= 0.75


@pytest.mark.parametrize(
    "nombre", ["Sofá de cuero negro", "Televisor 4K de 55 pulgadas", "Sillas de madera blancas", "Mesa de comedor de madera"]
)
def test_numeros_medidas_material_y_color_no_bajan_la_coincidencia(db_session, nombre):
    encontrado = buscar_objeto(db_session, nombre)
    assert encontrado is not None and encontrado.coincidencia == 1.0


@pytest.mark.parametrize(
    ("nombre", "categoria", "esperado"),
    [
        ("Librero con libros", "sala", "librero"),
        ("Ropero con ropa", "recamara", "ropero"),
        ("Maleta con ropa", "otros", "maleta"),
        ("Mesa de cocina con 4 sillas", "cocina", "mesa-cocina"),
        ("caja de libros", None, "caja-mediana-libros"),
        ("Refrigerador Samsung", "cocina", "refrigerador-1-puerta"),
        ("Cama matrimonial con cabecera", "recamara", "cama-matrimonial"),
        ("Estufa de 4 quemadores", "cocina", "estufa"),
    ],
)
def test_palabras_de_mas_no_cambian_el_mejor_objeto(db_session, nombre, categoria, esperado):
    """Una palabra que el catálogo no explica baja la coincidencia, pero no hace que gane
    otro objeto (p. ej. una caja con ese contenido) ni deja el nombre sin coincidencia."""
    encontrado = buscar_objeto(db_session, nombre, categoria)
    assert encontrado is not None and encontrado.id == esperado


def test_la_coincidencia_parcial_ordena_el_listado(db_session):
    candidatos = listar_catalogo(db_session, q="cama de perro")
    assert candidatos[0].id == "cama-matrimonial"
    assert all(c.coincidencia <= 0.75 for c in candidatos)

def test_enriquecer_completa_desde_el_catalogo(db_session):
    objeto = enriquecer_objeto(db_session, ObjetoInventario(nombre="refri", cantidad=1))

    assert objeto.catalogo_id == buscar_objeto(db_session, "refri").id
    assert objeto.catalogo_id.startswith("refrigerador")
    assert objeto.origen_medidas is OrigenDato.CATALOGO
    assert objeto.origen_peso is OrigenDato.CATALOGO
    assert objeto.medidas_cm == tuple(_item_seed(objeto.catalogo_id)["medidas_cm"])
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

    seed = sorted(_seed("vehiculos.json"), key=lambda v: v["orden"])

    assert [v["id"] for v in vehiculos] == [v["codigo"] for v in seed]
    assert [v["capacidad_m3"] for v in vehiculos] == sorted(v["capacidad_m3"] for v in vehiculos)
    assert vehiculos[0]["dimensiones_interiores_cm"] == seed[0]["dimensiones_interiores_cm"]
    assert isinstance(vehiculos[0]["tarifa_base"], float)



def test_enriquecer_con_coincidencia_parcial_pide_revision(db_session):
    """AI-008: los datos de la cama matrimonial no se guardan como seguros para una cama de perro."""
    objeto = ObjetoInventario(id="obj-001", grupo_id="recamara-1", nombre="Cama de perro", categoria="recamara", cantidad=1)
    enriquecido = enriquecer_objeto(db_session, objeto)
    assert enriquecido.catalogo_id == "cama-matrimonial"
    assert enriquecido.requiere_revision is True


def test_enriquecer_con_coincidencia_exacta_no_pide_revision(db_session):
    objeto = ObjetoInventario(id="obj-001", grupo_id="sala-1", nombre="Sofá de cuero negro", cantidad=1)
    assert enriquecer_objeto(db_session, objeto).requiere_revision is False


@pytest.mark.parametrize("nombre", ["Mesa de herramientas", "Mueble de cocina", "Bolsa de ropa", "Cajonera de herramientas"])
def test_el_contenido_solo_suma_si_el_nombre_es_una_caja(db_session, nombre):
    encontrado = buscar_objeto(db_session, nombre)
    assert encontrado is None or encontrado.categoria != "cajas"


@pytest.mark.parametrize("nombre", ["Madera", "Tres", "55 pulgadas"])
def test_un_nombre_sin_palabras_propias_no_es_coincidencia_exacta(db_session, nombre):
    encontrado = buscar_objeto(db_session, nombre)
    assert encontrado is None or encontrado.coincidencia < 1
