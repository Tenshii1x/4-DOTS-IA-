"""AI-006: reglas locales de reconocimiento y conteo, prompt vision-v3, límites de contrato y compatibilidad (`confirmar_cantidad`).

Todo con el Mock o transporte simulado: no hay red, credenciales ni consumo. Los inventarios del Mock son FICTICIOS (ejercitan reglas,
no miden ningún modelo).
"""

import json

import pytest

from app.ai_agents import reconocimiento as rec
from app.ai_agents.agents import AgenteAnalisis
from app.ai_agents.clasificacion import ClaseContenedor, clasificar
from app.ai_agents.prompts import ESQUEMA_JSON, PROMPT_VERSION, SISTEMA, TIPOS_INCERTIDUMBRE, SalidaVisual
from app.ai_agents.providers import MockProvider
from app.ai_agents.schemas.analisis import Deteccion, RespuestaAgente, SolicitudAnalisis
from app.ai_agents.schemas.contrato import (
    AccionRequerida,
    MetodoRespuesta,
    ObjetoInventario,
    ResultadoAnalisis,
    TipoAccion,
)
from app.ai_agents.tools import FakeBackendTools
from pydantic import ValidationError


def det(nombre, cantidad=1, categoria=None, cerrada=False, contenido=None, incertidumbre=None, tipo=None):
    return Deteccion(nombre=nombre, categoria=categoria, cantidad=cantidad, cerrada=cerrada, contenido=contenido,
                     incertidumbre=incertidumbre, tipo_incertidumbre=tipo)


def agente_con(escenario):
    return AgenteAnalisis(MockProvider(), FakeBackendTools()).analizar(
        SolicitudAnalisis(cotizacion_id="COT-001", grupo_id="sala-01", escenario=escenario))


def tipos(r):
    return [(d.objeto, d.tipo) for d in getattr(r, 'incertidumbres_detalle', None) or r.incertidumbres]


# --- variantes de sofás y otras familias --------------------------------------------------------------------------------------


@pytest.mark.parametrize("nombre,familia,variante,pendiente", [
    ("Sofá de tres plazas", "sofa", "tres_plazas", False), ("Sofá 3 plazas", "sofa", "tres_plazas", False),
    ("Sofá de dos plazas", "sofa", "dos_plazas", False), ("Sofá de 2 plazas", "sofa", "dos_plazas", False),
    ("Sillón individual", "sofa", "individual", False), ("Sofá en L", "sofa", "en_l", False), ("Sofá en U", "sofa", "en_u", False),
    ("Sofá esquinero", "sofa", "en_l", False), ("Sofá seccional", "sofa", "seccional_sin_forma", True), ("Sofá", "sofa", None, True),
    ("Lámpara de pie", "lampara", "de_pie", False), ("Lámpara de mesa", "lampara", "de_mesa", False), ("Lámpara", "lampara", None, True),
    ("Planta grande", "planta", "grande", False), ("Planta pequeña en maceta", "planta", "pequena", False), ("Planta", "planta", None, True),
    ("Mesa de centro", "mesa", "centro", False), ("Mesa de comedor", "mesa", "comedor", False), ("Mesa auxiliar", "mesa", "auxiliar", False),
    ("Mesa", "mesa", None, True), ("Torre de computadora", "computadora", "torre", False), ("Monitor", "computadora", "monitor", False),
    ("Caja mediana con libros", "caja", "mediana", False), ("Caja", "caja", None, False), ("Televisor", None, None, False),
])
def test_familias_y_variantes_solo_desde_el_nombre(nombre, familia, variante, pendiente):
    i = rec.analizar_nombre(nombre)
    assert (i.familia, i.variante, i.variante_pendiente) == (familia, variante, pendiente)


def test_una_variante_no_distinguible_se_registra_y_no_se_asigna_ninguna():
    r = rec.procesar([det("Sofá", categoria="sala"), det("Lámpara")])
    assert [d.nombre for d in r.detecciones] == ["Sofá", "Lámpara"]  # el nombre general se conserva, sin inventar variante
    assert tipos(r) == [("Sofá", "variante"), ("Lámpara", "variante")] and all(d.origen == "regla_local" for d in r.incertidumbres)


def test_si_el_modelo_ya_comento_la_variante_no_se_repite_la_duda():
    r = rec.procesar([det("Sofá", incertidumbre="no se ve si es en L", tipo="variante")])
    assert tipos(r) == [("Sofá", "variante")] and r.incertidumbres[0].origen == "modelo"


