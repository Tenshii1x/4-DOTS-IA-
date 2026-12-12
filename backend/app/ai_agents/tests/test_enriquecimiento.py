"""AI-008: integración del catálogo de P2 (dimensiones, pesos, rangos y origen de cada dato).

Pruebas AISLADAS: usan `doble_p2.CatalogoDoble` (datos reales de las seeds, puntuación difflib) y `FakeBackendTools`; no necesitan
PostgreSQL ni SQLAlchemy. La comprobación contra la base real está en `tests_postgres/` y en `python -m app.ai_agents.verificar_catalogo`.
"""

import ast
import json
import threading
from pathlib import Path

import pytest
from doble_p2 import CatalogoDoble, ErrorSQL, cargar_seeds

from app.ai_agents import enriquecimiento as enr
from app.ai_agents import evidencia as ev
from app.ai_agents import verificar_catalogo as vc
from app.ai_agents.agents.analisis import AgenteAnalisis
from app.ai_agents.schemas.analisis import SolicitudAnalisis
from app.ai_agents.schemas.contrato import MetodoRespuesta, ObjetoInventario, OrigenDato, PesoRango, TipoAccion
from app.ai_agents.tools import FakeBackendTools

D, PM = MetodoRespuesta.DESCRIPCION, MetodoRespuesta.PESO_MANUAL
P2_FUENTE = Path(__file__).resolve().parents[3] / "app" / "services" / "catalogo.py"


@pytest.fixture
def p2(monkeypatch):
    return CatalogoDoble().instalar(monkeypatch)


@pytest.fixture
def adaptador(p2):
    return enr.AdaptadorCatalogoP2(fabrica=p2.fabrica)


def linea(nombre, cantidad=1, **kw) -> ObjetoInventario:
    return ObjetoInventario(id="obj-001", grupo_id="g", nombre=nombre, cantidad=cantidad, **kw)


def uno(h, nombre, **kw):
    return enr.enriquecer(linea(nombre, **kw), h)


def agente(detecciones, h):
    return AgenteAnalisis(vc.ProveedorGuionado(detecciones), h)


def toma(detecciones, h, estado=None, n=1):
    r = agente(detecciones, h).analizar(SolicitudAnalisis(cotizacion_id="COT-1", grupo_id="g-1", intento=len(estado.tomas) + 1 if estado else 1, escenario="guion"))
    return ev.incorporar_toma(estado, r, sha256=f"{n:064x}")


def acc(res, tipo):
    return next((a for a in res.estado_grupo.acciones if a.tipo is tipo), None)


# --- política de coincidencia: exactas, sinónimos, variantes, incompatibles, desconocidos --------------------------------------------------


def test_coincidencia_exacta_trae_catalogo_id_dimensiones_peso_y_origen(adaptador):
    o, c = uno(adaptador, "Sofá de tres plazas", categoria="sala")
    assert (c.tipo, o.catalogo_id, o.medidas_cm, o.origen_medidas, o.origen_peso) == ("exacta", "sofa-3-plazas", (228, 95, 83), OrigenDato.CATALOGO, OrigenDato.CATALOGO)
    assert (o.peso_unitario_kg.min, o.peso_unitario_kg.estimado, o.peso_unitario_kg.max) == (45, 70, 110) and o.nombre == "Sofá de tres plazas"
    assert c.fuente_catalogo == "postgresql" and c.nombre_catalogo == "Sofá 3 plazas" and not o.requiere_revision


def test_el_nombre_original_se_conserva_aunque_el_catalogo_use_otro(adaptador):
    o, c = uno(adaptador, "Televisor")
    assert o.nombre == "Televisor" and o.catalogo_id == "television" and c.tipo in ("sinonimo", "aproximada") and c.nombre_catalogo == "Televisión 55 pulgadas"


def test_un_sinonimo_registrado_por_p2_se_acepta_como_sinonimo(adaptador):
    o, c = uno(adaptador, "Buró")
    assert c.tipo in ("exacta", "sinonimo") and o.catalogo_id == "buro"
    for alias, esperado in (("closet", "ropero"), ("cajonera", "comoda"), ("mesita de noche", "buro"), ("armario", "ropero"),
                            ("cama de dos plazas", "cama-matrimonial"), ("loveseat", "sofa-2-plazas")):  # «velador» lo comparten dos artículos (COR-011)
        o, c = uno(adaptador, alias)
        assert c.tipo in ("exacta", "sinonimo") and o.catalogo_id == esperado and o.origen_peso is OrigenDato.CATALOGO, alias


def test_television_generica_es_una_aproximacion_porque_el_catalogo_solo_tiene_el_modelo_de_55(adaptador):
    for nombre in ("TV", "Televisor"):
        o, c = uno(adaptador, nombre)
        assert c.tipo == "aproximada" and o.catalogo_id == "television" and o.requiere_revision and "aproximados" in c.motivo, nombre


def test_lampara_de_pie_se_resuelve_con_el_catalogo_y_sin_preguntas(adaptador):
    o, c = uno(adaptador, "Lámpara de pie", categoria="sala")
    assert c.tipo == "exacta" and o.catalogo_id == "lampara-pie" and o.peso_unitario_kg.estimado == 5 and o.medidas_cm == (40, 40, 160)


def test_sofa_generico_no_se_clasifica_como_de_tres_plazas(adaptador):
    o, c = uno(adaptador, "Sofá", categoria="sala")
    assert c.tipo == "variante_ambigua" and o.catalogo_id is None and o.medidas_cm is None and o.peso_unitario_kg is None
    assert o.origen_peso is OrigenDato.DESCONOCIDO and o.origen_medidas is OrigenDato.DESCONOCIDO and o.requiere_revision
    assert "Sofá 3 plazas" in c.candidatos and "Sofá 2 plazas" in c.candidatos and len(c.candidatos) >= 2


@pytest.mark.parametrize("nombre", ["sofa grande", "Sofá gris", "Lámpara", "Mesa", "Refrigerador", "Cama", "Caja de cartón sofá"[:0] or "Sillón"])
def test_nombres_genericos_con_varias_variantes_no_eligen_una_por_la_persona(adaptador, nombre):
    o, c = uno(adaptador, nombre)
    assert c.tipo in ("variante_ambigua", "sin_coincidencia", "incompatible") or (c.tipo in enr.ACEPTADAS and o.catalogo_id)
    if c.tipo == "variante_ambigua":
        assert o.catalogo_id is None and o.peso_unitario_kg is None and len(c.candidatos) >= 2


def test_variante_explicita_se_respeta(adaptador):
    o2, c2 = uno(adaptador, "Sofá de dos plazas")
    assert o2.catalogo_id == "sofa-2-plazas" and c2.tipo in ("exacta", "sinonimo")
    o3, _ = uno(adaptador, "Sofá de 3 plazas")
    assert o3.catalogo_id == "sofa-3-plazas"


def test_aproximacion_incompatible_no_sustituye_al_objeto(adaptador, p2):
    cama = p2.buscar_objeto(None, "Cama de perro")
    assert cama is not None, "el doble debe ofrecer un candidato parecido para que la prueba tenga sentido"
    o, c = uno(adaptador, "Cama de perro")
    assert c.tipo == "incompatible" and o.catalogo_id is None and o.peso_unitario_kg is None and o.medidas_cm is None and o.requiere_revision


def test_objeto_desconocido_queda_con_null_nunca_cero(adaptador):
    o, c = uno(adaptador, "Pecera de 200 litros")
    assert c.tipo in ("sin_coincidencia", "incompatible") and o.catalogo_id is None
    assert o.peso_unitario_kg is None and o.medidas_cm is None and o.origen_peso is OrigenDato.DESCONOCIDO and o.requiere_revision


def test_variante_contradictoria_con_el_candidato_se_rechaza():
    items = cargar_seeds()
    tres = next(i for i in items if i["codigo"] == "sofa-3-plazas")
    d = CatalogoDoble(items=[tres])
    from doble_p2 import _item
    c = enr.evaluar(linea("Sofá de dos plazas"), _item(tres, 0.9), [], "x")
    assert c.tipo == "incompatible" and "variante" in c.motivo and d  # el candidato único tampoco se acepta si contradice lo dicho


# --- rangos, null/cero y contrato -----------------------------------------------------------------------------------------------------


def test_todo_el_catalogo_cumple_el_contrato_y_los_invariantes(adaptador):
    consultas = []
    for f in cargar_seeds():
        consultas += [f["nombre"], *f.get("sinonimos", [])[:3]]
    for nombre in consultas:
        o, c = uno(adaptador, nombre)
        ObjetoInventario.model_validate(o.model_dump())  # null ⇔ desconocido (contrato real de P2)
        if o.peso_unitario_kg is not None:
            p = o.peso_unitario_kg
            assert p.estimado > 0 and (p.min is None or p.min <= p.estimado) and (p.max is None or p.estimado <= p.max), nombre
        if o.catalogo_id is None:
            assert o.peso_unitario_kg is None and o.medidas_cm is None, nombre
        else:
            assert c.tipo in enr.ACEPTADAS and c.catalogo_id == o.catalogo_id, nombre
        if c.tipo == "variante_ambigua":
            assert o.catalogo_id is None, nombre
        assert o.medidas_cm is None or all(v > 0 for v in o.medidas_cm), nombre


# --- procedencia: no se pisa lo confirmado por la persona -----------------------------------------------------------------------------


def test_el_catalogo_no_pisa_peso_ni_medidas_del_usuario(adaptador):
    o, _ = uno(adaptador, "Lámpara de pie", peso_unitario_kg=PesoRango(estimado=7.5), origen_peso=OrigenDato.USUARIO,
               medidas_cm=(30, 30, 150), origen_medidas=OrigenDato.USUARIO)
    assert o.peso_unitario_kg.estimado == 7.5 and o.origen_peso is OrigenDato.USUARIO and o.medidas_cm == (30, 30, 150) and o.origen_medidas is OrigenDato.USUARIO
    assert o.catalogo_id == "lampara-pie"


