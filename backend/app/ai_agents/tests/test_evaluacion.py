"""AI-006: mecanismo de evaluación. Separa simulación / referencia ilustrativa / referencia verificada + resultado real."""

import copy
import json

import pytest

from app.ai_agents.agents import AgenteAnalisis
from app.ai_agents.evaluacion import ProcedenciaContradictoria, ReferenciaInvalida, cargar_referencia, clave, evaluar, procedencia_de
from app.ai_agents.providers import MockProvider
from app.ai_agents.schemas.analisis import SolicitudAnalisis
from app.ai_agents.tools import FakeBackendTools

REF = {"id": "t", "nivel": "ilustrativa", "objetos": [
    {"nombre": "Sofá de tres plazas", "categoria": "sala", "cantidad": 1},
    {"nombre": "Televisor", "categoria": "sala", "cantidad": 1},
    {"nombre": "Refrigeradora", "categoria": "cocina", "cantidad": 2, "alias": ["nevera"]},
    {"nombre": "Caja mediana", "categoria": "cajas", "cantidad": 6, "ambiguo": True}]}
VERIFICADA = {**REF, "nivel": "verificada", "verificada_por": "revisor", "fecha_verificacion": "2026-01-01"}
META_REAL = {"simulado": False, "proveedor": "openrouter", "modelo": "google/gemini-3.5-flash-lite", "request_id": "req-1", "escenario": None}
META_MOCK = {"simulado": True, "proveedor": "mock", "modelo": "mock-v1", "escenario": "sala_cajas", "request_id": "req-2"}
RESULTADO = {"objetos": [
    {"nombre": "Sofá 3 plazas", "categoria": "sala", "cantidad": 1}, {"nombre": "Televisión", "categoria": "sala", "cantidad": 1},
    {"nombre": "Refrigeradores", "categoria": "otros", "cantidad": 1}, {"nombre": "Lámpara de pie", "categoria": "sala", "cantidad": 1}]}
REAL = {**RESULTADO, "meta": META_REAL}
MOCK = {**RESULTADO, "meta": META_MOCK}


def test_claves_toleran_numerales_plurales_tildes_y_sinonimos():
    assert clave("Sofá de tres plazas") == clave("Sofá 3 plazas")
    assert clave("Refrigeradora") == clave("Refrigeradores") == clave("nevera")
    assert clave("Televisor") == clave("Televisión") == clave("TV")
    assert clave("Sillas") == clave("Silla")


def test_comparacion_identificados_omitidos_adicionales_y_cantidades():
    ev = evaluar(REAL, REF, origen="real")
    assert [c["referencia"] for c in ev.coincidencias] == ["Sofá de tres plazas", "Televisor", "Refrigeradora"]
    assert [o["nombre"] for o in ev.omitidos] == ["Caja mediana"] and [a["nombre"] for a in ev.adicionales] == ["Lámpara de pie"]
    ref = next(c for c in ev.coincidencias if c["referencia"] == "Refrigeradora")
    assert (ref["cantidad_ref"], ref["cantidad_det"], ref["cantidad_correcta"], ref["categoria_correcta"]) == (2, 1, False, False)


def test_alias_y_variante_permiten_emparejar():
    r = evaluar({"objetos": [{"nombre": "Nevera", "cantidad": 2}], "meta": META_REAL}, REF, origen="real")
    assert r.coincidencias and r.coincidencias[0]["cantidad_correcta"] is True


def test_variante_distinta_no_se_empareja():
    ref = {"nivel": "ilustrativa", "objetos": [{"nombre": "Sofá en L", "cantidad": 1}]}
    r = evaluar({"objetos": [{"nombre": "Sofá de tres plazas", "cantidad": 1}], "meta": META_REAL}, ref, origen="real")
    assert not r.coincidencias and r.omitidos and r.adicionales


@pytest.mark.parametrize("res,origen,nivel", [(MOCK, "simulado", "ilustrativa"), (MOCK, "simulado", "verificada"), (REAL, "real", "ilustrativa"),
                                              (MOCK, None, "verificada"), (REAL, None, "ilustrativa")])