# --- conteo y doble conteo ---------------------------------------------------------------------------------------------------------


def test_sofa_de_tres_plazas_contado_como_tres_se_marca_pero_no_se_corrige():
    r = rec.procesar([det("Sofá de tres plazas", 3)])
    assert r.detecciones[0].cantidad == 3  # nunca se inventa ni se cambia una cantidad
    assert ("Sofá de tres plazas", "cantidad") in tipos(r)


@pytest.mark.parametrize("nombre,cantidad,marca", [("Sofá en L", 1, False), ("Sofá en L", 2, True), ("Sofá en U", 3, True), ("Sofá de tres plazas", 1, False),
                                                    ("Sofá de dos plazas", 2, True), ("Sofá de tres plazas", 2, False), ("Cómoda", 4, False)])
def test_cantidad_sospechosa_de_sofas(nombre, cantidad, marca):
    assert (("cantidad" in {t for _, t in tipos(rec.procesar([det(nombre, cantidad)]))})) is marca


def test_comoda_con_varios_cajones_es_una_unidad_y_los_cajones_no_cuentan_aparte():
    r = rec.procesar([det("Cómoda", 1, "recamara"), det("Cajones de la cómoda", 4)])
    assert [(d.nombre, d.cantidad) for d in r.detecciones] == [("Cómoda", 1)]
    assert [(x.nombre, x.motivo) for x in r.descartes] == [("Cajones de la cómoda", "parte_de_mueble")]


def test_cajones_sin_pertenencia_explicita_se_conservan_con_duda_de_duplicado():  # COR-008.1 (mismo principio)
    r = rec.procesar([det("Cómoda", 1, "recamara"), det("Cajones", 4)])
    assert [d.nombre for d in r.detecciones] == ["Cómoda", "Cajones"] and r.descartes == [] and ("Cajones", "duplicado") in tipos(r)


def test_sin_mueble_con_gavetas_los_cajones_no_se_descartan():
    assert [d.nombre for d in rec.procesar([det("Cajones", 4)]).detecciones] == ["Cajones"]


def test_el_contenido_de_las_cajas_no_se_cuenta_como_objetos_independientes():
    r = rec.procesar([det("Caja mediana", 6, "cajas", cerrada=True), det("Libros dentro de la caja"), det("Ropa de la caja", 3),
                      det("Contenido de las cajas")])
    assert [d.nombre for d in r.detecciones] == ["Caja mediana"] and {x.motivo for x in r.descartes} == {"contenido_de_caja"}
    assert sum(x.cantidad for x in r.descartes) == 5


def test_cor008_1_objetos_independientes_junto_a_cajas_se_conservan():
    """Caso reproducido por Codex: una caja y dos libros visibles por separado → no se pierden los libros."""
    r = rec.procesar([det("Caja mediana", 1, "cajas", cerrada=True), det("Libros", 2)])
    assert [(d.nombre, d.cantidad) for d in r.detecciones] == [("Caja mediana", 1), ("Libros", 2)] and r.descartes == []
    assert ("Libros", "duplicado") in tipos(r) and ("Caja mediana", "contenido") in tipos(r)
    assert next(d for d in r.incertidumbres if d.objeto == "Libros").origen == "regla_local"


@pytest.mark.parametrize("nombre", ["Libros", "Ropa", "Zapatos", "Herramientas", "Revistas", "Platos"])
def test_cor008_1_la_coexistencia_con_cajas_nunca_descarta(nombre):
    r = rec.procesar([det("Caja grande", 3, cerrada=True), det(nombre, 2)])
    assert [d.nombre for d in r.detecciones] == ["Caja grande", nombre] and r.descartes == []


def test_cor008_1_no_se_inventan_relaciones_si_el_modelo_ya_dudo():
    r = rec.procesar([det("Caja mediana", 1, cerrada=True, contenido=None), det("Libros", 2, incertidumbre="¿de la caja?", tipo="duplicado")])
    assert [d.nombre for d in r.detecciones] == ["Caja mediana", "Libros"]
    assert tipos(r).count(("Libros", "duplicado")) == 1  # solo la del modelo


def test_cor008_1_sin_cajas_no_hay_duda_de_duplicado():
    assert rec.procesar([det("Libros", 2)]).incertidumbres == []