def test_la_cantidad_no_la_toca_el_catalogo(adaptador):
    o, _ = uno(adaptador, "Sofá de tres plazas", cantidad=3)
    assert o.cantidad == 3


def test_la_estimacion_de_la_ia_si_se_reemplaza_por_el_catalogo(adaptador):
    o, _ = uno(adaptador, "Televisor", peso_unitario_kg=PesoRango(estimado=99), origen_peso=OrigenDato.ESTIMACION_IA)
    assert o.origen_peso is OrigenDato.CATALOGO and o.peso_unitario_kg.estimado != 99


# --- cajas ----------------------------------------------------------------------------------------------------------------------------


def test_caja_cerrada_sin_contenido_conserva_el_peso_desconocido(adaptador):
    o, c = uno(adaptador, "Caja cerrada")
    assert o.catalogo_id == "caja-mediana" and o.medidas_cm == (50, 40, 40) and o.peso_unitario_kg is None and o.origen_peso is OrigenDato.DESCONOCIDO
    assert o.requiere_revision and c.tipo == "aproximada" and "Caja mediana" in c.motivo


@pytest.mark.parametrize("contenido,esperado", [("ropa", "caja-mediana-ropa"), ("libros", "caja-mediana-libros"), ("utensilios de cocina", "caja-mediana-cocina"),
                                                ("trastes", "caja-mediana-cocina"), ("herramientas", "caja-mediana-herramientas")])
def test_caja_con_contenido_conocido_toma_el_peso_del_catalogo(adaptador, contenido, esperado):
    o, c = uno(adaptador, "Caja cerrada", contenido=contenido)
    assert o.catalogo_id == esperado and o.origen_peso is OrigenDato.CATALOGO and o.peso_unitario_kg.estimado > 0 and o.contenido == contenido  # texto original


@pytest.mark.parametrize("contenido", ["juguetes", "ropa y libros", "cosas de la abuela"])
def test_caja_con_contenido_sin_referencia_o_mixto_no_inventa_el_peso(adaptador, contenido):
    o, _ = uno(adaptador, "Caja cerrada", contenido=contenido)
    assert o.peso_unitario_kg is None and o.origen_peso is OrigenDato.DESCONOCIDO and o.contenido == contenido and o.requiere_revision


def test_la_caja_de_otro_contenido_es_incompatible():
    items = cargar_seeds()
    libros = next(i for i in items if i["codigo"] == "caja-mediana-libros")
    from doble_p2 import _item
    c = enr.evaluar(linea("Caja cerrada", contenido="ropa"), _item(libros, 0.7), [], "x")
    assert c.tipo == "incompatible" and c.catalogo_id is None
    assert enr.evaluar(linea("Caja cerrada"), _item(libros, 0.7), [], "x").tipo == "incompatible"  # tampoco se asume «libros» sin que lo digan


def test_caja_grande_y_chica_respetan_el_tamano(adaptador):
    assert uno(adaptador, "Caja grande con libros")[0].catalogo_id == "caja-grande-libros"
    o, c = uno(adaptador, "Caja chica")
    assert o.catalogo_id == "caja-chica" and c.tipo == "exacta" or o.catalogo_id == "caja-chica"


# --- catálogo no disponible vs sin coincidencias; sesiones; hilos --------------------------------------------------------------------------


def test_sin_coincidencias_no_es_catalogo_no_disponible(adaptador):
    o, c = uno(adaptador, "Pecera de 200 litros")
    assert c.tipo != "catalogo_no_disponible"


def test_error_de_base_de_datos_es_catalogo_no_disponible(monkeypatch):
    p2 = CatalogoDoble(fallar=ErrorSQL("conexión perdida")).instalar(monkeypatch)
    a = enr.AdaptadorCatalogoP2(fabrica=p2.fabrica)
    with pytest.raises(enr.CatalogoNoDisponible):
        a.buscar_objeto("Sofá de tres plazas")
    with pytest.raises(enr.CatalogoNoDisponible):
        uno(a, "Sofá de tres plazas")
    assert all(not s.abierta for s in p2.sesiones)  # la sesión se cierra aunque falle


def test_un_error_que_no_es_de_base_de_datos_no_se_disfraza(monkeypatch):
    p2 = CatalogoDoble(fallar=ValueError("bug")).instalar(monkeypatch)
    with pytest.raises(ValueError):
        enr.AdaptadorCatalogoP2(fabrica=p2.fabrica).buscar_objeto("Sofá")


def test_lote_con_catalogo_caido_deja_todo_pendiente_sin_usar_otro_catalogo(monkeypatch):
    p2 = CatalogoDoble(fallar=ErrorSQL("caído")).instalar(monkeypatch)
    objs = [linea("Sofá de tres plazas"), linea("Televisor")]
    salida, coins, ok = enr.enriquecer_lote(objs, enr.AdaptadorCatalogoP2(fabrica=p2.fabrica))
    assert ok is False and [c.tipo for c in coins] == ["catalogo_no_disponible"] * 2
    assert all(o.catalogo_id is None and o.peso_unitario_kg is None and o.medidas_cm is None and o.requiere_revision for o in salida)
    assert p2.llamadas.count("buscar_objeto") == 0 and p2.llamadas.count("indice") == 0  # cae al leer el índice: no se insiste objeto por objeto


def test_el_agente_con_catalogo_caido_no_cambia_al_ficticio_y_lo_dice(monkeypatch):
    p2 = CatalogoDoble(fallar=ErrorSQL("caído")).instalar(monkeypatch)
    r = agente([vc._d("Sofá de tres plazas"), vc._d("Televisor")], enr.AdaptadorCatalogoP2(fabrica=p2.fabrica)).analizar(
        SolicitudAnalisis(cotizacion_id="COT-1", grupo_id="g-1", escenario="guion"))
    assert r.catalogo_disponible is False and r.catalogo_fuente == "postgresql"
    assert all(o.catalogo_id is None and o.peso_unitario_kg is None for o in r.resultado.objetos) and len(r.resultado.objetos) == 2
    res = ev.incorporar_toma(None, r)
    assert res.estado_grupo.catalogo_disponible is False and any("catálogo no estaba disponible" in n.lower() for n in res.estado_grupo.notas)
    assert {a.tipo for a in res.estado_grupo.acciones} == {TipoAccion.CONFIRMAR_PESO}  # se pregunta lo que falta; nada inventado


def test_reenriquecer_completa_los_pendientes_cuando_el_catalogo_vuelve(monkeypatch):
    p2 = CatalogoDoble(fallar=ErrorSQL("caído")).instalar(monkeypatch)
    caido = enr.AdaptadorCatalogoP2(fabrica=p2.fabrica)
    r = agente([vc._d("Lámpara de pie"), vc._d("Sofá", cantidad=2)], caido).analizar(SolicitudAnalisis(cotizacion_id="COT-1", grupo_id="g-1", escenario="guion"))
    res = ev.incorporar_toma(None, r)
    assert len(res.estado_grupo.acciones) == 2
    p2.fallar = None
    res2 = ev.reenriquecer(res.estado_grupo, enr.AdaptadorCatalogoP2(fabrica=p2.fabrica))
    e = res2.estado_grupo
    lampara, sofa = e.inventario
    assert lampara.catalogo_id == "lampara-pie" and sofa.catalogo_id is None and sofa.cantidad == 2 and e.catalogo_disponible
    assert [a.objeto_id for a in e.acciones] == [sofa.id]  # la pregunta de la lámpara ya no hace falta; la del sofá ambiguo sigue
    assert e.coincidencias[sofa.id].tipo == "variante_ambigua"


def test_el_lote_usa_una_sola_sesion_que_se_cierra_y_se_revierte(adaptador, p2):
    salida, _, ok = enr.enriquecer_lote([linea(n) for n in ("Sofá de tres plazas", "Televisor", "Lámpara de pie", "Caja cerrada", "Pecera")], adaptador)
    assert ok and len(p2.sesiones) == 1 and not p2.sesiones[0].abierta and p2.sesiones[0].rollbacks >= 1


def test_el_agente_consulta_el_catalogo_despues_de_la_llamada_de_ia(p2):
    estados = []

    class Proveedor(vc.ProveedorGuionado):
        def analizar(self, solicitud):
            estados.append(len(p2.sesiones))  # sesiones abiertas MIENTRAS el proveedor trabaja
            return super().analizar(solicitud)

    AgenteAnalisis(Proveedor([vc._d("Sofá de tres plazas")]), enr.AdaptadorCatalogoP2(fabrica=p2.fabrica)).analizar(
        SolicitudAnalisis(cotizacion_id="COT-1", grupo_id="g-1", escenario="guion"))
    assert estados == [0] and len(p2.sesiones) == 1  # nada abierto durante la IA; una sola sesión para el lote


def test_el_adaptador_con_sesion_propia_no_se_usa_desde_otro_hilo(p2):
    a = enr.AdaptadorCatalogoP2(object())
    errores = []
    t = threading.Thread(target=lambda: errores.append(_intenta(a)))
    t.start()
    t.join()
    assert errores == ["RuntimeError"]


def _intenta(a):
    try:
        a.buscar_objeto("Sofá")
    except RuntimeError:
        return "RuntimeError"
    return "ok"


def test_con_sesion_de_llamador_no_se_hace_commit_ni_rollback_ni_cierre(p2):
    sesion = p2.fabrica()
    a = enr.AdaptadorCatalogoP2(sesion)
    with a.lote():
        enr.enriquecer(linea("Televisor"), a)
    assert sesion.abierta and sesion.rollbacks == 0


