"""AI-008: el agente contra el catálogo REAL de P2 en PostgreSQL (Docker). SOLO LECTURA.

NO forman parte de la suite aislada (`experiments/ai/pytest.ini` las excluye): necesitan SQLAlchemy y la base de datos con las seeds
cargadas (66 artículos). Se ejecutan DENTRO del contenedor del backend, que ya trae su configuración:

    docker compose exec backend python -m pytest app/ai_agents/tests_postgres -q -p no:cacheprovider

Ninguna prueba escribe: cada una usa una conexión con transacción que se REVIERTE al terminar (patrón de `backend/tests/conftest.py`).
Si la base no responde o no tiene el catálogo, se OMITEN con el motivo (no fallan por el entorno). Sin llamadas a ninguna IA.
"""

import pytest

sqlalchemy = pytest.importorskip("sqlalchemy", reason="SQLAlchemy no está instalado: ejecuta estas pruebas en el contenedor del backend")

from sqlalchemy.orm import Session  # noqa: E402

from app.ai_agents import enriquecimiento as enr  # noqa: E402
from app.ai_agents import verificar_catalogo as vc  # noqa: E402
from app.ai_agents.schemas.contrato import ObjetoInventario, OrigenDato  # noqa: E402
from app.db import engine  # noqa: E402


@pytest.fixture
def db():
    try:
        conexion = engine.connect()
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"PostgreSQL no disponible: {type(exc).__name__}")
    transaccion = conexion.begin()
    sesion = Session(bind=conexion, join_transaction_mode="create_savepoint", expire_on_commit=False)
    try:
        from app.services.catalogo import listar_catalogo

        if len(listar_catalogo(sesion, limite=5)) == 0:
            pytest.skip("El catálogo está vacío: carga las seeds (P2) antes de probar")
        yield sesion
    finally:
        sesion.close()
        transaccion.rollback()
        conexion.close()


def linea(nombre: str, **kw) -> ObjetoInventario:
    return ObjetoInventario(id="obj-001", grupo_id="g", nombre=nombre, **kw)


def test_sofa_de_tres_plazas_es_exacto_y_trae_los_datos_del_catalogo(db):
    o, c = enr.enriquecer(linea("Sofá de tres plazas"), enr.AdaptadorCatalogoP2(db))
    assert (c.tipo, o.catalogo_id, o.origen_medidas, o.origen_peso) == ("exacta", "sofa-3-plazas", OrigenDato.CATALOGO, OrigenDato.CATALOGO)
    assert o.peso_unitario_kg.min <= o.peso_unitario_kg.estimado <= o.peso_unitario_kg.max


def test_sofa_generico_no_se_asume_de_tres_plazas(db):
    o, c = enr.enriquecer(linea("Sofá"), enr.AdaptadorCatalogoP2(db))
    assert c.tipo == "variante_ambigua" and o.catalogo_id is None and o.peso_unitario_kg is None and o.medidas_cm is None and len(c.candidatos) >= 2


def test_lampara_de_pie_y_televisor_existen_en_el_catalogo_real(db):
    a = enr.AdaptadorCatalogoP2(db)
    assert enr.enriquecer(linea("Lámpara de pie"), a)[0].catalogo_id == "lampara-pie"
    tv, c = enr.enriquecer(linea("Televisor"), a)
    assert tv.catalogo_id == "television" and c.tipo in enr.ACEPTADAS


def test_cajas_conservan_el_peso_desconocido_hasta_saber_el_contenido(db):
    a = enr.AdaptadorCatalogoP2(db)
    sin, _ = enr.enriquecer(linea("Caja cerrada"), a)
    assert sin.peso_unitario_kg is None and sin.origen_peso is OrigenDato.DESCONOCIDO and sin.medidas_cm is not None
    for contenido, sufijo in (("ropa", "-ropa"), ("libros", "-libros"), ("utensilios", "-cocina")):
        o, _ = enr.enriquecer(linea("Caja cerrada", contenido=contenido), a)
        assert o.catalogo_id and o.catalogo_id.endswith(sufijo) and o.origen_peso is OrigenDato.CATALOGO, contenido