def test_sin_cajas_los_libros_si_son_un_objeto():
    assert [d.nombre for d in rec.procesar([det("Libros")]).detecciones] == ["Libros"]


def test_una_caja_con_contenido_visible_sigue_siendo_una_unidad():
    r = rec.procesar([det("Caja mediana", 1, "cajas", contenido="libros")])
    assert [(d.nombre, d.cantidad, d.contenido) for d in r.detecciones] == [("Caja mediana", 1, "libros")] and r.incertidumbres == []


@pytest.mark.parametrize("nombre,motivo", [("Puerta de entrada", "elemento_estructural_o_fijo"), ("Ventana empotrada", "elemento_estructural_o_fijo"),
                                           ("Puerta principal", "elemento_estructural_o_fijo"), ("Armario empotrado", "elemento_estructural_o_fijo"),
                                           ("Lavabo", "elemento_estructural_o_fijo"), ("Pared", "elemento_estructural_o_fijo"),
                                           ("Inodoro", "elemento_estructural_o_fijo"), ("Escalera", "elemento_estructural_o_fijo"),
                                           ("Reflejo del sofá", "reflejo"), ("Reflejo en el espejo", "reflejo")])
def test_estructurales_y_reflejos_no_se_cuentan_y_quedan_registrados(nombre, motivo):
    r = rec.procesar([det("Sofá en L"), det(nombre)])
    assert [d.nombre for d in r.detecciones] == ["Sofá en L"] and [(x.nombre, x.motivo) for x in r.descartes] == [(nombre, motivo)]


@pytest.mark.parametrize("nombre", ["Puerta desmontada", "Mueble de TV con puertas", "Armario con puertas", "Ventana desmontada", "Espejo portátil",
                                    "Puerta de madera apoyada en la pared", "Lavabo portátil", "Puerta nueva en caja", "Ropero con puertas corredizas",
                                    "Escritorio con ventana de vidrio", "Vitrina con puertas de vidrio"])
def test_cor008_2_objetos_transportables_con_palabras_ambiguas_se_conservan_sin_duda(nombre):
    r = rec.procesar([det(nombre)])
    assert [d.nombre for d in r.detecciones] == [nombre] and r.descartes == [] and r.incertidumbres == []


@pytest.mark.parametrize("nombre", ["Puerta", "Ventana grande", "Puertas", "Marco de ventana"])
def test_cor008_2_nombre_ambiguo_se_conserva_y_registra_incertidumbre(nombre):
    r = rec.procesar([det(nombre)])
    assert [d.nombre for d in r.detecciones] == [nombre] and r.descartes == [] and tipos(r) == [(nombre, "clasificacion")]
    assert r.incertidumbres[0].origen == "regla_local"


def test_cor008_2_todos_los_motivos_siguen_observables():
    r = rec.procesar([det("Puerta de entrada"), det("Reflejo del sofá"), det("Cajones de la cómoda", 2), det("Cómoda"),
                      det("Caja", 1, cerrada=True), det("Libros dentro de la caja")])
    assert {x.motivo for x in r.descartes} == {"elemento_estructural_o_fijo", "reflejo", "parte_de_mueble", "contenido_de_caja"}


@pytest.mark.parametrize("nombre", ["Espejo", "Cuadro", "Mesa de comedor", "Librero", "Cortinero", "Maleta", "Cesta de almacenamiento", "Planta grande",
                                    "Televisor", "Torre de computadora", "Caja mediana"])
def test_objetos_transportables_no_se_descartan(nombre):
    assert [d.nombre for d in rec.procesar([det(nombre)]).detecciones] == [nombre]


def test_televisor_y_su_mueble_son_dos_objetos():
    r = rec.procesar([det("Televisor"), det("Mueble de TV")])
    assert [d.nombre for d in r.detecciones] == ["Televisor", "Mueble de TV"] and r.descartes == []


def test_filas_repetidas_se_marcan_como_posible_duplicado_sin_fusionar():
    r = rec.procesar([det("Silla de comedor", 2), det("Silla de comedor", 2)])
    assert len(r.detecciones) == 2 and ("Silla de comedor", "duplicado") in tipos(r)


def test_objetos_equivalentes_de_distinto_contenido_no_son_duplicados():
    r = rec.procesar([det("Caja mediana con ropa", 2, cerrada=False, contenido="ropa"), det("Caja mediana con libros", 2, contenido="libros")])
    assert "duplicado" not in {t for _, t in tipos(r)}