def test_sin_metricas_salvo_resultado_real_con_referencia_verificada(res, origen, nivel):
    ev = evaluar(res, VERIFICADA if nivel == "verificada" else REF, origen=origen)
    assert ev.metricas is None and ev.razon_sin_metricas
    d = ev.como_dict()
    assert "precision_unidades" not in str(d["metricas"]) and d["origen"] == procedencia_de(res)[0]


def test_un_resultado_simulado_nunca_se_presenta_como_precision_real():
    ev = evaluar(MOCK, VERIFICADA, origen="simulado")
    assert "SIMULADO" in ev.razon_sin_metricas and ev.metricas is None


def test_metricas_con_origen_real_y_referencia_verificada():
    m = evaluar(REAL, VERIFICADA, origen="real").metricas
    # unidades detectadas = 1+1+1+1 = 4; coincidentes = 1+1+min(2,1) = 3; en la referencia = 10
    assert m["unidades"] == {"referencia": 10, "detectadas": 4, "coincidentes": 3}
    assert m["precision_unidades"] == 0.75 and m["recall_unidades"] == 0.3
    assert m["exactitud_conteo"] == round(2 / 3, 4) and m["exactitud_clasificacion"] == round(2 / 3, 4)
    assert m["tipos"] == {"referencia": 4, "detectados": 4, "coinciden": 3}


def test_resultado_vacio_no_divide_por_cero():
    m = evaluar({"objetos": [], "meta": META_REAL}, VERIFICADA, origen="real").metricas
    assert m["precision_unidades"] is None and m["recall_unidades"] == 0 and m["exactitud_conteo"] is None


def test_incertidumbres_justificadas_son_las_de_objetos_ambiguos():
    dudas = [{"objeto": "Caja mediana", "tipo": "contenido"}, {"objeto": "Televisor", "tipo": "variante"}]
    ev = evaluar(REAL, REF, origen="real", incertidumbres=dudas)
    assert ev.incertidumbres["total"] == 2 and ev.incertidumbres["justificadas"] == 1 and ev.incertidumbres["sin_justificar"] == 1


@pytest.mark.parametrize("ref", [{}, {"nivel": "x", "objetos": [{"nombre": "a", "cantidad": 1}]}, {"nivel": "ilustrativa", "objetos": []},
                                 {"nivel": "ilustrativa", "objetos": [{"nombre": "a", "cantidad": 0}]},
                                 {"nivel": "verificada", "objetos": [{"nombre": "a", "cantidad": 1}]}])
def test_referencias_invalidas_se_rechazan(ref):
    with pytest.raises(ReferenciaInvalida):
        cargar_referencia(ref)


def test_origen_declarado_invalido_o_resultado_sin_objetos_se_rechazan():
    with pytest.raises(ValueError):
        evaluar(REAL, REF, origen="quizas")
    with pytest.raises(ReferenciaInvalida):
        evaluar({"nada": 1, "meta": META_REAL}, REF, origen="real")


def test_acepta_la_respuesta_completa_del_agente_y_no_muta_la_referencia():
    r = AgenteAnalisis(MockProvider(), FakeBackendTools()).analizar(SolicitudAnalisis(cotizacion_id="COT-1", grupo_id="g"))
    copia = copy.deepcopy(REF)
    ev = evaluar(r.model_dump(mode="json"), REF)  # la procedencia sale de `meta` del propio agente (Mock)
    assert REF == copia and any(c["referencia"] == "Sofá de tres plazas" for c in ev.coincidencias) and ev.metricas is None and ev.origen == "simulado"


# --- COR-008.3: la procedencia se deduce de los metadatos, no del argumento --------------------------------------------------------------


def test_defecto_de_codex_mock_verificada_y_origen_real_ya_no_da_metricas():
    """Reproducción exacta: meta.simulado=true + referencia verificada + origen="real" devolvía precisión y recall de 1.0."""
    resultado = {"objetos": [{"nombre": o["nombre"], "categoria": o["categoria"], "cantidad": o["cantidad"]} for o in REF["objetos"]],
                 "meta": {"simulado": True, "proveedor": "mock", "modelo": "mock-v1", "request_id": "r"}}
    with pytest.raises(ProcedenciaContradictoria, match="simulado"):
        evaluar(resultado, VERIFICADA, origen="real")
    ev = evaluar(resultado, VERIFICADA)  # sin declarar nada: simulado y sin métricas
    assert ev.origen == "simulado" and ev.metricas is None and "SIMULADO" in ev.razon_sin_metricas


