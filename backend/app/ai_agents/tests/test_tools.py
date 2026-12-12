from app.ai_agents.schemas.contrato import ObjetoInventario, OrigenDato
from app.ai_agents.tools import BackendTools, FakeBackendTools

T = FakeBackendTools()


def test_cumple_la_interfaz():
    herramientas: BackendTools = T
    assert herramientas.buscar_objeto("Televisor") is not None


def test_busquedas_del_catalogo_de_ejemplo():
    sofa = T.buscar_objeto("Sofá de tres plazas")
    assert sofa.id == "sofa-3-plazas" and sofa.medidas_cm == (210, 90, 85)
    assert (sofa.peso_unitario_kg.min, sofa.peso_unitario_kg.estimado, sofa.peso_unitario_kg.max) == (31.5, 45, 58.5)
    assert T.buscar_objeto("Mesa de comedor").id == "mesa-comedor-4"
    assert T.buscar_objeto("televisor").id == "television"
    assert T.buscar_objeto("Caja mediana").id == "caja-mediana"
    assert T.buscar_objeto("Caja cerrada").id == "caja-mediana"


def test_cajas_por_contenido():
    assert T.buscar_objeto("Caja", "cajas", "ropa").id == "caja-mediana-ropa"
    assert T.buscar_objeto("caja con libros").id == "caja-mediana-libros"
    assert T.buscar_objeto("Caja", "cajas", "utensilios de cocina").id == "caja-mediana-cocina"
    assert T.buscar_objeto("Caja", "cajas", "herramientas") is None  # no está en el subconjunto: no se inventa


def test_objeto_sin_coincidencia_devuelve_none():
    assert T.buscar_objeto("Piano de cola") is None
    assert T.buscar_objeto("") is None
    assert T.buscar_objeto("Televisor", tipo_servicio="otro") is None


def test_enriquecer_sin_coincidencia_no_inventa_y_pide_revision():
    r = T.enriquecer_objeto(ObjetoInventario(nombre="Piano de cola", cantidad=1))
    assert r.medidas_cm is None and r.peso_unitario_kg is None
    assert r.origen_medidas is OrigenDato.DESCONOCIDO and r.origen_peso is OrigenDato.DESCONOCIDO
    assert r.requiere_revision is True and r.catalogo_id is None


def test_caja_cerrada_peso_desconocido_y_medidas_de_catalogo():
    r = T.enriquecer_objeto(ObjetoInventario(nombre="Caja cerrada", categoria="cajas", cantidad=5))
    assert r.catalogo_id == "caja-mediana" and r.medidas_cm == (50, 40, 40)
    assert r.origen_medidas is OrigenDato.CATALOGO
    assert r.peso_unitario_kg is None and r.origen_peso is OrigenDato.DESCONOCIDO  # null, nunca 0
    assert r.requiere_revision is True


def test_caja_con_contenido_conocido_usa_peso_de_catalogo():
    r = T.enriquecer_objeto(ObjetoInventario(nombre="Caja", categoria="cajas", cantidad=2, contenido="ropa"))
    assert r.catalogo_id == "caja-mediana-ropa" and r.peso_unitario_kg.estimado == 9
    assert r.origen_peso is OrigenDato.CATALOGO


def test_enriquecer_no_pisa_datos_del_usuario():
    from app.ai_agents.schemas.contrato import PesoRango

    o = ObjetoInventario(
        nombre="Televisor", peso_unitario_kg=PesoRango(estimado=25), origen_peso=OrigenDato.USUARIO
    )
    r = T.enriquecer_objeto(o)
    assert r.peso_unitario_kg.estimado == 25 and r.origen_peso is OrigenDato.USUARIO
    assert r.origen_medidas is OrigenDato.CATALOGO