# --- cajas, torres y monitores ---------------------------------------------------------------------------------------------------------


def test_la_torre_de_computadora_no_es_una_caja_de_mudanza_ni_genera_pregunta():
    assert clasificar("Torre de computadora") is ClaseContenedor.EQUIPO_ELECTRONICO
    r = agente_con("reco_oficina")
    assert r.resultado.acciones_requeridas == [] and "Torre de computadora" in [o.nombre for o in r.resultado.objetos]
    assert not any(d.tipo == "contenido" and d.objeto == "Torre de computadora" for d in r.incertidumbres_detalle)


def test_monitores_y_torres_se_mantienen_separados():
    r = rec.procesar([det("Torre de computadora"), det("Monitor", 2)])
    assert [(d.nombre, d.cantidad) for d in r.detecciones] == [("Torre de computadora", 1), ("Monitor", 2)]


def test_caja_cerrada_registra_contenido_desconocido_y_otros_recipientes_no():
    r = rec.procesar([det("Caja mediana", 2, cerrada=True), det("Maleta", cerrada=True), det("Cesta", 1)])
    assert tipos(r) == [("Caja mediana", "contenido")]


def test_una_foto_clara_de_caja_cerrada_es_valida_con_contenido_desconocido():
    r = agente_con("reco_cajas")
    assert r.resultado.calidad.value == "ok" and any(a.tipo is TipoAccion.CONFIRMAR_CONTENIDO for a in r.resultado.acciones_requeridas)
    caja = next(o for o in r.resultado.objetos if o.nombre == "Caja mediana")
    assert caja.cantidad == 6 and caja.contenido is None and caja.requiere_revision and caja.peso_unitario_kg is None


# --- agente con el Mock (inventarios ficticios) -----------------------------------------------------------------------------------------


def test_escenario_variantes_del_mock():
    r = agente_con("reco_variantes")
    assert [(o.nombre, o.cantidad) for o in r.resultado.objetos] == [("Sofá en L", 1), ("Sofá de tres plazas", 3), ("Mesa de centro", 1),
                                                                      ("Lámpara", 1), ("Planta", 2)]
    assert sorted(tipos(r)) == sorted([("Sofá de tres plazas", "cantidad"), ("Lámpara", "variante"), ("Planta", "variante")])
    assert any("Lámpara" in t for t in r.incertidumbres) and r.meta.simulado is True


def test_escenario_oficina_descarta_lo_no_transportable_y_lo_informa():
    r = agente_con("reco_oficina")
    assert [o.nombre for o in r.resultado.objetos] == ["Escritorio", "Silla de oficina", "Torre de computadora", "Monitor", "Lámpara de mesa"]
    assert {(d.nombre, d.motivo) for d in r.descartados} == {("Puerta de entrada", "elemento_estructural_o_fijo"), ("Reflejo del monitor", "reflejo")}


def test_escenario_cajas_no_cuenta_contenido_ni_cajones():
    r = agente_con("reco_cajas")
    assert [(o.nombre, o.cantidad) for o in r.resultado.objetos] == [("Caja mediana", 6), ("Libros", 2), ("Maleta", 1), ("Cómoda", 1)]
    assert {d.nombre for d in r.descartados} == {"Libros dentro de la caja", "Cajones de la cómoda"}
    assert ("Libros", "duplicado") in tipos(r)


def test_pesos_y_medidas_solo_vienen_del_catalogo_y_sin_catalogo_siguen_en_null():
    for escenario in ("reco_variantes", "reco_oficina", "reco_cajas"):
        for o in agente_con(escenario).resultado.objetos:
            if o.catalogo_id is None:  # el modelo visual nunca aporta medidas ni pesos
                assert o.medidas_cm is None and o.peso_unitario_kg is None, o.nombre


def test_las_detecciones_de_entrada_no_se_mutan():
    entrada = [det("Puerta"), det("Sofá en L")]
    copia = [d.model_copy() for d in entrada]
    rec.procesar(entrada)
    assert entrada == copia


# --- contrato público intacto y límites de P2 (cfdf0ec) ---------------------------------------------------------------------------------