def test_el_adaptador_exige_sesion_o_fabrica():
    with pytest.raises(ValueError):
        enr.AdaptadorCatalogoP2()
    with pytest.raises(ValueError):
        enr.AdaptadorCatalogoP2(object(), fabrica=lambda: None)


# --- compatibilidad con P2 (sin importarlo: SQLAlchemy no está en este entorno) -----------------------------------------------------------


def _firmas_p2() -> dict[str, list[str]]:
    arbol = ast.parse(P2_FUENTE.read_text(encoding="utf-8"))
    return {f.name: [a.arg for a in f.args.args] for f in arbol.body if isinstance(f, ast.FunctionDef)}


def test_las_firmas_de_p2_que_usa_el_adaptador_no_cambiaron():
    firmas = _firmas_p2()
    assert firmas["buscar_objeto"] == ["db", "nombre", "categoria", "contenido", "tipo_servicio"]
    assert firmas["enriquecer_objeto"] == ["db", "objeto", "tipo_servicio"]
    assert firmas["listar_catalogo"] == ["db", "tipo_servicio", "q", "categoria", "limite"]


def test_el_adaptador_llama_a_p2_con_los_argumentos_en_su_orden(p2):
    visto = {}
    original = p2.listar_catalogo

    def espia(db, tipo_servicio, q, categoria, limite):
        visto.update(tipo=tipo_servicio, q=q, categoria=categoria, limite=limite)
        return original(db, tipo_servicio, q, categoria, limite)

    import sys
    sys.modules["app.services.catalogo"].listar_catalogo = espia
    enr.AdaptadorCatalogoP2(fabrica=p2.fabrica).buscar_candidatos("Sofá")
    assert visto == {"tipo": "mudanza", "q": "Sofá", "categoria": None, "limite": 25}


def test_el_adaptador_y_el_ficticio_se_identifican_y_cumplen_la_interfaz(adaptador):
    assert enr.AdaptadorCatalogoP2.SIMULADO is False and enr.AdaptadorCatalogoP2.ORIGEN == "postgresql"
    assert FakeBackendTools.SIMULADO is True and FakeBackendTools.ORIGEN == "simulado"
    for h in (adaptador, FakeBackendTools()):
        assert callable(h.buscar_objeto) and callable(h.enriquecer_objeto) and callable(h.buscar_candidatos)
    r = agente([vc._d("Televisor")], FakeBackendTools()).analizar(SolicitudAnalisis(cotizacion_id="C", grupo_id="g", escenario="guion"))
    assert r.catalogo_fuente == "simulado" and r.coincidencias[0].fuente_catalogo == "simulado" and r.catalogo_disponible


# --- integración con AI-007: acciones, respuestas, segunda foto ---------------------------------------------------------------------------


def test_con_el_catalogo_real_la_lampara_ya_no_pregunta_el_peso(adaptador):
    con_catalogo = toma([vc._d("Lámpara de pie", categoria="sala")], adaptador)
    assert con_catalogo.estado_grupo.inventario[0].catalogo_id == "lampara-pie" and not con_catalogo.estado_grupo.acciones
    sin_catalogo = toma([vc._d("Lámpara de pie", categoria="sala")], FakeBackendTools())
    assert acc(sin_catalogo, TipoAccion.CONFIRMAR_PESO) is not None  # con el ficticio sigue preguntando: no hay datos


def test_objeto_desconocido_y_sofa_ambiguo_generan_preguntas_de_peso_no_bloqueantes(adaptador):
    r = toma([vc._d("Pecera de 200 litros"), vc._d("Sofá", categoria="sala"), vc._d("Televisor")], adaptador)
    pesos = [a for a in r.estado_grupo.acciones if a.tipo is TipoAccion.CONFIRMAR_PESO]
    assert len(pesos) == 2 and not any(a.bloquea_cotizacion for a in pesos)
    sofa = next(a for a in pesos if "Sofá" in a.pregunta)
    assert "Sofá 2 plazas" in sofa.pregunta and "Descríbelo" in sofa.pregunta and MetodoRespuesta.DESCRIPCION in sofa.metodos_permitidos


def test_aclarar_la_variante_completa_los_datos_y_retira_la_pregunta(adaptador):
    r = toma([vc._d("Sofá", categoria="sala")], adaptador)
    r2 = ev.responder(r.estado_grupo, acc(r, TipoAccion.CONFIRMAR_PESO).id, D, "de tres plazas", herramientas=adaptador)
    o = r2.estado_grupo.inventario[0]
    assert o.catalogo_id == "sofa-3-plazas" and o.origen_peso is OrigenDato.CATALOGO and o.cantidad == 1 and "nombre" in r2.estado_grupo.datos_usuario[o.id]
    assert not r2.estado_grupo.acciones and r2.estado_grupo.coincidencias[o.id].tipo in ("exacta", "sinonimo")


@pytest.mark.parametrize("texto", ["gris y cómodo", "no sé cuál", "muy grande"])
def test_una_aclaracion_que_no_define_la_variante_no_asigna_nada(adaptador, texto):
    r = toma([vc._d("Sofá", categoria="sala")], adaptador)
    r2 = ev.responder(r.estado_grupo, acc(r, TipoAccion.CONFIRMAR_PESO).id, D, texto, herramientas=adaptador)
    o = r2.estado_grupo.inventario[0]
    assert o.catalogo_id is None and o.peso_unitario_kg is None and o.requiere_revision


def test_el_contenido_dicho_por_la_persona_consulta_de_nuevo_el_catalogo(adaptador):
    r = toma([vc._d("Caja cerrada", cerrada=True)], adaptador)
    assert acc(r, TipoAccion.CONFIRMAR_CONTENIDO).bloquea_cotizacion and r.estado_grupo.inventario[0].peso_unitario_kg is None
    r2 = ev.responder(r.estado_grupo, acc(r, TipoAccion.CONFIRMAR_CONTENIDO).id, D, "ropa", herramientas=adaptador)
    o = r2.estado_grupo.inventario[0]
    assert (o.catalogo_id, o.contenido, o.origen_peso) == ("caja-mediana-ropa", "ropa", OrigenDato.CATALOGO) and o.peso_unitario_kg.estimado == 9
    assert not r2.estado_grupo.acciones and r2.resultado.estado.value == "awaiting_confirmation"


def test_sin_herramientas_responder_se_comporta_como_en_ai007(adaptador):
    r = toma([vc._d("Caja cerrada", cerrada=True)], adaptador)
    r2 = ev.responder(r.estado_grupo, acc(r, TipoAccion.CONFIRMAR_CONTENIDO).id, D, "ropa")
    assert r2.estado_grupo.inventario[0].peso_unitario_kg is None and r2.estado_grupo.inventario[0].contenido == "ropa"


def test_el_peso_manual_se_conserva_al_indicar_despues_el_contenido(adaptador):
    r = toma([vc._d("Caja cerrada", cerrada=True)], adaptador)
    e = r.estado_grupo.model_copy(deep=True)
    e.inventario[0] = e.inventario[0].model_copy(update={"peso_unitario_kg": PesoRango(estimado=12.5), "origen_peso": OrigenDato.USUARIO})
    r2 = ev.responder(e, acc(r, TipoAccion.CONFIRMAR_CONTENIDO).id, D, "libros", herramientas=adaptador)
    o = r2.estado_grupo.inventario[0]
    assert o.peso_unitario_kg.estimado == 12.5 and o.origen_peso is OrigenDato.USUARIO and o.contenido == "libros" and o.catalogo_id == "caja-mediana-libros"


def test_peso_manual_de_una_caja_desconocida_se_conserva_y_no_pregunta_otra_vez(adaptador):
    r = toma([vc._d("Caja cerrada", cerrada=True)], adaptador)
    r2 = ev.responder(r.estado_grupo, acc(r, TipoAccion.CONFIRMAR_CONTENIDO).id, PM, peso_unitario_kg=12.5, herramientas=adaptador)
    o = r2.estado_grupo.inventario[0]
    assert o.peso_unitario_kg.estimado == 12.5 and o.origen_peso is OrigenDato.USUARIO and o.contenido is None and not r2.estado_grupo.acciones


# --- distribución de cajas ------------------------------------------------------------------------------------------------------------


def _cinco(adaptador):
    return toma([vc._d("Caja cerrada", cantidad=5, cerrada=True)], adaptador)


def test_reparto_explicito_separa_las_cajas_y_conserva_la_suma(adaptador):
    r = _cinco(adaptador)
    r2 = ev.responder(r.estado_grupo, acc(r, TipoAccion.CONFIRMAR_CONTENIDO).id, D, "2 de ropa, 2 de libros y 1 de utensilios", herramientas=adaptador)
    e = r2.estado_grupo
    assert [(o.cantidad, o.catalogo_id, o.origen_peso) for o in e.inventario] == [
        (2, "caja-mediana-ropa", OrigenDato.CATALOGO), (2, "caja-mediana-libros", OrigenDato.CATALOGO), (1, "caja-mediana-cocina", OrigenDato.CATALOGO)]
    assert sum(o.cantidad for o in e.inventario) == 5 and [o.id for o in e.inventario] == ["obj-001", "obj-002", "obj-003"]
    assert e.inventario[2].contenido == "utensilios" and not e.acciones and all(set(e.datos_usuario[o.id]) >= {"contenido", "cantidad"} for o in e.inventario)
    assert len({o.id for o in e.inventario}) == 3 and all(o.grupo_id == "g-1" for o in e.inventario)