def test_resultado_real_con_origen_declarado_simulado_es_contradiccion():
    with pytest.raises(ProcedenciaContradictoria, match="real"):
        evaluar(REAL, VERIFICADA, origen="simulado")


@pytest.mark.parametrize("meta", [None, "texto", [], {}, {"simulado": "false"}, {"simulado": 0}, {"simulado": None},
                                  {"simulado": False},  # sin proveedor/modelo/request_id
                                  {"simulado": False, "proveedor": "openrouter", "modelo": "m"},  # sin request_id
                                  {"simulado": False, "proveedor": "openrouter", "modelo": "  ", "request_id": "r"},
                                  {"simulado": False, "proveedor": "mock", "modelo": "mock-v1", "request_id": "r"},  # Mock que dice no serlo
                                  {"simulado": False, "proveedor": "otro", "modelo": "m", "request_id": "r"},
                                  {"simulado": False, "proveedor": "openrouter", "modelo": "m", "request_id": "r", "escenario": "sala_cajas"},
                                  {"simulado": False, "proveedor": "openrouter", "modelo": "mock-v1", "request_id": "r"},
                                  {"simulado": True, "proveedor": "openrouter", "modelo": "m", "request_id": "r"}])
def test_metadatos_ausentes_invalidos_o_incoherentes_son_desconocidos_y_sin_metricas(meta):
    res = {**RESULTADO} if meta is None else {**RESULTADO, "meta": meta}
    assert procedencia_de(res)[0] == "desconocido"
    for declarado in (None, "real"):  # declarar «real» no es evidencia suficiente
        ev = evaluar(res, VERIFICADA, origen=declarado)
        assert ev.origen == "desconocido" and ev.metricas is None and "DESCONOCIDA" in ev.razon_sin_metricas
        assert ev.como_dict()["origen_declarado"] == declarado


def test_resultado_desconocido_con_origen_simulado_declarado_tampoco_da_metricas():
    ev = evaluar(RESULTADO, VERIFICADA, origen="simulado")
    assert ev.origen == "desconocido" and ev.metricas is None


def test_resultado_simulado_correctamente_identificado():
    ev = evaluar(MOCK, VERIFICADA, origen="simulado")
    assert ev.origen == "simulado" and ev.origen_declarado == "simulado" and ev.metricas is None


def test_resultado_real_con_referencia_ilustrativa_no_da_metricas():
    ev = evaluar(REAL, REF, origen="real")
    assert ev.origen == "real" and ev.metricas is None and "ILUSTRATIVA" in ev.razon_sin_metricas


def test_resultado_real_con_referencia_verificada_da_metricas_con_o_sin_declaracion():
    for declarado in (None, "real"):
        ev = evaluar(REAL, VERIFICADA, origen=declarado)
        assert ev.origen == "real" and ev.metricas and ev.metricas["recall_unidades"] == 0.3


def test_la_respuesta_real_del_agente_se_reconoce_como_real_y_la_del_mock_como_simulada():
    from app.ai_agents.providers.openrouter import NOMBRE

    assert NOMBRE == "openrouter"  # si cambia el nombre del proveedor, `procedencia_de` debe actualizarse a la vez
    from app.ai_agents.schemas.analisis import MetaEjecucion

    real = MetaEjecucion(simulado=False, proveedor=NOMBRE, modelo="m", request_id="r").model_dump(mode="json")
    assert procedencia_de({"meta": real})[0] == "real"


def test_el_resultado_serializado_conserva_aviso_y_explicacion():
    d = evaluar(REAL, REF).como_dict()
    assert "no es una certificación independiente" in d["aviso"] and d["explicacion_procedencia"] and json.dumps(d)


def test_el_control_vive_en_evaluar_y_no_solo_en_la_cli():
    # llamada directa a la función de librería: el mismo defecto no es alcanzable sin pasar por la CLI
    with pytest.raises(ProcedenciaContradictoria):
        evaluar(MOCK, VERIFICADA, origen="real")