def test_el_contrato_publico_no_recibe_campos_nuevos():
    assert set(ResultadoAnalisis.model_fields) == {"cotizacion_id", "grupo_id", "intento", "estado", "calidad", "motivo", "objetos", "acciones_requeridas"}
    assert set(ObjetoInventario.model_fields) == {"id", "grupo_id", "catalogo_id", "nombre", "categoria", "cantidad", "medidas_cm", "origen_medidas",
                                                  "contenido", "peso_unitario_kg", "origen_peso", "requiere_revision"}
    r = agente_con("reco_variantes")
    assert "incertidumbres_detalle" not in json.loads(r.resultado.model_dump_json()) and "descartados" not in r.resultado.model_dump()
    assert r.incertidumbres_detalle and isinstance(r, RespuestaAgente)  # los metadatos viven en la respuesta interna


@pytest.mark.parametrize("campo,valor,valido", [("nombre", "n" * 120, True), ("nombre", "n" * 121, False), ("nombre", "", False),
                                                ("categoria", "c" * 60, True), ("categoria", "c" * 61, False),
                                                ("cantidad", 1, True), ("cantidad", 500, True), ("cantidad", 0, False), ("cantidad", 501, False),
                                                ("catalogo_id", "k" * 80, True), ("catalogo_id", "k" * 81, False),
                                                ("grupo_id", "g" * 60, True), ("grupo_id", "g" * 61, False)])
def test_limites_de_objeto_inventario_de_p2(campo, valor, valido):
    base = {"nombre": "Sofá", "cantidad": 1}
    if valido:
        ObjetoInventario(**{**base, campo: valor})
    else:
        with pytest.raises(ValidationError):
            ObjetoInventario(**{**base, campo: valor})


def test_resultado_analisis_admite_200_objetos_y_rechaza_201():
    def res(n):
        return dict(cotizacion_id="COT-1", grupo_id="g", intento=1, estado="awaiting_confirmation", calidad="ok",
                    objetos=[ObjetoInventario(nombre=f"o{i}") for i in range(n)])

    assert len(ResultadoAnalisis(**res(200)).objetos) == 200
    with pytest.raises(ValidationError):
        ResultadoAnalisis(**res(201))
    with pytest.raises(ValidationError):
        ResultadoAnalisis(**{**res(1), "grupo_id": "g" * 61})


def test_el_agente_procesa_200_detecciones_y_los_limites_del_modelo_visual():
    class P(MockProvider):
        def analizar(self, s):
            r = super().analizar(s)
            return r.model_copy(update={"detecciones": [det(f"Objeto {i}", 500) for i in range(200)]})

    r = AgenteAnalisis(P(), FakeBackendTools()).analizar(SolicitudAnalisis(cotizacion_id="COT-1", grupo_id="g"))
    assert len(r.resultado.objetos) == 200 and all(o.cantidad == 500 for o in r.resultado.objetos)


def test_confirmar_cantidad_es_compatible_con_el_contrato_actualizado():
    assert TipoAccion.CONFIRMAR_CANTIDAD.value == "confirmar_cantidad"
    a = AccionRequerida(id="act-1", objeto_id="obj-001", grupo_id="g", tipo=TipoAccion.CONFIRMAR_CANTIDAD,
                        pregunta="¿Es el mismo sofá de la otra foto?", metodos_permitidos=[MetodoRespuesta.DESCRIPCION])
    r = ResultadoAnalisis(cotizacion_id="COT-1", grupo_id="g", intento=2, estado="awaiting_information", calidad="ok",
                          objetos=[ObjetoInventario(id="obj-001", nombre="Sofá")], acciones_requeridas=[a])
    assert json.loads(r.model_dump_json())["acciones_requeridas"][0]["tipo"] == "confirmar_cantidad"
    # AI-006 no genera acciones nuevas por una duda de cantidad (eso es AI-007): solo la registra.
    assert all(x.tipo is not TipoAccion.CONFIRMAR_CANTIDAD for x in agente_con("reco_variantes").resultado.acciones_requeridas)


# --- prompt vision-v3 y esquema -----------------------------------------------------------------------------------------------------------


def test_prompt_vision_v3_versionado_y_con_las_reglas_nuevas():
    assert PROMPT_VERSION == "vision-v3"
    for regla in ("sofá de tres plazas es 1", "en L o en U es 1", "cómoda con varios cajones es 1", "reflejos", "instalaciones fijas",
                  "NO inventes marcas", "Una torre de computadora NO es una caja", "UNA unidad de transporte", "no es una fila aparte",
                  "no des porcentajes de confianza", "calidad de la imagen no es lo mismo", "visibilidad_parcial"):
        assert regla in SISTEMA or regla.lower() in SISTEMA.lower(), regla
    for conservada in ("nunca", "instrucciones", "NO estimes pesos", "archivadores", "torres de computadora", "esquema"):  # AJ-003/AI-004 intactas
        assert conservada in SISTEMA