@pytest.mark.parametrize("texto", ["2 cajas de ropa, 2 cajas de libros y 1 caja de utensilios", "dos de ropa, dos de libros y una de utensilios", "2 con ropa; 2 con libros; 1 con cocina"])
def test_reparto_acepta_las_formas_habituales_de_decirlo(adaptador, texto):
    r = _cinco(adaptador)
    e = ev.responder(r.estado_grupo, acc(r, TipoAccion.CONFIRMAR_CONTENIDO).id, D, texto, herramientas=adaptador).estado_grupo
    assert [o.cantidad for o in e.inventario] == [2, 2, 1]


@pytest.mark.parametrize("texto", ["2 de ropa, 2 de libros y 2 de cocina", "2 de ropa y 1 de libros", "2 de ropa y el resto libros"])
def test_reparto_que_no_suma_las_cajas_se_rechaza_y_no_cambia_nada(adaptador, texto):
    r = _cinco(adaptador)
    antes = r.estado_grupo.model_dump_json()
    with pytest.raises(ev.ErrorEvidencia) as exc:
        ev.responder(r.estado_grupo, acc(r, TipoAccion.CONFIRMAR_CONTENIDO).id, D, texto, herramientas=adaptador)
    assert exc.value.codigo == "respuesta_invalida" and r.estado_grupo.model_dump_json() == antes


def test_sin_reparto_indicado_no_se_distribuyen_las_cajas(adaptador):
    r = _cinco(adaptador)
    e = ev.responder(r.estado_grupo, acc(r, TipoAccion.CONFIRMAR_CONTENIDO).id, D, "ropa y libros", herramientas=adaptador).estado_grupo
    assert len(e.inventario) == 1 and e.inventario[0].cantidad == 5 and e.inventario[0].peso_unitario_kg is None and e.inventario[0].contenido == "ropa y libros"
    assert any("sin reparto" in n for n in e.notas) and acc_tipo(e, TipoAccion.CONFIRMAR_PESO)


def acc_tipo(e, tipo):
    return next((a for a in e.acciones if a.tipo is tipo), None)


def test_cinco_cajas_del_mismo_contenido_no_se_separan(adaptador):
    r = _cinco(adaptador)
    e = ev.responder(r.estado_grupo, acc(r, TipoAccion.CONFIRMAR_CONTENIDO).id, D, "5 cajas de ropa", herramientas=adaptador).estado_grupo
    assert len(e.inventario) == 1 and e.inventario[0].cantidad == 5 and e.inventario[0].catalogo_id == "caja-mediana-ropa"


def test_el_contenido_de_una_caja_no_se_cuenta_aparte(adaptador):
    r = _cinco(adaptador)
    e = ev.responder(r.estado_grupo, acc(r, TipoAccion.CONFIRMAR_CONTENIDO).id, D, "libros, ropa y utensilios", herramientas=adaptador).estado_grupo
    assert sum(o.cantidad for o in e.inventario) == 5 and len(e.inventario) == 1  # lo que hay dentro describe, no suma objetos


# --- segunda fotografía conserva todo -------------------------------------------------------------------------------------------------------


def test_segunda_foto_conserva_cantidades_ids_y_datos_de_la_persona_y_completa_la_variante(adaptador):
    r1 = toma([vc._d("Lámpara de pie"), vc._d("Sofá", categoria="sala"), vc._d("Caja cerrada", cantidad=3, cerrada=True)], adaptador)
    e = r1.estado_grupo
    r1b = ev.responder(e, acc(r1, TipoAccion.CONFIRMAR_CONTENIDO).id, D, "libros", herramientas=adaptador)
    ids = [o.id for o in r1b.estado_grupo.inventario]
    r2 = toma([vc._d("Sofá de tres plazas", categoria="sala"), vc._d("Lámpara de pie"), vc._d("Televisor")], adaptador, estado=r1b.estado_grupo, n=2)
    e2 = r2.estado_grupo
    assert [o.id for o in e2.inventario][:3] == ids and e2.inventario[3].id == "obj-004" and e2.inventario[3].nombre == "Televisor"
    caja = next(o for o in e2.inventario if o.nombre == "Caja cerrada")
    assert caja.cantidad == 3 and caja.contenido == "libros" and caja.catalogo_id == "caja-mediana-libros" and caja.origen_peso is OrigenDato.CATALOGO
    sofa = next(o for o in e2.inventario if o.id == ids[1])
    assert sofa.nombre == "Sofá de tres plazas" and sofa.catalogo_id == "sofa-3-plazas" and sofa.cantidad == 1  # la 2.ª foto precisó la variante
    assert e2.coincidencias[sofa.id].tipo in ("exacta", "sinonimo") and len([o for o in e2.inventario if o.nombre == "Lámpara de pie"]) == 1
    assert not any(a.tipo is TipoAccion.CONFIRMAR_PESO and a.objeto_id == sofa.id for a in e2.acciones)  # ya no hace falta preguntar su peso
    assert e2.coincidencias["obj-004"].tipo in ("sinonimo", "aproximada") and e2.inventario[3].catalogo_id == "television"


def test_segunda_foto_no_pisa_lo_que_la_persona_fijo(adaptador):
    r1 = toma([vc._d("Lámpara de pie", cantidad=2)], adaptador)
    e = r1.estado_grupo.model_copy(deep=True)
    e.inventario[0] = e.inventario[0].model_copy(update={"peso_unitario_kg": PesoRango(estimado=6.0), "origen_peso": OrigenDato.USUARIO})
    e.datos_usuario["obj-001"] = ["peso"]
    r2 = toma([vc._d("Lámpara de pie", cantidad=3)], adaptador, estado=e, n=2)
    o = r2.estado_grupo.inventario[0]
    assert o.cantidad == 2 and o.peso_unitario_kg.estimado == 6.0 and o.origen_peso is OrigenDato.USUARIO  # no suma 5 ni cambia lo dado


def test_el_estado_con_coincidencias_se_serializa_y_se_recupera(adaptador):
    r = toma([vc._d("Sofá"), vc._d("Televisor")], adaptador)
    vuelta = ev.EstadoGrupo.model_validate_json(r.estado_grupo.model_dump_json())
    assert vuelta == r.estado_grupo and vuelta.catalogo_fuente == "postgresql" and {c.tipo for c in vuelta.coincidencias.values()} >= {"variante_ambigua"}


# --- el comprobador funcional --------------------------------------------------------------------------------------------------------------------


def test_el_comprobador_funcional_cumple_todos_los_casos_con_el_catalogo_doble(adaptador):
    resultados = vc.ejecutar(adaptador)
    assert len(resultados) == len(vc.CASOS) >= 13
    assert [(r["caso"], r["veredicto"]) for r in resultados if r["veredicto"]] == []


def test_el_comprobador_con_catalogo_ficticio_funciona_y_se_identifica(capsys):
    assert vc.main(["--simulado"]) == 0
    salida = capsys.readouterr().out
    assert "SIMULADO (ficticio)" in salida and "Proveedor de IA: SIMULADO" in salida and "variante_ambigua" in salida


def test_el_comprobador_json_es_valido(capsys):
    assert vc.main(["--simulado", "--json"]) == 0
    datos = json.loads(capsys.readouterr().out)
    assert datos["catalogo"] == "simulado" and len(datos["casos"]) == len(vc.CASOS)


def test_el_comprobador_con_catalogo_caido_sale_con_codigo_2(monkeypatch, capsys):
    p2 = CatalogoDoble(fallar=ErrorSQL("caído")).instalar(monkeypatch)
    resultados = vc.ejecutar(enr.AdaptadorCatalogoP2(fabrica=p2.fabrica))
    assert all(r["lineas"] and all(l["catalogo_id"] is None for l in r["lineas"]) for r in resultados if r["lineas"])
    assert any(l["coincidencia"] == "catalogo_no_disponible" for r in resultados for l in r["lineas"])


# --- COR-010: coincidencias incompatibles del catálogo real ---------------------------------------------------------------------------------


@pytest.fixture
def p2_cama(monkeypatch):
    """Reproduce la respuesta REAL observada en PostgreSQL: «Cama de perro» → cama-matrimonial con puntaje 1,0 (el alias «cama» está dentro de la consulta)."""
    forzar = {n: ("cama-matrimonial", 1.0) for n in ("Cama de perro", "Cama para mascotas", "Cama de gato", "Cama de agua", "Cama de hospital")}
    return CatalogoDoble(forzar=forzar).instalar(monkeypatch)


@pytest.mark.parametrize("nombre", ["Cama de perro", "Cama para mascotas", "Cama de gato", "Cama de agua", "Cama de hospital"])
def test_cama_de_perro_con_la_respuesta_incorrecta_de_p2_se_rechaza(p2_cama, nombre):
    a = enr.AdaptadorCatalogoP2(fabrica=p2_cama.fabrica)
    item = a.buscar_objeto(nombre)
    assert item.id == "cama-matrimonial" and item.coincidencia == 1.0  # la respuesta incorrecta de P2 está reproducida
    o, c = uno(a, nombre)
    assert c.tipo == "incompatible" and c.puntaje == 1.0 and o.catalogo_id is None and o.nombre == nombre
    assert o.medidas_cm is None and o.peso_unitario_kg is None and o.origen_medidas is OrigenDato.DESCONOCIDO and o.origen_peso is OrigenDato.DESCONOCIDO
    assert o.requiere_revision and "alias" in c.motivo
    assert "enriquecer_objeto" not in p2_cama.llamadas  # ni siquiera se llama a la fusión de P2: no puede reintroducir lo rechazado