def test_objeto_desconocido_y_aproximacion_incompatible_no_se_sustituyen(db):
    a = enr.AdaptadorCatalogoP2(db)
    for nombre in ("Pecera de 200 litros", "Cama de perro"):
        o, c = enr.enriquecer(linea(nombre), a)
        assert o.catalogo_id is None and o.peso_unitario_kg is None and o.medidas_cm is None, nombre


@pytest.mark.parametrize("nombre", ["Cama de perro", "Cama para mascotas", "Cama de gato", "Mesa de planchar", "Silla de ruedas", "Corral para perro"])
def test_nombres_que_comparten_palabras_con_otro_producto_no_se_asignan_aunque_p2_puntue_alto(db, nombre):
    """COR-010: `word_similarity` da 1,0 a una consulta que CONTIENE un alias («cama»); eso no es equivalencia."""
    a = enr.AdaptadorCatalogoP2(db)
    o, c = enr.enriquecer(linea(nombre), a)
    assert o.catalogo_id is None and o.medidas_cm is None and o.peso_unitario_kg is None and o.requiere_revision, (nombre, c.tipo, c.puntaje, c.motivo)
    assert c.tipo in ("incompatible", "sin_coincidencia", "variante_ambigua") and o.nombre == nombre


def test_los_alias_se_leen_de_la_tabla_real(db):
    a = enr.AdaptadorCatalogoP2(db)
    assert "cama doble" in a.sinonimos_de("cama-matrimonial") and a.sinonimos_de("no-existe") == []


def test_barrido_completo_de_nombres_y_alias(db):
    """COR-011: cada nombre/alias del catálogo real da SU artículo (o queda ambiguo si es genérico o compartido); jamás otro, y no basta con `null`."""
    r = vc.barrido(enr.AdaptadorCatalogoP2(db))
    assert r["total"] > 100 and r["incorrectos"] == [] and r["sin_resolver"] == [], r


@pytest.mark.parametrize("texto", ["aparador", "velador"])
def test_alias_compartidos_quedan_pendientes_de_aclaracion(db, texto):
    o, c = enr.enriquecer(linea(texto), enr.AdaptadorCatalogoP2(db))
    assert c.tipo == "variante_ambigua" and o.catalogo_id is None and o.peso_unitario_kg is None and len(c.candidatos) >= 2 and o.nombre == texto


@pytest.mark.parametrize("texto,codigo", [
    ("Caja chica con cosas varias", "caja-chica-varios"), ("caja chica de cosas varias", "caja-chica-varios"), ("caja pequena de cosas varias", "caja-chica-varios"),
    ("Caja grande con cosas varias", "caja-grande-varios"), ("caja grande de cosas varias", "caja-grande-varios"), ("caja grande de juguetes", "caja-grande-varios"),
    ("caja grande de ollas", "caja-grande-cocina"), ("Caja mediana con cosas varias", "caja-mediana-varios"), ("caja mediana de cosas varias", "caja-mediana-varios"),
    ("caja mediana con adornos", "caja-mediana-varios"), ("caja de trastes", "caja-mediana-cocina"), ("caja con platos", "caja-mediana-cocina")])
def test_variantes_de_cajas_recuperan_su_articulo_con_peso_del_catalogo(db, texto, codigo):
    o, c = enr.enriquecer(linea(texto), enr.AdaptadorCatalogoP2(db))
    assert o.catalogo_id == codigo and o.origen_peso is OrigenDato.CATALOGO and o.peso_unitario_kg is not None, (texto, c.tipo, c.motivo)


@pytest.mark.parametrize("texto", ["Mesa de cocina", "mesa de cocina"])
def test_mesa_de_cocina_se_recupera_directamente_aunque_la_busqueda_difusa_devuelva_una_caja(db, texto):
    """COR-012: el índice identifica el artículo por nombre exacto; no depende de lo que devuelva `buscar_objeto`."""
    o, c = enr.enriquecer(linea(texto), enr.AdaptadorCatalogoP2(db))
    assert o.catalogo_id == "mesa-cocina" and c.tipo in ("exacta", "sinonimo") and o.origen_peso is OrigenDato.CATALOGO and o.nombre == texto