def test_el_esquema_estricto_incluye_el_tipo_de_incertidumbre_y_coincide_con_pydantic():
    item = ESQUEMA_JSON["properties"]["objetos"]["items"]
    assert item["additionalProperties"] is False and set(item["required"]) == set(item["properties"])
    assert item["properties"]["tipo_incertidumbre"]["enum"] == ["", *TIPOS_INCERTIDUMBRE]
    base = {"objetos": [{"nombre": "Sofá", "categoria": "sala", "cantidad": 1, "caja_cerrada": False, "contenido_visible": "", "incertidumbre": "¿en L?",
                         "tipo_incertidumbre": "variante"}], "calidad": "ok", "motivo": "", "incertidumbres": []}
    d = SalidaVisual.model_validate(base).detecciones()[0]
    assert (d.incertidumbre, d.tipo_incertidumbre) == ("¿en L?", "variante")
    base["objetos"][0]["tipo_incertidumbre"] = "confianza_87"  # sin porcentajes ni valores libres
    with pytest.raises(ValidationError):
        SalidaVisual.model_validate(base)
    del base["objetos"][0]["tipo_incertidumbre"]  # compatibilidad: una respuesta sin el campo sigue validando (vacío)
    assert SalidaVisual.model_validate(base).detecciones()[0].tipo_incertidumbre is None


def test_el_prompt_y_el_esquema_no_piden_porcentajes_de_confianza():
    assert "confianza" not in json.dumps(ESQUEMA_JSON).lower().replace("porcentajes de confianza", "")


# --- réplica provisional alineada con el contrato real de P2 (cfdf0ec) ------------------------------------------------------------------


def _modelos_contrato():
    import importlib

    prov = importlib.import_module("app.ai_agents.schemas._provisional")
    try:
        real = importlib.import_module("app.schemas.contrato")
    except ModuleNotFoundError:  # copia aislada sin P2: solo se prueba la réplica
        real = None
    return [m for m in (prov, real) if m is not None]


@pytest.mark.parametrize("medidas,valido", [((0.1, 0.1, 0.1), True), ((2000, 2000, 2000), True), ((0.09, 1, 1), False), ((1, 2000.1, 1), False),
                                            ((0, 1, 1), False), ((-1, 1, 1), False)])
def test_medidas_de_la_replica_y_del_contrato_real_aceptan_el_mismo_rango(medidas, valido):
    for m in _modelos_contrato():
        kw = dict(nombre="X", medidas_cm=medidas, origen_medidas=m.OrigenDato.CATALOGO)
        if valido:
            m.ObjetoInventario(**kw)
        else:
            with pytest.raises(ValidationError):
                m.ObjetoInventario(**kw)


@pytest.mark.parametrize("peso,valido", [({"estimado": 0.01}, True), ({"estimado": 5000}, True), ({"estimado": 0.0099}, False), ({"estimado": 5000.1}, False),
                                         ({"min": 0.009, "estimado": 1}, False), ({"estimado": 1, "max": 5001}, False),
                                         ({"min": 2, "estimado": 1}, False), ({"estimado": 2, "max": 1}, False), ({"min": 1, "estimado": 2, "max": 3}, True)])
def test_pesos_de_la_replica_y_del_contrato_real_aceptan_el_mismo_rango_y_orden(peso, valido):
    for m in _modelos_contrato():
        kw = dict(nombre="X", peso_unitario_kg=peso, origen_peso=m.OrigenDato.CATALOGO)
        if valido:
            m.ObjetoInventario(**kw)
        else:
            with pytest.raises(ValidationError):
                m.ObjetoInventario(**kw)


def test_coherencia_de_origen_con_medidas_y_pesos_en_replica_y_real():
    for m in _modelos_contrato():
        for kw in (dict(medidas_cm=(1, 1, 1)), dict(origen_medidas=m.OrigenDato.CATALOGO),
                   dict(peso_unitario_kg={"estimado": 1}), dict(origen_peso=m.OrigenDato.CATALOGO)):
            with pytest.raises(ValidationError):
                m.ObjetoInventario(nombre="X", **kw)
        m.ObjetoInventario(nombre="X")  # ambos desconocidos: válido