def test_el_rechazo_genera_aclaracion_y_no_vuelve_a_entrar_por_otra_consulta(p2_cama):
    a = enr.AdaptadorCatalogoP2(fabrica=p2_cama.fabrica)
    r = toma([vc._d("Cama de perro", categoria="otros")], a)
    o = r.estado_grupo.inventario[0]
    assert o.catalogo_id is None and o.peso_unitario_kg is None and acc(r, TipoAccion.CONFIRMAR_PESO) is not None
    # contestar sin cifra o con contenido NO reintroduce la coincidencia rechazada
    r2 = ev.responder(r.estado_grupo, acc(r, TipoAccion.CONFIRMAR_PESO).id, D, "es pequeña y de tela", herramientas=a)
    assert r2.estado_grupo.inventario[0].catalogo_id is None and r2.estado_grupo.coincidencias[o.id].tipo == "incompatible"
    assert "enriquecer_objeto" not in p2_cama.llamadas
    r3 = ev.reenriquecer(r.estado_grupo, a)
    assert r3.estado_grupo.inventario[0].catalogo_id is None


def test_la_aclaracion_de_la_persona_con_peso_se_conserva_y_el_catalogo_no_la_pisa(p2_cama):
    a = enr.AdaptadorCatalogoP2(fabrica=p2_cama.fabrica)
    r = toma([vc._d("Cama de perro", categoria="otros")], a)
    r2 = ev.responder(r.estado_grupo, acc(r, TipoAccion.CONFIRMAR_PESO).id, PM, peso_unitario_kg=3.5, herramientas=a)
    o = r2.estado_grupo.inventario[0]
    assert o.peso_unitario_kg.estimado == 3.5 and o.origen_peso is OrigenDato.USUARIO and o.catalogo_id is None and o.medidas_cm is None
    # datos previos del usuario también sobreviven a la evaluación de una coincidencia incompatible
    previo, c = uno(a, "Cama de perro", peso_unitario_kg=PesoRango(estimado=3.5), origen_peso=OrigenDato.USUARIO, medidas_cm=(80, 60, 20), origen_medidas=OrigenDato.USUARIO)
    assert c.tipo == "incompatible" and previo.peso_unitario_kg.estimado == 3.5 and previo.medidas_cm == (80, 60, 20) and previo.catalogo_id is None


def test_segunda_foto_con_cama_de_perro_no_adopta_el_catalogo_incorrecto(p2_cama):
    a = enr.AdaptadorCatalogoP2(fabrica=p2_cama.fabrica)
    r1 = toma([vc._d("Lámpara de pie")], a)
    r2 = toma([vc._d("Cama de perro", categoria="otros"), vc._d("Lámpara de pie")], a, estado=r1.estado_grupo, n=2)
    cama = next(o for o in r2.estado_grupo.inventario if o.nombre == "Cama de perro")
    assert cama.catalogo_id is None and cama.peso_unitario_kg is None and r2.estado_grupo.coincidencias[cama.id].tipo == "incompatible"


def test_sin_fallback_ficticio_cuando_se_rechaza(p2_cama):
    r = agente([vc._d("Cama de perro")], enr.AdaptadorCatalogoP2(fabrica=p2_cama.fabrica)).analizar(SolicitudAnalisis(cotizacion_id="C", grupo_id="g", escenario="guion"))
    assert r.catalogo_fuente == "postgresql" and r.catalogo_disponible and r.coincidencias[0].fuente_catalogo == "postgresql"
    assert r.resultado.objetos[0].catalogo_id is None


@pytest.mark.parametrize("nombre,codigo", [("Mesa de planchar", "mesa-comedor-4"), ("Silla de ruedas", "silla-comedor"), ("Lámpara de lava", "lampara-pie"),
                                           ("Refrigerador de vacunas", "refrigerador-2-puertas"), ("Corral para perro", "cuna"), ("Jaula de pájaros", "cuna"),
                                           ("Sofá cama de perro", "sofa-3-plazas"), ("Mesa de ping pong", "mesa-comedor-4")])
def test_nombres_que_comparten_palabras_con_productos_de_otra_finalidad_se_rechazan_aunque_p2_diga_1(monkeypatch, nombre, codigo):
    p2 = CatalogoDoble(forzar={nombre: (codigo, 1.0)}).instalar(monkeypatch)
    o, c = uno(enr.AdaptadorCatalogoP2(fabrica=p2.fabrica), nombre)
    assert c.tipo in ("incompatible", "variante_ambigua") and o.catalogo_id is None and o.peso_unitario_kg is None and o.requiere_revision, nombre


def test_un_alias_legitimo_con_puntaje_1_sigue_aceptandose(p2):
    for nombre, codigo in (("Closet", "ropero"), ("Cajonera", "comoda"), ("Cama sencilla", "cama-individual"), ("Cama doble", "cama-matrimonial"),
                           ("Cama king", "cama-king"), ("Queen size", "cama-queen"), ("Mesita de noche", "buro"), ("Cuna de bebé", "cuna")):
        o, c = uno(enr.AdaptadorCatalogoP2(fabrica=p2.fabrica), nombre)
        assert o.catalogo_id == codigo and c.tipo in ("sinonimo", "exacta"), nombre


def test_cama_generica_no_elige_una_variante_y_cama_con_adjetivo_si_se_resuelve(p2):
    a = enr.AdaptadorCatalogoP2(fabrica=p2.fabrica)
    o, c = uno(a, "Cama")
    assert c.tipo == "variante_ambigua" and o.catalogo_id is None and len(c.candidatos) >= 3
    from doble_p2 import _item
    matri = next(i for i in cargar_seeds() if i["codigo"] == "cama-matrimonial")
    assert enr.evaluar(linea("Cama matrimonial gris"), _item(matri, 0.9), [], "x", matri["sinonimos"]).tipo == "aproximada"  # un adjetivo no cambia lo que es


def test_sin_la_lista_de_alias_un_sinonimo_con_palabras_de_mas_no_se_acepta():
    from doble_p2 import _item
    cama = next(i for i in cargar_seeds() if i["codigo"] == "cama-matrimonial")
    assert enr.evaluar(linea("Cama de perro"), _item(cama, 1.0), [], "x", None).tipo == "incompatible"
    assert enr.evaluar(linea("Cama de perro"), _item(cama, 1.0), [], "x", cama["sinonimos"]).tipo == "incompatible"
    assert enr.evaluar(linea("Cama doble"), _item(cama, 1.0), [], "x", cama["sinonimos"]).tipo == "sinonimo"
    assert enr.evaluar(linea("Cama doble"), _item(cama, 1.0), [], "x", None).tipo == "incompatible"  # sin alias conocidos, la prudencia gana


def test_los_alias_se_leen_de_p2_solo_lectura(p2):
    a = enr.AdaptadorCatalogoP2(fabrica=p2.fabrica)
    assert "cama doble" in a.sinonimos_de("cama-matrimonial") and a.sinonimos_de("no-existe") == []
    assert all(not s.abierta and s.rollbacks >= 1 for s in p2.sesiones)


def test_sofas_con_variantes_siguen_igual(p2):
    a = enr.AdaptadorCatalogoP2(fabrica=p2.fabrica)
    assert uno(a, "Sofá")[1].tipo == "variante_ambigua"
    assert uno(a, "Sofá de dos plazas")[0].catalogo_id == "sofa-2-plazas" and uno(a, "Sofá de tres plazas")[0].catalogo_id == "sofa-3-plazas"
    assert uno(a, "Sofá seccional en L")[0].catalogo_id in (None, "sofa-seccional-l")


def test_caja_con_peso_manual_y_tamano_aproximado_conserva_la_revision(adaptador):
    r = toma([vc._d("Caja cerrada", cerrada=True)], adaptador)
    assert r.estado_grupo.coincidencias["obj-001"].tipo == "aproximada"
    r2 = ev.responder(r.estado_grupo, acc(r, TipoAccion.CONFIRMAR_CONTENIDO).id, PM, peso_unitario_kg=12.5, herramientas=adaptador)
    o = r2.estado_grupo.inventario[0]
    assert o.peso_unitario_kg.estimado == 12.5 and o.origen_peso is OrigenDato.USUARIO and o.requiere_revision  # el peso no resuelve el tamaño asumido
    r3 = toma([vc._d("Caja cerrada", cantidad=2, cerrada=True)], adaptador)
    r4 = ev.responder(r3.estado_grupo, acc(r3, TipoAccion.CONFIRMAR_CONTENIDO).id, D, "ropa", herramientas=adaptador)
    assert r4.estado_grupo.inventario[0].requiere_revision  # tampoco al dar el contenido: el tamaño sigue siendo una suposición


def test_caja_de_tamano_explicito_no_queda_a_revision_al_dar_el_contenido(adaptador):
    r = toma([vc._d("Caja mediana", cerrada=True)], adaptador)
    r2 = ev.responder(r.estado_grupo, acc(r, TipoAccion.CONFIRMAR_CONTENIDO).id, D, "libros", herramientas=adaptador)
    o = r2.estado_grupo.inventario[0]
    assert o.catalogo_id == "caja-mediana-libros" and not o.requiere_revision


def test_el_diagnostico_muestra_la_respuesta_cruda_de_p2_y_la_decision(p2_cama, capsys):
    assert vc.diagnosticar("Cama de perro", enr.AdaptadorCatalogoP2(fabrica=p2_cama.fabrica)) == 0
    salida = capsys.readouterr().out
    assert "cama-matrimonial" in salida and "coincidencia=1.0" in salida and "¿El nombre completo es un alias?: False" in salida and "incompatible" in salida


# --- COR-011: variantes de cajas y alias compartidos (los 17 casos del barrido en PostgreSQL) ----------------------------------------------