def test_la_fusion_directa_equivale_a_enriquecer_objeto_de_p2(db):
    """Guardia de deriva con P2 REAL: donde la búsqueda de P2 da el mismo artículo, `fusionar` y `enriquecer_objeto` producen lo mismo."""
    from app.ai_agents.schemas.contrato import PesoRango
    from app.services.catalogo import enriquecer_objeto

    a = enr.AdaptadorCatalogoP2(db)
    estados = [dict(), dict(peso_unitario_kg=PesoRango(estimado=7.5), origen_peso=OrigenDato.USUARIO),
               dict(medidas_cm=(1, 2, 3), origen_medidas=OrigenDato.USUARIO), dict(peso_unitario_kg=PesoRango(estimado=5), origen_peso=OrigenDato.ESTIMACION_IA),
               dict(categoria="otros", cantidad=4, requiere_revision=True)]
    comparados = 0
    for e in a.indice_catalogo():
        for extra in estados:
            base = linea(e.nombre.replace("?", "a"), contenido=e.contenido, **extra)
            de_p2 = enriquecer_objeto(db, base)
            if de_p2.catalogo_id != e.id:  # la búsqueda difusa eligió otro: no es comparable (justo lo que COR-012 evita)
                continue
            comparados += 1
            assert enr.fusionar(base, e.datos).model_dump() == de_p2.model_dump(), (e.id, extra)
    assert comparados > 100


def test_comprobador_funcional_con_la_fabrica_real_de_sesiones_13_de_13(capsys):
    """COR-013: el MISMO camino que `python -m app.ai_agents.verificar_catalogo` (fábrica `SessionLocal`, sin `lote()`, `responder()` → reenriquecer).
    No usa la sesión de un fixture: cada consulta abre, lee, hace rollback y cierra su propia sesión; si un objeto ORM saliera de ella
    lanzaría `DetachedInstanceError`. Solo lectura."""
    from app.db import SessionLocal

    try:
        resultados = vc.ejecutar(enr.AdaptadorCatalogoP2(fabrica=SessionLocal))
    except enr.CatalogoNoDisponible as exc:
        pytest.skip(f"PostgreSQL no disponible: {exc}")
    assert len(resultados) == 13 and all(r["estado"] != "catalogo_no_disponible" for r in resultados)
    assert [r["veredicto"] for r in resultados if r["veredicto"]] == []
    assert vc.main([]) == 0  # el comprobador completo termina con código 0
    assert "Traceback" not in capsys.readouterr().out


def test_barrido_con_la_fabrica_real_de_sesiones():
    from app.db import SessionLocal

    r = vc.barrido(enr.AdaptadorCatalogoP2(fabrica=SessionLocal))
    assert r["incorrectos"] == [] and r["sin_resolver"] == []


def test_el_indice_con_fabrica_real_es_independiente_de_la_sesion_cerrada():
    from app.db import SessionLocal
    from sqlalchemy.orm import make_transient  # noqa: F401  (los objetos ORM no deben salir: se comprueba el tipo)

    a = enr.AdaptadorCatalogoP2(fabrica=SessionLocal)
    indice = a.indice_catalogo()  # sin lote: sesión abierta, leída, revertida y cerrada
    assert indice and all(type(e).__module__.startswith("app.ai_agents") and type(e.datos).__module__.startswith("app.ai_agents") for e in indice)
    assert indice[0].nombre and indice[0].datos.medidas_cm and a.sinonimos_de(indice[0].id) is not None


def test_alias_legitimos_se_aceptan(db):
    a = enr.AdaptadorCatalogoP2(db)
    for texto, codigo in (("Closet", "ropero"), ("Cajonera", "comoda"), ("Cama sencilla", "cama-individual"), ("Cama doble", "cama-matrimonial"), ("Mesita de noche", "buro")):
        assert enr.enriquecer(linea(texto), a)[0].catalogo_id == codigo, texto


def test_televisor_generico_es_una_aproximacion_a_revision(db):
    o, c = enr.enriquecer(linea("Televisor"), enr.AdaptadorCatalogoP2(db))
    assert o.catalogo_id == "television" and c.tipo == "aproximada" and o.requiere_revision


def test_el_peso_del_usuario_no_se_pisa(db):
    from app.ai_agents.schemas.contrato import PesoRango

    o, _ = enr.enriquecer(linea("Lámpara de pie", peso_unitario_kg=PesoRango(estimado=7.5), origen_peso=OrigenDato.USUARIO), enr.AdaptadorCatalogoP2(db))
    assert o.peso_unitario_kg.estimado == 7.5 and o.origen_peso is OrigenDato.USUARIO and o.origen_medidas is OrigenDato.CATALOGO


def test_todo_el_catalogo_real_cumple_los_invariantes(db):
    from app.services.catalogo import listar_catalogo

    a = enr.AdaptadorCatalogoP2(db)
    for item in listar_catalogo(db, limite=200):
        o, c = enr.enriquecer(linea(item.nombre.replace("?", "")), a)
        ObjetoInventario.model_validate(o.model_dump())
        assert (o.catalogo_id is None) == (o.peso_unitario_kg is None) or o.categoria == "cajas" or o.catalogo_id, item.id


def test_el_comprobador_funcional_cumple_todos_los_casos(db):
    malos = [(r["caso"], r["veredicto"]) for r in vc.ejecutar(enr.AdaptadorCatalogoP2(db)) if r["veredicto"]]
    assert malos == []


def test_una_base_inalcanzable_es_catalogo_no_disponible_y_no_se_sustituye(db):
    inalcanzable = sqlalchemy.create_engine("postgresql+psycopg://nadie:nada@127.0.0.1:1/ninguna", connect_args={"connect_timeout": 2})
    with Session(bind=inalcanzable) as sesion:
        with pytest.raises(enr.CatalogoNoDisponible):
            enr.AdaptadorCatalogoP2(sesion).buscar_objeto("Televisor")
        objetos, coincidencias, ok = enr.enriquecer_lote([linea("Televisor")], enr.AdaptadorCatalogoP2(sesion))
    assert ok is False and coincidencias[0].tipo == "catalogo_no_disponible" and objetos[0].catalogo_id is None


# --- INT-003: sinónimos de P4 (love seat, conjuntos de comedor, hornos) ---------------------------------------------------------------


@pytest.mark.parametrize("nombre", ["love seat", "love-seat", "sofa loveseat", "loveseat"])
def test_int003_love_seat_es_el_sofa_de_dos_plazas(db, nombre):
    o, c = enr.enriquecer(linea(nombre), enr.AdaptadorCatalogoP2(db))
    assert (o.catalogo_id, c.tipo) == ("sofa-2-plazas", "sinonimo") and o.origen_peso is OrigenDato.CATALOGO


@pytest.mark.parametrize("nombre", ["comedor de 4 sillas", "comedor 4 sillas", "juego de comedor de 4 sillas", "comedor de cuatro sillas",
                                    "comedor de 6 sillas", "comedor 6 sillas", "juego de comedor de 6 sillas", "comedor de seis sillas"])
def test_int003_un_conjunto_de_comedor_no_se_cuenta_como_una_mesa_ni_trae_su_peso(db, nombre):
    o, c = enr.enriquecer(linea(nombre), enr.AdaptadorCatalogoP2(db))
    assert o.catalogo_id not in ("mesa-comedor-4", "mesa-comedor-6") and c.tipo not in enr.ACEPTADAS and o.requiere_revision
    assert o.peso_unitario_kg is None and o.medidas_cm is None  # nada de la mesa se aplica al conjunto: queda para aclaración/revisión


@pytest.mark.parametrize("nombre", ["horno", "horno de cocina", "horno a gas", "estufa con horno"])
def test_int003_un_horno_no_se_equipara_con_una_estufa(db, nombre):
    o, c = enr.enriquecer(linea(nombre), enr.AdaptadorCatalogoP2(db))
    assert o.catalogo_id != "estufa" and c.tipo not in enr.ACEPTADAS and o.requiere_revision and o.peso_unitario_kg is None


def test_int003_cocina_con_horno_es_una_estufa_y_el_horno_de_microondas_sigue_siendo_microondas(db):
    a = enr.AdaptadorCatalogoP2(db)
    assert enr.enriquecer(linea("cocina con horno"), a)[0].catalogo_id == "estufa"
    assert enr.enriquecer(linea("horno de microondas"), a)[0].catalogo_id == "microondas"