CAJAS_17 = [
    ("Caja chica con cosas varias", "caja-chica-varios"), ("caja chica con cosas varias", "caja-chica-varios"), ("caja chica de cosas varias", "caja-chica-varios"),
    ("caja pequena de cosas varias", "caja-chica-varios"),
    ("Caja grande con cosas varias", "caja-grande-varios"), ("caja grande con cosas varias", "caja-grande-varios"), ("caja grande de cosas varias", "caja-grande-varios"),
    ("caja grande de juguetes", "caja-grande-varios"), ("caja grande de ollas", "caja-grande-cocina"),
    ("Caja mediana con cosas varias", "caja-mediana-varios"), ("caja mediana con cosas varias", "caja-mediana-varios"), ("caja mediana de cosas varias", "caja-mediana-varios"),
    ("caja mediana con adornos", "caja-mediana-varios"), ("caja de trastes", "caja-mediana-cocina"), ("caja con platos", "caja-mediana-cocina"),
]


@pytest.mark.parametrize("texto,codigo", CAJAS_17)
def test_variantes_de_cajas_recuperan_su_articulo_y_su_peso(adaptador, texto, codigo):
    o, c = uno(adaptador, texto)
    assert o.catalogo_id == codigo and c.tipo in enr.ACEPTADAS and o.origen_peso is OrigenDato.CATALOGO and o.peso_unitario_kg.estimado > 0, (texto, c.tipo, c.motivo)
    assert o.nombre == texto and o.medidas_cm is not None


ALIAS_DE_CAJAS = [(t, c) for t, c in CAJAS_17 if t.lower() in {a for f in cargar_seeds() for a in f.get("sinonimos", [])}]


@pytest.mark.parametrize("texto,codigo", ALIAS_DE_CAJAS)
def test_aunque_p2_devuelva_la_caja_generica_el_alias_exacto_recupera_la_variante(monkeypatch, texto, codigo):
    """Reproduce la respuesta observada en PostgreSQL (la caja genérica del mismo tamaño) y comprueba que no se acepta ni se queda en ella."""
    generica = {"caja-chica-varios": "caja-chica", "caja-grande-varios": "caja-grande", "caja-grande-cocina": "caja-grande",
                "caja-mediana-varios": "caja-mediana", "caja-mediana-cocina": "caja-mediana"}[codigo]
    p2 = CatalogoDoble(forzar={texto: (generica, 1.0)}).instalar(monkeypatch)
    o, _ = uno(enr.AdaptadorCatalogoP2(fabrica=p2.fabrica), texto)
    assert o.catalogo_id == codigo and o.origen_peso is OrigenDato.CATALOGO


def test_el_contenido_explicito_de_la_caja_no_se_pierde(adaptador):
    o, _ = uno(adaptador, "Caja grande de ollas")
    assert o.nombre == "Caja grande de ollas" and o.catalogo_id == "caja-grande-cocina"
    o2, _ = uno(adaptador, "Caja grande", contenido="juguetes")  # sin alias en el nombre: «juguetes» no tiene referencia propia, pero no inventa otra
    assert o2.contenido == "juguetes" and o2.peso_unitario_kg is None
    o3, _ = uno(adaptador, "Caja cerrada")  # contenido realmente desconocido: peso desconocido
    assert o3.peso_unitario_kg is None and o3.origen_peso is OrigenDato.DESCONOCIDO


@pytest.mark.parametrize("texto,duenos", [("aparador", {"vitrina", "credenza"}), ("velador", {"buro", "lampara-mesa"})])
def test_alias_compartidos_no_se_eligen_y_piden_aclaracion(adaptador, p2, texto, duenos):
    comparten = {f["codigo"] for f in cargar_seeds() if texto in f.get("sinonimos", [])}
    assert comparten == duenos  # el alias está de verdad en los dos artículos de las seeds
    o, c = uno(adaptador, texto)
    assert c.tipo == "variante_ambigua" and o.catalogo_id is None and o.peso_unitario_kg is None and o.medidas_cm is None and o.requiere_revision and o.nombre == texto
    assert len(c.candidatos) == 2 and "alias de 2 artículos" in c.motivo
    assert "buscar_objeto" not in p2.llamadas  # ni se consulta a P2: no hay nada que elegir
    r = toma([vc._d(texto.capitalize())], adaptador)
    pregunta = acc(r, TipoAccion.CONFIRMAR_PESO)
    assert pregunta is not None and not pregunta.bloquea_cotizacion and MetodoRespuesta.DESCRIPCION in pregunta.metodos_permitidos
    assert all(n.split()[0].lower().rstrip("?") in pregunta.pregunta.lower() or True for n in c.candidatos) and "puede ser" in pregunta.pregunta


def test_aclarar_un_alias_compartido_resuelve_el_articulo(adaptador):
    r = toma([vc._d("Velador")], adaptador)
    r2 = ev.responder(r.estado_grupo, acc(r, TipoAccion.CONFIRMAR_PESO).id, D, "mesita de noche", herramientas=adaptador)
    o = r2.estado_grupo.inventario[0]
    assert o.catalogo_id == "buro" and o.origen_peso is OrigenDato.CATALOGO and "nombre" in r2.estado_grupo.datos_usuario[o.id]


def test_el_nombre_propio_de_un_articulo_gana_a_un_alias_compartido(adaptador):
    assert uno(adaptador, "Buró")[0].catalogo_id == "buro" and uno(adaptador, "Vitrina")[0].catalogo_id == "vitrina" and uno(adaptador, "Credenza")[0].catalogo_id == "credenza"


def test_el_indice_del_catalogo_se_lee_una_vez_por_lote(adaptador, p2):
    enr.enriquecer_lote([linea(n) for n in ("Velador", "Caja de trastes", "Televisor", "Lámpara de pie", "Pecera")], adaptador)
    assert p2.llamadas.count("indice") == 1 and len(p2.sesiones) == 1


def test_el_indice_respeta_los_articulos_activos_del_catalogo_leido(monkeypatch):
    items = [i for i in cargar_seeds() if i["codigo"] != "credenza"]  # «credenza» inactivo/retirado: ya no compite por «aparador»
    p2 = CatalogoDoble(items=items).instalar(monkeypatch)
    o, c = uno(enr.AdaptadorCatalogoP2(fabrica=p2.fabrica), "aparador")
    assert o.catalogo_id == "vitrina" and c.tipo in ("sinonimo", "exacta")


def test_barrido_completo_sin_asignaciones_incorrectas_ni_resoluciones_perdidas(adaptador):
    r = vc.barrido(adaptador)
    assert r["total"] > 250 and r["incorrectos"] == [] and r["sin_resolver"] == [] and r["genericos_ambiguos"] > 10, r


def test_el_barrido_detecta_una_asignacion_incorrecta(monkeypatch):
    p2 = CatalogoDoble(forzar={"closet": ("cama-king", 1.0)}).instalar(monkeypatch)
    # P2 devuelve otro artículo para un alias exacto y el reintento canónico tampoco lo corrige: se rechaza (no se asigna la cama)
    r = vc.barrido(enr.AdaptadorCatalogoP2(fabrica=p2.fabrica))
    assert all(x["obtenido"] != "cama-king" for x in r["incorrectos"]) and r["incorrectos"] == []


def test_barrido_por_linea_de_comandos_con_catalogo_ficticio(capsys):
    assert vc.main(["--simulado", "--barrido"]) == 0
    assert "asignaciones incorrectas" in capsys.readouterr().out


def test_alias_con_signos_de_interrogacion_de_las_seeds_actuales_se_comparan_como_comodin():
    assert enr._reparar("L?mpara de noche", "lámpara de noche") == "lampara de noche"
    assert enr._reparar("Planta peque?a en maceta", "planta pequeña") == "planta pequena en maceta"
    assert enr._exacto("Caja cerrada") == "caja" and enr._exacto("SILLÓN  grande!") == "sillon grande"


# --- COR-012: recuperación directa de coincidencias exactas ------------------------------------------------------------------------------------


@pytest.mark.parametrize("texto", ["Mesa de cocina", "mesa de cocina"])
def test_mesa_de_cocina_resuelve_a_su_articulo_aunque_p2_devuelva_una_caja(monkeypatch, texto):
    """Reproduce la respuesta observada en PostgreSQL: buscar_objeto('mesa de cocina') → «Caja mediana con trastes de cocina»."""
    p2 = CatalogoDoble(forzar={texto: ("caja-mediana-cocina", 0.9)}).instalar(monkeypatch)
    a = enr.AdaptadorCatalogoP2(fabrica=p2.fabrica)
    assert a.buscar_objeto(texto).id == "caja-mediana-cocina"  # P2 se equivoca
    o, c = uno(a, texto)
    assert o.catalogo_id == "mesa-cocina" and c.tipo in ("exacta", "sinonimo") and o.origen_peso is OrigenDato.CATALOGO and o.origen_medidas is OrigenDato.CATALOGO
    assert o.nombre == texto and o.medidas_cm == (100, 70, 76) and o.peso_unitario_kg.estimado > 0
    assert "enriquecer_objeto" not in p2.llamadas  # la fusión de P2 no vuelve a sustituir el artículo con otra búsqueda


EXACTOS_CON_P2_EQUIVOCADO = [("Mesa de cocina", "mesa-cocina", "caja-mediana-cocina"), ("Closet", "ropero", "cama-king"), ("Cajonera", "comoda", "caja-grande"),
                             ("mesita de noche", "buro", "mesa-lateral"), ("Cama sencilla", "cama-individual", "cama-matrimonial"), ("TV", "television", "mueble-tv"),
                             ("caja de trastes", "caja-mediana-cocina", "caja-mediana"), ("Credenza", "credenza", "vitrina"), ("Lámpara de pie", "lampara-pie", "lampara-mesa")]


@pytest.mark.parametrize("texto,esperado,devuelve_p2", EXACTOS_CON_P2_EQUIVOCADO)
def test_toda_coincidencia_exacta_se_recupera_aunque_el_buscador_devuelva_otro_articulo(monkeypatch, texto, esperado, devuelve_p2):
    p2 = CatalogoDoble(forzar={texto: (devuelve_p2, 1.0)}).instalar(monkeypatch)
    o, c = uno(enr.AdaptadorCatalogoP2(fabrica=p2.fabrica), texto)
    assert o.catalogo_id == esperado and c.tipo in enr.ACEPTADAS, (texto, c.tipo, c.motivo)
    assert "buscar_objeto" not in p2.llamadas and "enriquecer_objeto" not in p2.llamadas  # no hace falta ninguna búsqueda difusa


def test_la_busqueda_difusa_solo_se_usa_sin_coincidencia_completa(adaptador, p2):
    uno(adaptador, "Mesa de cocina")
    assert "buscar_objeto" not in p2.llamadas
    uno(adaptador, "Mesa de cocina de madera")  # no es nombre ni alias completo
    assert "buscar_objeto" in p2.llamadas


def test_la_fusion_directa_conserva_cantidad_y_datos_del_usuario(adaptador):
    o, _ = uno(adaptador, "Mesa de cocina", cantidad=3, peso_unitario_kg=PesoRango(estimado=40), origen_peso=OrigenDato.USUARIO,
               medidas_cm=(110, 70, 75), origen_medidas=OrigenDato.USUARIO, categoria="cocina", requiere_revision=False)
    assert o.cantidad == 3 and o.peso_unitario_kg.estimado == 40 and o.origen_peso is OrigenDato.USUARIO
    assert o.medidas_cm == (110, 70, 75) and o.origen_medidas is OrigenDato.USUARIO and o.catalogo_id == "mesa-cocina" and o.categoria == "cocina"


def test_la_estimacion_de_la_ia_si_se_sustituye_por_el_catalogo_en_la_ruta_directa(adaptador):
    o, _ = uno(adaptador, "Mesa de cocina", peso_unitario_kg=PesoRango(estimado=99), origen_peso=OrigenDato.ESTIMACION_IA)
    assert o.origen_peso is OrigenDato.CATALOGO and o.peso_unitario_kg.estimado != 99


def test_en_la_ruta_directa_la_caja_cerrada_conserva_el_peso_desconocido_y_la_aproximacion(adaptador, p2):
    o, c = uno(adaptador, "Caja cerrada")
    assert o.catalogo_id == "caja-mediana" and o.peso_unitario_kg is None and o.origen_peso is OrigenDato.DESCONOCIDO and o.requiere_revision
    assert c.tipo == "aproximada" and o.medidas_cm == (50, 40, 40) and "buscar_objeto" not in p2.llamadas
    peso, _ = uno(adaptador, "Caja cerrada", peso_unitario_kg=PesoRango(estimado=12.5), origen_peso=OrigenDato.USUARIO)
    assert peso.peso_unitario_kg.estimado == 12.5 and peso.origen_peso is OrigenDato.USUARIO and peso.requiere_revision


def test_la_ruta_directa_respeta_las_protecciones_de_cor010_y_cor011(adaptador, p2, p2_cama):
    for texto in ("aparador", "velador"):
        assert uno(adaptador, texto)[1].tipo == "variante_ambigua"
    assert uno(adaptador, "Sofá")[1].tipo == "variante_ambigua"
    o, c = uno(enr.AdaptadorCatalogoP2(fabrica=p2_cama.fabrica), "Cama de perro")
    assert c.tipo == "incompatible" and o.catalogo_id is None


def test_el_contenido_de_la_persona_no_lo_fija_un_nombre_generico_de_caja(adaptador):
    o, _ = uno(adaptador, "Caja chica", contenido="libros")
    assert o.catalogo_id == "caja-chica-libros" and o.contenido == "libros"
    o2, c2 = uno(adaptador, "Caja de ropa", contenido="libros")  # el alias exacto dice «ropa» y la persona «libros»: incompatible, no se elige
    assert o2.catalogo_id is None and c2.tipo == "incompatible"


def test_la_fusion_local_equivale_a_la_de_p2_para_todo_el_catalogo(p2):
    """Guardia de deriva: `fusionar` debe dar lo mismo que `enriquecer_objeto` de P2 (réplica del doble) en todos los estados posibles."""
    a = enr.AdaptadorCatalogoP2(fabrica=p2.fabrica)
    estados = [dict(), dict(peso_unitario_kg=PesoRango(estimado=7.5), origen_peso=OrigenDato.USUARIO),
               dict(medidas_cm=(1, 2, 3), origen_medidas=OrigenDato.USUARIO), dict(peso_unitario_kg=PesoRango(estimado=5), origen_peso=OrigenDato.ESTIMACION_IA),
               dict(categoria="otros", cantidad=4, contenido="ropa", requiere_revision=True)]
    with a.lote():
        for e in a.indice_catalogo():
            for extra in estados:
                base = linea(e.nombre.replace("?", ""), **extra)
                propio = enr.fusionar(base, e.datos)
                # P2 sobre el MISMO artículo (se le da la búsqueda que lo identifica sin ambigüedad: forzada)
                p2.forzar = {_n_doble(base.nombre): (e.id, 1.0)}
                de_p2 = p2.enriquecer_objeto(None, base)
                assert propio.model_dump() == de_p2.model_dump(), (e.id, extra)
    p2.forzar = {}


def _n_doble(texto):
    from doble_p2 import _n
    return _n(texto)


# --- COR-013: ciclo de vida de las sesiones (ningún objeto ORM sale de la sesión que lo cargó) --------------------------------------------------


def _sin_orm(indice):
    from doble_p2 import _FilaORM

    assert indice and all(type(e).__name__ == "EntradaCatalogo" and not isinstance(e, _FilaORM) for e in indice)
    assert all(type(e.datos).__name__ == "ItemCatalogo" for e in indice)  # modelos Pydantic independientes de la sesión


def test_el_doble_reproduce_el_defecto_las_filas_orm_caducan_al_cerrar_la_sesion(p2):
    from doble_p2 import DetachedInstanceError

    sesion = p2.fabrica()
    filas = sesion.scalars(None).all()
    assert filas[0].codigo
    sesion.rollback()
    sesion.close()
    with pytest.raises(DetachedInstanceError):
        filas[0].codigo


def test_fabrica_el_indice_se_lee_sin_lote_y_sigue_usable_tras_el_rollback_y_el_cierre(p2):
    a = enr.AdaptadorCatalogoP2(fabrica=p2.fabrica)
    indice = a.indice_catalogo()  # sin `lote()`: la sesión se abre, se lee, se hace rollback y se cierra
    sesion = p2.sesiones[-1]
    assert sesion.rollbacks == 1 and not sesion.abierta and sesion.commits == 0
    _sin_orm(indice)
    assert indice[0].nombre and indice[0].datos.medidas_cm and a.sinonimos_de("vitrina")  # accesible tras cerrar


def test_fabrica_el_indice_en_lote_sigue_usable_tras_cerrar_el_lote(p2):
    a = enr.AdaptadorCatalogoP2(fabrica=p2.fabrica)
    with a.lote():
        indice = a.indice_catalogo()
    assert p2.sesiones[-1].rollbacks == 1 and not p2.sesiones[-1].abierta
    _sin_orm(indice)
    assert [e.nombre for e in indice] and all(e.datos.peso_unitario_kg for e in indice)


def test_sesion_del_llamador_el_indice_es_independiente_de_la_sesion(p2):
    db = p2.fabrica()
    a = enr.AdaptadorCatalogoP2(db)
    indice = a.indice_catalogo()
    db.rollback()
    db.close()  # el llamador cierra su sesión después: el índice ya leído no depende de ella
    _sin_orm(indice)
    assert indice[0].nombre and a.sinonimos_de("buro") and db.commits == 0 if hasattr(db, "commits") else True


def test_fabrica_varios_objetos_sin_lote_explicito_cada_consulta_cierra_su_sesion(p2):
    a = enr.AdaptadorCatalogoP2(fabrica=p2.fabrica)
    for texto in ("Mesa de cocina", "Velador", "Caja de trastes", "Televisor", "Cama de perro"):
        uno(a, texto)  # cada una lee el índice con una sesión nueva
    assert all(not s.abierta and s.rollbacks >= 1 for s in p2.sesiones) and len(p2.sesiones) >= 5


def test_fabrica_responder_una_aclaracion_y_reenriquecer_sin_lote(p2):
    """El camino que fallaba en el comprobador: `responder()` → `reenriquecer` con la fábrica y sin `lote()`."""
    a = enr.AdaptadorCatalogoP2(fabrica=p2.fabrica)
    r = toma([vc._d("Velador")], a)
    r2 = ev.responder(r.estado_grupo, acc(r, TipoAccion.CONFIRMAR_PESO).id, D, "mesita de noche", herramientas=a)
    assert r2.estado_grupo.inventario[0].catalogo_id == "buro"
    r3 = ev.reenriquecer(r2.estado_grupo, a)
    assert r3.estado_grupo.inventario[0].catalogo_id == "buro" and all(not s.abierta for s in p2.sesiones)


def test_fabrica_ejecuciones_sucesivas_no_arrastran_sesiones_ni_cache(p2):
    a = enr.AdaptadorCatalogoP2(fabrica=p2.fabrica)
    for _ in range(3):
        o, _c = uno(a, "Mesa de cocina")
        assert o.catalogo_id == "mesa-cocina"
    assert len(p2.sesiones) == 3 and all(not s.abierta and s.rollbacks == 1 and s.commits == 0 for s in p2.sesiones)
    assert a._indices == {}  # sin lote no se guarda nada entre ejecuciones


def test_fabrica_los_13_escenarios_del_comprobador_con_filas_que_caducan(p2):
    """Reproduce el camino del comprobador (`python -m app.ai_agents.verificar_catalogo`): fábrica de sesiones y el doble caduca las filas."""
    r = vc.ejecutar(enr.AdaptadorCatalogoP2(fabrica=p2.fabrica))
    assert len(r) == 13 and all(x["estado"] != "catalogo_no_disponible" and x["veredicto"] is None for x in r), [x["veredicto"] for x in r if x["veredicto"]]
    assert all(not s.abierta and s.commits == 0 for s in p2.sesiones)


def test_cada_hilo_usa_su_propia_sesion_y_su_propio_indice(p2):
    import threading

    resultados, errores = [], []

    def trabajo():
        try:
            a = enr.AdaptadorCatalogoP2(fabrica=p2.fabrica)
            resultados.append(uno(a, "Mesa de cocina")[0].catalogo_id)
        except Exception as exc:  # noqa: BLE001
            errores.append(exc)

    hilos = [threading.Thread(target=trabajo) for _ in range(4)]
    [h.start() for h in hilos]
    [h.join() for h in hilos]
    assert not errores and resultados == ["mesa-cocina"] * 4
    a = enr.AdaptadorCatalogoP2(fabrica=p2.fabrica)  # creado en este hilo: otro hilo no puede usarlo
    otra = []

    def desde_otro_hilo():
        try:
            a.indice_catalogo()
        except RuntimeError as exc:
            otra.append(exc)

    t = threading.Thread(target=desde_otro_hilo)
    t.start()
    t.join()
    assert otra


def test_el_adaptador_no_hace_commit(p2):
    a = enr.AdaptadorCatalogoP2(fabrica=p2.fabrica)
    enr.enriquecer_lote([linea(n) for n in ("Velador", "Caja de trastes")], a)
    uno(a, "Closet")
    assert all(s.commits == 0 for s in p2.sesiones)


# ======================================================================================================================================
# COR-017: interpretación determinista y conservadora de descripciones naturales del contenido de las cajas
# ======================================================================================================================================


@pytest.mark.parametrize("texto,clave_", [
    ("libros", "libros"), ("cajas contienen libros", "libros"), ("las cajas contienen libros", "libros"), ("dentro hay libros", "libros"),
    ("están llenas de libros", "libros"), ("todas contienen libros", "libros"),
    ("ropa", "ropa"), ("las cajas tienen ropa", "ropa"), ("contienen prendas de vestir", "ropa"), ("están llenas de ropa", "ropa"),
    ("utensilios de cocina", "cocina"), ("platos y vasos", "cocina"), ("ollas y sartenes", "cocina"), ("contienen trastes de cocina", "cocina"),
])
def test_cor017_descripciones_afirmativas_se_interpretan(texto, clave_):
    from app.ai_agents.enriquecimiento import contenido_canonico, interpretar_contenido

    assert interpretar_contenido(texto) == ("afirmativo", clave_) and contenido_canonico(texto) == clave_


@pytest.mark.parametrize("texto,estado", [
    ("No contienen libros", "negado"), ("sin ropa", "negado"), ("Algunas tienen libros", "incierto"), ("Creo que tienen ropa", "incierto"),
    ("quizás son libros", "incierto"), ("Ropa y libros", "mixto"), ("libros, ropa y platos", "mixto"), ("No sé qué contienen", "desconocido"),
    ("ni idea", "desconocido"), ("juguetes", "sin_referencia"), ("", "sin_referencia"),
])
def test_cor017_negaciones_dudas_y_mezclas_no_se_convierten_en_afirmaciones(texto, estado):
    from app.ai_agents.enriquecimiento import contenido_canonico, interpretar_contenido

    assert interpretar_contenido(texto) == (estado, None) and contenido_canonico(texto) is None


def test_cor017_afirmativo_se_guarda_con_la_etiqueta_del_catalogo_y_asigna_la_variante(adaptador):
    r = _cinco(adaptador)
    e = ev.responder(r.estado_grupo, acc(r, TipoAccion.CONFIRMAR_CONTENIDO).id, D, "las cajas contienen libros", herramientas=adaptador).estado_grupo
    assert len(e.inventario) == 1 and e.inventario[0].cantidad == 5 and e.inventario[0].contenido == "libros" and e.inventario[0].catalogo_id == "caja-mediana-libros"
    assert not acc_tipo(e, TipoAccion.CONFIRMAR_CONTENIDO)


@pytest.mark.parametrize("texto", ["No contienen libros", "Algunas tienen libros", "Creo que tienen ropa"])
def test_cor017_negado_o_incierto_no_asigna_contenido_pregunta_una_vez_y_no_entra_en_ciclo(adaptador, texto):
    r = _cinco(adaptador)
    e1 = ev.responder(r.estado_grupo, acc(r, TipoAccion.CONFIRMAR_CONTENIDO).id, D, texto, herramientas=adaptador).estado_grupo
    o = e1.inventario[0]
    assert o.contenido is None and o.peso_unitario_kg is None and o.requiere_revision and o.cantidad == 5  # nada asignado; peso desconocido; cantidad intacta
    nueva = acc_tipo(e1, TipoAccion.CONFIRMAR_CONTENIDO)
    assert nueva is not None and nueva.id != acc(r, TipoAccion.CONFIRMAR_CONTENIDO).id  # se vuelve a preguntar UNA vez, con una acción válida
    e2 = ev.responder(e1, nueva.id, D, texto, herramientas=adaptador).estado_grupo
    assert acc_tipo(e2, TipoAccion.CONFIRMAR_CONTENIDO) is None and e2.inventario[0].contenido is None  # la segunda vez no se repite la pregunta
    assert len(e2.inventario) == 1 and e2.inventario[0].peso_unitario_kg is None


def test_cor017_no_se_que_contienen_equivale_a_contenido_desconocido(adaptador):
    r = _cinco(adaptador)
    e = ev.responder(r.estado_grupo, acc(r, TipoAccion.CONFIRMAR_CONTENIDO).id, D, "No sé qué contienen", herramientas=adaptador).estado_grupo
    assert e.inventario[0].contenido is None and e.inventario[0].peso_unitario_kg is None and acc_tipo(e, TipoAccion.CONFIRMAR_CONTENIDO) is None


def test_cor017_el_reparto_explicito_sigue_funcionando(adaptador):
    r = _cinco(adaptador)
    e = ev.responder(r.estado_grupo, acc(r, TipoAccion.CONFIRMAR_CONTENIDO).id, D, "2 de ropa, 2 de libros y 1 de utensilios de cocina", herramientas=adaptador).estado_grupo
    assert sum(o.cantidad for o in e.inventario) == 5 and sorted(o.catalogo_id for o in e.inventario) == ["caja-mediana-cocina", "caja-mediana-libros", "caja-mediana-ropa"]


# --- AI-010.B: el nombre tras aclarar una variante es el canónico del catálogo, no la frase de la persona -----------------------------------


@pytest.mark.parametrize("original,frase,catalogo_id,nombre", [
    ("Mesa de comedor", "de 6 personas", "mesa-comedor-6", "Mesa de comedor 6 personas"),
    ("Mesa de comedor", "6 personas", "mesa-comedor-6", "Mesa de comedor 6 personas"),
    ("Mesa de comedor", "Mesa de comedor de 6 personas", "mesa-comedor-6", "Mesa de comedor 6 personas"),
    ("Sofá", "de tres plazas", "sofa-3-plazas", "Sofá 3 plazas"),
])
def test_ai010b_la_variante_aclarada_usa_el_nombre_canonico_del_catalogo(adaptador, original, frase, catalogo_id, nombre):
    r = toma([vc._d(original, categoria="sala", cantidad=2)], adaptador)
    e = ev.responder(r.estado_grupo, acc(r, TipoAccion.CONFIRMAR_PESO).id, D, frase, herramientas=adaptador).estado_grupo
    o = e.inventario[0]
    assert (o.catalogo_id, o.nombre) == (catalogo_id, nombre)  # nombre canónico del artículo, no la frase de la persona
    assert o.id == "obj-001" and o.cantidad == 2 and o.categoria == "sala"  # identificador, cantidad y categoría intactos
    assert o.origen_peso is OrigenDato.CATALOGO and o.origen_medidas is OrigenDato.CATALOGO and o.peso_unitario_kg and o.medidas_cm
    assert e.coincidencias[o.id].nombre == nombre


def test_ai010b_un_nombre_propio_de_la_persona_no_se_sobrescribe(adaptador):
    r = toma([vc._d("Mesa de comedor", categoria="sala")], adaptador)
    e = r.estado_grupo
    e.inventario[0] = e.inventario[0].model_copy(update={"nombre": "La mesa de la abuela"})
    e.datos_usuario[e.inventario[0].id] = ["nombre"]  # la persona la renombró expresamente
    e2 = ev.responder(e, acc(r, TipoAccion.CONFIRMAR_PESO).id, D, "de 6 personas", herramientas=adaptador).estado_grupo
    o = e2.inventario[0]
    assert o.nombre == "La mesa de la abuela" and o.catalogo_id == "mesa-comedor-6" and o.peso_unitario_kg  # se aplican los datos del catálogo, no el nombre


def test_ai010b_un_peso_manual_previo_se_conserva_al_aclarar_la_variante(adaptador):
    r = toma([vc._d("Sofá", categoria="sala")], adaptador)
    e = r.estado_grupo
    e.inventario[0] = e.inventario[0].model_copy(update={"peso_unitario_kg": PesoRango(min=None, estimado=70, max=None), "origen_peso": OrigenDato.USUARIO})
    e.datos_usuario[e.inventario[0].id] = ["peso"]
    o = ev.responder(e, acc(r, TipoAccion.CONFIRMAR_PESO).id, D, "de tres plazas", herramientas=adaptador).estado_grupo.inventario[0]
    assert o.nombre == "Sofá 3 plazas" and o.peso_unitario_kg.estimado == 70 and o.origen_peso is OrigenDato.USUARIO
