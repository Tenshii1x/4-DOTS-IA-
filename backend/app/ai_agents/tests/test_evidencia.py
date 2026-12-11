"""AI-007: calidad de evidencia, acciones, segunda fotografía, estados y compatibilidad con el contrato real de P2.

Todo con el Mock (sin red, credenciales ni consumo). Los inventarios son FICTICIOS: validan lógica, no modelos.
"""

import json

import pytest
from pydantic import ValidationError

from app.ai_agents import evidencia as ev
from app.ai_agents.agents import AgenteAnalisis
from app.ai_agents.evidencia import ErrorEvidencia, NivelEvidencia
from app.ai_agents.providers import ErrorProveedor, MockProvider
from app.ai_agents.schemas.analisis import ImagenEntrada
from app.ai_agents.schemas.contrato import (
    AccionRequerida,
    Calidad,
    Estado,
    MetodoRespuesta,
    OrigenDato,
    ResultadoAnalisis,
    TipoAccion,
)
from app.ai_agents.tools import FakeBackendTools

D, F, P, U = MetodoRespuesta.DESCRIPCION, MetodoRespuesta.FOTOGRAFIA, MetodoRespuesta.PESO_MANUAL, MetodoRespuesta.DESCONOCIDO
agente = AgenteAnalisis(MockProvider(), FakeBackendTools())


def toma(estado, escenario, sha=None, accion_id=None):
    sol = ev.solicitud_siguiente(estado, escenario=escenario, imagenes=[ImagenEntrada(nombre="f.jpg", sha256=sha)] if sha else [])
    return ev.incorporar_toma(estado, agente.analizar(sol), sha256=sha, accion_id=accion_id)


def nuevo():
    return ev.nuevo_estado("COT-001", "sala-01")


def tipos(g, bloquea=None):
    return [a.tipo for a in g.resultado.acciones_requeridas if bloquea is None or a.bloquea_cotizacion is bloquea]


def accion(g, tipo, objeto_id=...):
    return next(a for a in g.resultado.acciones_requeridas if a.tipo is tipo and (objeto_id is ... or a.objeto_id == objeto_id))


def nombres(g):
    return [(o.nombre, o.cantidad) for o in g.resultado.objetos]


# --- 1. calidad de la evidencia -------------------------------------------------------------------------------------------------------


def test_foto_borrosa_es_insuficiente_visual_y_pide_otra_fotografia():
    g = toma(nuevo(), "foto_borrosa")
    assert g.nivel_evidencia is NivelEvidencia.INSUFICIENTE_VISUAL and g.resultado.estado is Estado.AWAITING_INFORMATION
    a = accion(g, TipoAccion.OTRA_FOTOGRAFIA)
    assert a.bloquea_cotizacion and F in a.metodos_permitidos and "borrosa" in a.pregunta
    assert g.resultado.calidad is Calidad.REPETIR and "borrosa" in g.resultado.motivo
    assert (g.fotos_usadas, g.fotos_restantes) == (1, 1)


def test_foto_oscura_con_un_objeto_lo_conserva_pero_pide_repetir():
    g = toma(nuevo(), "foto_oscura")
    assert nombres(g) == [("Sofá", 1)] and TipoAccion.OTRA_FOTOGRAFIA in tipos(g) and g.resultado.calidad is Calidad.REPETIR


def test_insuficiencia_semantica_foto_clara_sin_objetos():
    g = toma(nuevo(), "sin_objetos")
    assert g.nivel_evidencia is NivelEvidencia.INSUFICIENTE_SEMANTICA and g.resultado.objetos == []
    assert "ningún objeto transportable" in g.resultado.motivo and tipos(g) == [TipoAccion.OTRA_FOTOGRAFIA]


def test_caja_cerrada_no_es_mala_calidad_sino_informacion_incompleta():
    g = toma(nuevo(), "sala_cajas")
    assert g.nivel_evidencia is NivelEvidencia.INCOMPLETA and g.resultado.calidad is Calidad.OK
    assert TipoAccion.OTRA_FOTOGRAFIA not in tipos(g) and accion(g, TipoAccion.CONFIRMAR_CONTENIDO, "obj-004").bloquea_cotizacion
    assert g.resultado.estado is Estado.AWAITING_INFORMATION and g.resultado.motivo == ""


def test_foto_suficiente_sin_dudas_va_a_confirmacion_sin_acciones_bloqueantes():
    g = toma(nuevo(), "reco_oficina")
    assert g.nivel_evidencia is not NivelEvidencia.INSUFICIENTE_VISUAL and g.resultado.estado is Estado.AWAITING_CONFIRMATION
    assert not any(a.bloquea_cotizacion for a in g.resultado.acciones_requeridas)


def test_nunca_se_produce_una_cotizacion_definitiva():
    for esc in ("sala_cajas", "foto_borrosa", "sin_objetos", "reco_oficina", "reco_variantes"):
        assert toma(nuevo(), esc).resultado.estado in (Estado.AWAITING_INFORMATION, Estado.AWAITING_CONFIRMATION, Estado.MANUAL_REVIEW)


def test_la_calidad_tecnica_se_rechaza_antes_de_gastar_una_foto():
    e = nuevo()
    assert fotos_antes(e) == 2 and ev.registrar_fallo_tecnico(e, "imagen_invalida").fotos_restantes == 2


def fotos_antes(e):
    return ev.fotos_restantes(e)


# --- 2. generación de acciones ----------------------------------------------------------------------------------------------------------


def test_acciones_validas_contra_el_contrato_real_y_con_ids_unicos():
    e = nuevo()
    g = toma(toma(e, "sala_cajas").estado_grupo, "sala_cajas_toma2")
    acciones = g.resultado.acciones_requeridas
    assert len({a.id for a in acciones}) == len(acciones) and all(len(a.id) <= 20 and 1 <= len(a.pregunta) <= 500 and a.metodos_permitidos for a in acciones)
    ResultadoAnalisis.model_validate_json(g.resultado.model_dump_json())  # el contrato real lo acepta
    assert {TipoAccion.CONFIRMAR_CONTENIDO, TipoAccion.CONFIRMAR_CANTIDAD, TipoAccion.CONFIRMAR_PESO} <= set(tipos(g))


def test_confirmar_medidas_solo_si_el_peso_ya_se_conoce_y_las_medidas_no():
    g = toma(nuevo(), "solo_lampara")
    assert TipoAccion.CONFIRMAR_PESO in tipos(g) and TipoAccion.CONFIRMAR_MEDIDAS not in tipos(g)  # una pregunta por objeto: primero el peso
    r = ev.responder(g.estado_grupo, accion(g, TipoAccion.CONFIRMAR_PESO).id, P, peso_unitario_kg=3)
    e = r.estado_grupo.model_copy(deep=True)
    ev._acciones_de_datos_faltantes(e, ev._Acciones(e))  # con el peso ya dado, queda por preguntar las medidas
    assert [a.tipo for a in e.acciones] == [TipoAccion.CONFIRMAR_MEDIDAS] and e.acciones[0].metodos_permitidos == [D, U]
    assert not e.acciones[0].bloquea_cotizacion


def test_objetos_de_catalogo_no_generan_preguntas_de_peso_ni_medidas():
    g = toma(nuevo(), "sala_cajas")
    assert TipoAccion.CONFIRMAR_PESO not in tipos(g) and TipoAccion.CONFIRMAR_MEDIDAS not in tipos(g)


def test_confirmar_cantidad_por_duda_de_cantidad_del_modelo_o_de_las_reglas():
    g = toma(nuevo(), "reco_variantes")  # «Sofá de tres plazas ×3»
    a = accion(g, TipoAccion.CONFIRMAR_CANTIDAD)
    assert not a.bloquea_cotizacion and "Sofá de tres plazas" in a.pregunta and a.metodos_permitidos == [D, U]


def test_no_hay_preguntas_redundantes_ni_repetidas():
    g = toma(nuevo(), "sala_cajas")
    preguntas = [(a.tipo, a.objeto_id) for a in g.resultado.acciones_requeridas]
    assert len(preguntas) == len(set(preguntas))
    g2 = toma(g.estado_grupo, "sala_cajas_toma2")  # el contenido de las cajas NO se vuelve a preguntar
    assert sum(a.tipo is TipoAccion.CONFIRMAR_CONTENIDO for a in g2.resultado.acciones_requeridas) == 1
    assert "5 cajas" in accion(g2, TipoAccion.CONFIRMAR_CONTENIDO).pregunta  # y su texto refleja la cantidad conservada


def test_torre_de_computadora_y_maleta_no_generan_confirmar_contenido():  # regresión AJ-003 / COR-008
    assert TipoAccion.CONFIRMAR_CONTENIDO not in tipos(toma(nuevo(), "reco_oficina"))


# --- 3. primera y segunda fotografía ------------------------------------------------------------------------------------------------------


def test_segunda_foto_no_suma_conserva_lo_previo_y_anade_lo_nuevo():
    g1 = toma(nuevo(), "sala_cajas")
    g2 = toma(g1.estado_grupo, "sala_cajas_toma2")
    assert nombres(g2) == [("Sofá de tres plazas", 1), ("Mesa de comedor", 1), ("Televisor", 1), ("Caja cerrada", 5), ("Lámpara de pie", 1)]  # 5 (no 6, ni 11)
    assert [o.id for o in g2.resultado.objetos] == [f"obj-00{i}" for i in range(1, 6)]  # los ids previos se mantienen
    r = {c.objeto: c.resultado for c in g2.comparacion}
    assert r == {"Sofá de tres plazas": "coincide", "Televisor": "coincide", "Caja cerrada": "cantidad_distinta", "Lámpara de pie": "solo_segunda",
                 "Mesa de comedor": "solo_primera"}
    assert (g2.fotos_usadas, g2.fotos_restantes, g2.resultado.intento) == (2, 0, 2)


def test_objeto_que_no_aparece_en_la_segunda_se_conserva_intacto():
    g1 = toma(nuevo(), "sala_cajas")
    g2 = toma(g1.estado_grupo, "solo_lampara")
    assert ("Mesa de comedor", 1) in nombres(g2) and ("Sofá de tres plazas", 1) in nombres(g2) and ("Lámpara de pie", 1) in nombres(g2)
    assert sum(c.resultado == "solo_primera" for c in g2.comparacion) == 4


def test_cantidad_distinta_pide_confirmacion_sin_sumar():
    g2 = toma(toma(nuevo(), "sala_cajas").estado_grupo, "sala_cajas_toma2")
    cajas = next(o for o in g2.resultado.objetos if o.nombre == "Caja cerrada")
    assert cajas.cantidad == 5 and cajas.requiere_revision  # §6.3: se conserva la cantidad previa; ni 6 ni 5 + 6
    a = next(a for a in g2.resultado.acciones_requeridas if a.tipo is TipoAccion.CONFIRMAR_CANTIDAD and a.objeto_id == cajas.id)
    assert "5" in a.pregunta and "6" in a.pregunta and "No las sumamos: mantenemos 5" in a.pregunta


def test_posibles_duplicados_coincidentes_se_cuentan_una_vez_y_se_pregunta_en_una_sola_accion():
    g2 = toma(toma(nuevo(), "sala_cajas").estado_grupo, "sala_cajas_toma2")
    general = accion(g2, TipoAccion.CONFIRMAR_CANTIDAD, None)
    assert "Sofá de tres plazas" in general.pregunta and "Televisor" in general.pregunta and not general.bloquea_cotizacion
    assert sum(1 for o in g2.resultado.objetos if o.nombre == "Televisor") == 1


def test_variante_sin_precisar_en_la_segunda_foto_es_posible_duplicado():
    g2 = toma(toma(nuevo(), "sala_cajas").estado_grupo, "sala_distinta")
    assert sum(o.nombre.startswith("Sofá") for o in g2.resultado.objetos) == 1  # «Sofá» ~ «Sofá de tres plazas»: no se duplica
    assert next(c for c in g2.comparacion if c.objeto.startswith("Sofá")).resultado == "variante_a_confirmar"
    assert "«Sofá de tres plazas»" in accion(g2, TipoAccion.CONFIRMAR_CANTIDAD, "obj-001").pregunta


def test_segunda_foto_mas_especifica_mejora_el_nombre_pero_no_si_la_persona_ya_lo_fijo():
    e = ev.nuevo_estado("COT-1", "g")
    g1 = toma(e, "foto_oscura")  # «Sofá» sin variante
    g2 = toma(g1.estado_grupo, "sala_cajas")  # «Sofá de tres plazas»
    assert g2.resultado.objetos[0].nombre == "Sofá de tres plazas" and g2.resultado.objetos[0].id == "obj-001"
    e.inventario = g1.estado_grupo.inventario
    st = g1.estado_grupo.model_copy(deep=True)
    st.datos_usuario = {"obj-001": ["cantidad"]}
    assert toma(st, "sala_cajas").resultado.objetos[0].nombre == "Sofá"


def test_prohibida_la_tercera_fotografia():
    g2 = toma(toma(nuevo(), "sala_cajas").estado_grupo, "sala_cajas_toma2")
    with pytest.raises(ErrorEvidencia) as exc:
        ev.solicitud_siguiente(g2.estado_grupo, escenario="sala_cajas")
    assert exc.value.codigo == "limite_de_fotos"
    with pytest.raises(ErrorEvidencia) as exc2:  # aunque alguien intente saltarse solicitud_siguiente
        ev.incorporar_toma(g2.estado_grupo, agente.analizar(__import__("app.ai_agents.schemas.analisis", fromlist=["x"]).SolicitudAnalisis(
            cotizacion_id="COT-001", grupo_id="sala-01", intento=2)))
    assert exc2.value.codigo == "limite_de_fotos"


def test_tras_la_segunda_foto_ninguna_accion_ofrece_fotografia_ni_pide_otra():
    g2 = toma(toma(nuevo(), "sala_cajas").estado_grupo, "sala_cajas_toma2")
    assert all(F not in a.metodos_permitidos for a in g2.resultado.acciones_requeridas) and TipoAccion.OTRA_FOTOGRAFIA not in tipos(g2)
    g = toma(toma(nuevo(), "foto_borrosa").estado_grupo, "foto_borrosa")
    assert TipoAccion.OTRA_FOTOGRAFIA not in tipos(g)


def test_la_misma_imagen_no_cuenta_como_una_nueva_fotografia():
    g1 = toma(nuevo(), "sala_cajas", sha="a" * 64)
    with pytest.raises(ErrorEvidencia) as exc:
        ev.solicitud_siguiente(g1.estado_grupo, escenario="sala_cajas", imagenes=[ImagenEntrada(nombre="f.jpg", sha256="a" * 64)])
    assert exc.value.codigo == "foto_ya_analizada" and ev.fotos_restantes(g1.estado_grupo) == 1


def test_toma_incoherente_con_el_estado_se_rechaza():
    g1 = toma(nuevo(), "sala_cajas")
    from app.ai_agents.schemas.analisis import SolicitudAnalisis

    r = agente.analizar(SolicitudAnalisis(cotizacion_id="COT-001", grupo_id="sala-01", intento=1))
    with pytest.raises(ErrorEvidencia) as exc:
        ev.incorporar_toma(g1.estado_grupo, r)
    assert exc.value.codigo == "intento_incoherente"
    otro = agente.analizar(SolicitudAnalisis(cotizacion_id="COT-001", grupo_id="otro", intento=2))
    with pytest.raises(ErrorEvidencia) as exc2:
        ev.incorporar_toma(g1.estado_grupo, otro)
    assert exc2.value.codigo == "grupo_distinto"


def test_las_funciones_no_mutan_el_estado_recibido():
    g1 = toma(nuevo(), "sala_cajas")
    antes = g1.estado_grupo.model_dump_json()
    toma(g1.estado_grupo, "sala_cajas_toma2")
    ev.responder(g1.estado_grupo, accion(g1, TipoAccion.CONFIRMAR_CONTENIDO).id, D, "ropa")
    ev.registrar_fallo_tecnico(g1.estado_grupo)
    assert g1.estado_grupo.model_dump_json() == antes


def test_segunda_foto_insuficiente_conserva_el_inventario_y_permite_aclarar_sin_tercera():
    g1 = toma(nuevo(), "sala_cajas")
    g2 = toma(g1.estado_grupo, "foto_borrosa")
    assert nombres(g2) == nombres(g1) and g2.nivel_evidencia is NivelEvidencia.INSUFICIENTE_VISUAL and TipoAccion.OTRA_FOTOGRAFIA not in tipos(g2)
    assert g2.resultado.estado is Estado.AWAITING_INFORMATION and any("no fue suficiente" in n for n in g2.estado_grupo.notas)
    a = accion(g2, TipoAccion.CONFIRMAR_CONTENIDO)
    assert F not in a.metodos_permitidos
    g3 = ev.responder(g2.estado_grupo, a.id, D, "libros")
    assert g3.resultado.estado is Estado.AWAITING_CONFIRMATION and g3.resultado.estado is not Estado.MANUAL_REVIEW


def test_dos_fotos_insuficientes_van_a_revision_humana_con_motivo():
    g = toma(toma(nuevo(), "foto_borrosa").estado_grupo, "foto_borrosa")
    assert g.resultado.estado is Estado.MANUAL_REVIEW and "Ninguna de las dos fotografías" in g.motivo_revision and g.resultado.objetos == []
    g = toma(toma(nuevo(), "sin_objetos").estado_grupo, "sin_objetos")
    assert g.resultado.estado is Estado.MANUAL_REVIEW and g.resultado.motivo == g.motivo_revision


def test_segunda_foto_buena_tras_una_primera_mala_no_pierde_nada():
    g = toma(toma(nuevo(), "foto_borrosa").estado_grupo, "sala_cajas")
    assert nombres(g) == [("Sofá de tres plazas", 1), ("Mesa de comedor", 1), ("Televisor", 1), ("Caja cerrada", 5)]
    assert TipoAccion.OTRA_FOTOGRAFIA not in tipos(g) and g.resultado.calidad is Calidad.OK


def test_foto_adicional_voluntaria_con_accion_de_contenido_gasta_la_segunda_y_no_responde_el_contenido():
    g1 = toma(nuevo(), "sala_cajas")
    a = accion(g1, TipoAccion.CONFIRMAR_CONTENIDO)
    g2 = toma(g1.estado_grupo, "sala_cajas_toma2", accion_id=a.id)
    assert accion(g2, TipoAccion.CONFIRMAR_CONTENIDO).id == a.id and g2.fotos_restantes == 0  # sigue pendiente (una foto no la llena)
    assert F not in accion(g2, TipoAccion.CONFIRMAR_CONTENIDO).metodos_permitidos


def test_accion_inexistente_o_sin_metodo_fotografia_no_admite_foto():
    g1 = toma(nuevo(), "sala_cajas")
    for aid, cod in (("act-999", "accion_desconocida"),):
        with pytest.raises(ErrorEvidencia) as exc:
            toma(g1.estado_grupo, "sala_cajas_toma2", accion_id=aid)
        assert exc.value.codigo == cod


# --- 4. reintentos técnicos -----------------------------------------------------------------------------------------------------------


def test_fallo_tecnico_no_consume_fotografia_ni_cambia_el_inventario_y_deja_failed_como_p2():
    g1 = toma(nuevo(), "sala_cajas")
    with pytest.raises(ErrorProveedor):
        agente.analizar(ev.solicitud_siguiente(g1.estado_grupo, escenario="error_conexion"))
    r = ev.registrar_fallo_tecnico(g1.estado_grupo, "proveedor_conexion")
    assert r.resultado.estado is Estado.FAILED  # antes del umbral: failed (P2 anular_intento_por_fallo)
    assert (r.fotos_usadas, r.fotos_restantes, r.reintentos_tecnicos) == (1, 1, 1) and nombres(r) == nombres(g1)  # inventario previo intacto
    assert "No se consumió ninguna fotografía" in r.resultado.motivo and r.resultado.intento == 1
    assert r.resultado.acciones_requeridas == g1.resultado.acciones_requeridas  # las preguntas pendientes se conservan
    g2 = toma(r.estado_grupo, "sala_cajas_toma2")  # failed no es terminal: la segunda foto sigue disponible
    assert g2.fotos_usadas == 2 and g2.reintentos_tecnicos == 1 and g2.resultado.estado is not Estado.FAILED


def test_tres_fallos_tecnicos_acumulados_dejan_manual_review_con_motivo_y_cierran_los_analisis():
    g1 = toma(nuevo(), "sala_cajas")
    e, estados = g1.estado_grupo, []
    for _ in range(3):
        r = ev.registrar_fallo_tecnico(e, "proveedor_conexion")
        e = r.estado_grupo
        estados.append(r.resultado.estado)
    assert estados == [Estado.FAILED, Estado.FAILED, Estado.MANUAL_REVIEW]
    assert "falló 3 veces" in r.resultado.motivo and r.motivo_revision == r.resultado.motivo and r.fotos_usadas == 1
    assert nombres(r) == nombres(g1)  # el inventario previo se conserva
    with pytest.raises(ErrorEvidencia) as exc:  # P2: 429 reintentos_agotados
        ev.solicitud_siguiente(e, escenario="sala_cajas")
    assert exc.value.codigo == "reintentos_agotados"
    for llamada in (lambda: ev.registrar_fallo_tecnico(e), lambda: ev.responder(e, "act-001", D, "x")):
        with pytest.raises(ErrorEvidencia) as exc2:
            llamada()
        assert exc2.value.codigo == "grupo_cerrado"


def test_los_fallos_se_acumulan_como_en_p2_aunque_haya_exitos_entre_ellos():
    e = ev.registrar_fallo_tecnico(ev.registrar_fallo_tecnico(nuevo()).estado_grupo).estado_grupo
    g = toma(e, "sala_cajas")
    assert g.reintentos_tecnicos == 2 and g.resultado.estado is not Estado.FAILED and not g.estado_grupo.fallo_reciente  # el éxito limpia `failed`
    assert ev.registrar_fallo_tecnico(g.estado_grupo).resultado.estado is Estado.MANUAL_REVIEW  # pero el 3.º acumulado cierra el grupo


def test_fallo_con_las_dos_fotos_ya_usadas_va_directo_a_manual_review_como_p2():
    g2 = toma(toma(nuevo(), "sala_cajas").estado_grupo, "sala_cajas_toma2")
    r = ev.registrar_fallo_tecnico(g2.estado_grupo)
    assert r.resultado.estado is Estado.MANUAL_REVIEW and "Se usaron las 2 fotos" in r.motivo_revision and nombres(r) == nombres(g2)


def test_failed_conserva_las_preguntas_y_permite_responderlas():
    g1 = toma(nuevo(), "sala_cajas")
    r = ev.registrar_fallo_tecnico(g1.estado_grupo)
    r2 = ev.responder(r.estado_grupo, accion(g1, TipoAccion.CONFIRMAR_CONTENIDO).id, D, "ropa")
    assert r2.resultado.estado is Estado.FAILED and r2.resultado.objetos[3].contenido == "ropa"  # seguir en failed hasta un análisis bueno


# --- 5. cajas cerradas y respuestas ---------------------------------------------------------------------------------------------------


def test_cajas_cerradas_admiten_descripcion_foto_peso_o_desconocido_segun_el_contrato():
    a = accion(toma(nuevo(), "sala_cajas"), TipoAccion.CONFIRMAR_CONTENIDO)
    assert a.metodos_permitidos == [D, F, P, U]


def test_contenido_descrito_no_crea_objetos_ni_cuenta_dos_veces():
    g = toma(nuevo(), "sala_cajas")
    r = ev.responder(g.estado_grupo, accion(g, TipoAccion.CONFIRMAR_CONTENIDO).id, D, "ropa y libros")
    assert nombres(r) == nombres(g) and r.resultado.objetos[3].contenido == "ropa y libros"
    # COR-010: las medidas de la caja son las de la «mediana» asumida (aproximación): responder el contenido no quita esa revisión.
    assert r.resultado.objetos[3].requiere_revision
    assert r.resultado.estado is Estado.AWAITING_CONFIRMATION and "obj-004" in r.estado_grupo.datos_usuario


def test_contenido_desconocido_no_se_inventa_ni_se_vuelve_a_preguntar():
    g = toma(nuevo(), "sala_cajas")
    r = ev.responder(g.estado_grupo, accion(g, TipoAccion.CONFIRMAR_CONTENIDO).id, U)
    caja = r.resultado.objetos[3]
    assert caja.contenido is None and caja.requiere_revision and caja.peso_unitario_kg is None and caja.origen_peso is OrigenDato.DESCONOCIDO
    assert TipoAccion.CONFIRMAR_CONTENIDO not in tipos(r) and r.resultado.estado is Estado.AWAITING_CONFIRMATION
    assert TipoAccion.CONFIRMAR_CONTENIDO not in tipos(toma(r.estado_grupo, "sala_cajas_toma2"))  # tampoco tras la 2.ª foto


def test_peso_manual_de_una_caja_se_registra_como_dato_de_la_persona():
    g = toma(nuevo(), "sala_cajas")
    r = ev.responder(g.estado_grupo, accion(g, TipoAccion.CONFIRMAR_CONTENIDO).id, P, peso_unitario_kg=12.5)
    caja = r.resultado.objetos[3]
    assert caja.peso_unitario_kg.estimado == 12.5 and caja.origen_peso is OrigenDato.USUARIO and caja.contenido is None


@pytest.mark.parametrize("peso", [0, 0.001, 5000.1, -3])
def test_peso_fuera_de_rango_se_rechaza(peso):
    g = toma(nuevo(), "sala_cajas")
    with pytest.raises(ErrorEvidencia) as exc:
        ev.responder(g.estado_grupo, accion(g, TipoAccion.CONFIRMAR_CONTENIDO).id, P, peso_unitario_kg=peso)
    assert exc.value.codigo == "respuesta_invalida"


def test_respuestas_invalidas_se_rechazan_sin_cambiar_el_estado():
    g = toma(nuevo(), "sala_cajas")
    aid = accion(g, TipoAccion.CONFIRMAR_CONTENIDO).id
    casos = [(aid, D, "  ", None, "respuesta_invalida"), (aid, D, "x" * 201, None, "respuesta_invalida"), (aid, P, None, None, "respuesta_invalida"),
             (aid, F, None, None, "foto_requerida"), ("act-999", D, "x", None, "accion_desconocida")]
    for accion_id, metodo, desc, peso, codigo in casos:
        with pytest.raises(ErrorEvidencia) as exc:
            ev.responder(g.estado_grupo, accion_id, metodo, desc, peso)
        assert exc.value.codigo == codigo
    g2 = toma(nuevo(), "reco_variantes")
    with pytest.raises(ErrorEvidencia) as exc:
        ev.responder(g2.estado_grupo, accion(g2, TipoAccion.CONFIRMAR_CANTIDAD).id, P, None, 3)
    assert exc.value.codigo == "metodo_no_permitido"


def test_una_accion_contestada_no_se_puede_contestar_otra_vez():
    g = toma(nuevo(), "sala_cajas")
    aid = accion(g, TipoAccion.CONFIRMAR_CONTENIDO).id
    r = ev.responder(g.estado_grupo, aid, D, "ropa")
    with pytest.raises(ErrorEvidencia) as exc:
        ev.responder(r.estado_grupo, aid, D, "otra cosa")
    assert exc.value.codigo == "accion_desconocida"


@pytest.mark.parametrize("texto,cantidad", [("son 2", 2), ("3", 3), ("hay tres sofás", 3), ("solo uno", 1)])
def test_cantidad_aclarada_por_la_persona_se_fija_y_sobrevive_a_la_segunda_foto(texto, cantidad):
    g = toma(nuevo(), "reco_variantes")
    a = accion(g, TipoAccion.CONFIRMAR_CANTIDAD)
    r = ev.responder(g.estado_grupo, a.id, D, texto)
    assert next(o for o in r.resultado.objetos if o.id == a.objeto_id).cantidad == cantidad
    assert "cantidad" in r.estado_grupo.datos_usuario[a.objeto_id]


def test_dato_confirmado_por_la_persona_no_se_pisa_con_la_segunda_foto():
    g1 = toma(nuevo(), "sala_cajas")
    a = accion(g1, TipoAccion.CONFIRMAR_CONTENIDO)
    g1 = ev.responder(g1.estado_grupo, a.id, D, "ropa")
    st = g1.estado_grupo.model_copy(deep=True)
    cajas = [o for o in st.inventario if o.id == "obj-004"][0]
    st.inventario[st.inventario.index(cajas)] = cajas.model_copy(update={"cantidad": 4})
    st.datos_usuario["obj-004"] = ["contenido", "cantidad"]
    g2 = toma(st, "sala_cajas_toma2")  # la 2.ª foto dice 6; la persona dijo 4
    caja = next(o for o in g2.resultado.objetos if o.id == "obj-004")
    assert caja.cantidad == 4 and caja.contenido == "ropa"


def test_cantidad_sin_cifra_unica_o_ambigua_va_a_revision_humana():
    g = toma(nuevo(), "reco_variantes")
    a = accion(g, TipoAccion.CONFIRMAR_CANTIDAD)
    for texto in ("no estoy seguro", "entre 2 y 3"):
        r = ev.responder(g.estado_grupo, a.id, D, texto)
        assert r.resultado.estado is Estado.MANUAL_REVIEW and "no se pudo interpretar" in r.motivo_revision
        assert next(o for o in r.resultado.objetos if o.id == a.objeto_id).cantidad == 3  # no se altera


def test_responder_otra_fotografia_sin_foto_pasa_a_revision_humana():
    g = toma(nuevo(), "foto_borrosa")
    a = accion(g, TipoAccion.OTRA_FOTOGRAFIA)
    for metodo, desc in ((D, "es una sala con sofá"), (U, None)):
        r = ev.responder(g.estado_grupo, a.id, metodo, desc)
        assert r.resultado.estado is Estado.MANUAL_REVIEW and r.motivo_revision and TipoAccion.OTRA_FOTOGRAFIA not in tipos(r)
        assert r.resultado.objetos == []  # una descripción no inventa objetos


def test_peso_y_medidas_desconocidos_no_se_inventan():
    g = toma(nuevo(), "solo_lampara")
    a = accion(g, TipoAccion.CONFIRMAR_PESO)
    r = ev.responder(g.estado_grupo, a.id, U)
    o = r.resultado.objetos[0]
    assert o.peso_unitario_kg is None and o.origen_peso is OrigenDato.DESCONOCIDO and o.requiere_revision


# --- 6. contratos, estado serializable ----------------------------------------------------------------------------------------------------


def test_el_estado_se_serializa_y_restaura_sin_perder_nada():
    g = toma(toma(nuevo(), "sala_cajas").estado_grupo, "sala_cajas_toma2")
    texto = g.estado_grupo.model_dump_json()
    restaurado = ev.EstadoGrupo.model_validate_json(texto)
    assert restaurado == g.estado_grupo
    g3 = ev.responder(restaurado, accion(g, TipoAccion.CONFIRMAR_CONTENIDO).id, D, "ropa")
    assert g3.resultado.objetos[3].contenido == "ropa"


def test_el_estado_rechaza_campos_ajenos_y_mas_de_dos_tomas():
    with pytest.raises(ValidationError):
        ev.EstadoGrupo.model_validate({**nuevo().model_dump(mode="json"), "otro": 1})
    t = {"numero": 1, "nivel": "suficiente", "calidad": "ok", "objetos_reconocidos": 0}
    with pytest.raises(ValidationError):
        ev.EstadoGrupo.model_validate({**nuevo().model_dump(mode="json"), "tomas": [t, {**t, "numero": 2}, {**t, "numero": 2}]})


def test_el_resultado_publico_solo_usa_campos_del_contrato_real():
    g = toma(toma(nuevo(), "sala_cajas").estado_grupo, "sala_cajas_toma2")
    assert set(json.loads(g.resultado.model_dump_json())) == set(ResultadoAnalisis.model_fields)
    for a in g.resultado.acciones_requeridas:
        AccionRequerida.model_validate(a.model_dump(mode="json"))


def test_limite_de_200_objetos_se_respeta_al_integrar():
    e = nuevo()
    g1 = toma(e, "sala_cajas")
    st = g1.estado_grupo.model_copy(deep=True)
    base = st.inventario[0]
    st.inventario = [base.model_copy(update={"id": f"obj-{i:03d}", "nombre": f"Cosa {i}"}) for i in range(1, 201)]
    st.siguiente_objeto = 201
    st.acciones = []
    g2 = toma(st, "solo_lampara")
    assert len(g2.resultado.objetos) == 200 and g2.resultado.estado is Estado.MANUAL_REVIEW and "200" in g2.motivo_revision


# --- 7. regresiones de COR-008 en el flujo de grupo ----------------------------------------------------------------------------------------


def test_cor008_libros_y_cajones_ambiguos_siguen_conservandose_y_preguntando_duplicado():
    g = toma(nuevo(), "reco_cajas")
    assert ("Libros", 2) in nombres(g) and ("Maleta", 1) in nombres(g)
    a = accion(g, TipoAccion.CONFIRMAR_CANTIDAD, next(o.id for o in g.resultado.objetos if o.nombre == "Libros"))
    assert "aparte" in a.pregunta


# --- 8. compatibilidad con el contrato de respuestas de P2 (CT-004) ------------------------------------------------------------------------


def test_responder_acepta_exactamente_lo_que_valida_respuestaaccion_de_p2():
    """`RespuestaAccion` (POST .../responder de P2/P3) se traduce 1:1 a `responder()`; AI-009 solo tendrá que conectar la ruta."""
    from app.ai_agents.schemas.contrato import RespuestaAccion

    g = toma(nuevo(), "sala_cajas")
    aid = accion(g, TipoAccion.CONFIRMAR_CONTENIDO).id
    cuerpo = RespuestaAccion(accion_id=aid, metodo=D, descripcion="ropa")
    r = ev.responder(g.estado_grupo, cuerpo.accion_id, cuerpo.metodo, cuerpo.descripcion, cuerpo.peso_unitario_kg)
    assert r.resultado.objetos[3].contenido == "ropa"
    peso = RespuestaAccion(accion_id=aid, metodo=P, peso_unitario_kg=7)
    assert ev.responder(g.estado_grupo, peso.accion_id, peso.metodo, peso.descripcion, peso.peso_unitario_kg).resultado.objetos[3].peso_unitario_kg.estimado == 7
    with pytest.raises(ValidationError):  # el contrato de P2 ya impide lo que `responder` también rechaza
        RespuestaAccion(accion_id=aid, metodo=P)
    with pytest.raises(ValidationError):
        RespuestaAccion(accion_id=aid, metodo=F)


def test_los_ids_de_accion_caben_en_el_limite_de_respuestaaccion():
    from app.ai_agents.schemas.contrato import RespuestaAccion

    g = toma(toma(nuevo(), "sala_cajas").estado_grupo, "sala_cajas_toma2")
    for a in g.resultado.acciones_requeridas:
        RespuestaAccion(accion_id=a.id, metodo=U)  # accion_id ≤ 20 caracteres


def test_el_estado_final_nunca_es_completed_ni_calculating_en_ningun_escenario():
    from app.ai_agents.providers.mock import ESCENARIOS

    for esc in ESCENARIOS:
        try:
            g = toma(nuevo(), esc)
        except (ErrorProveedor, ValidationError):
            continue
        assert g.resultado.estado not in (Estado.COMPLETED, Estado.CALCULATING, Estado.AWAITING_IMAGES, Estado.ANALYZING)


# --- 9. cajas: refinamiento de contenido sin duplicar (escenario de §6.3: 8 objetos, no 13) y datos indispensables desconocidos ----------------------


def test_cajas_con_contenido_en_la_segunda_foto_no_se_suman_a_las_cinco_cerradas():
    g1 = toma(nuevo(), "sala_cajas")
    g2 = toma(g1.estado_grupo, "sala_cajas_toma2_contenido")
    assert nombres(g2) == nombres(g1) and sum(o.cantidad for o in g2.resultado.objetos) == 8  # 8, no 13
    assert {c.resultado for c in g2.comparacion if "con " in c.objeto} == {"contenido_a_refinar"}
    a = accion(g2, TipoAccion.CONFIRMAR_CONTENIDO)
    assert "ropa ×2" in a.pregunta and "libros ×2" in a.pregunta and F not in a.metodos_permitidos and len(a.pregunta) <= 500
    assert any("no se sumaron" in n for n in g2.estado_grupo.notas) and g2.resultado.estado is Estado.AWAITING_INFORMATION
    assert all(o.contenido is None for o in g2.resultado.objetos)  # el contenido de TODAS las cajas no se inventa ni se reparte solo


def test_contenido_visible_con_la_misma_cantidad_si_se_asigna():
    from app.ai_agents.schemas.analisis import Deteccion  # noqa: F401  (el Mock devuelve 5 cajas con contenido en este caso)

    g1 = toma(nuevo(), "sala_cajas")
    st = g1.estado_grupo.model_copy(deep=True)
    assert st.inventario[3].cantidad == 5
    # una segunda toma de 5 cajas «con libros» describe a todas las de la línea previa
    from app.ai_agents.evidencia import _Acciones, _integrar_segunda
    from app.ai_agents.schemas.contrato import ObjetoInventario

    nuevo_obj = ObjetoInventario(id="obj-001", nombre="Caja cerrada", cantidad=5, contenido="libros")
    _integrar_segunda(st, [nuevo_obj], set(), _Acciones(st))
    assert st.inventario[3].contenido == "libros" and len(st.inventario) == 4


def test_desconocido_tras_las_dos_fotos_es_revision_humana_pero_antes_no():
    g1 = toma(nuevo(), "sala_cajas")
    a1 = accion(g1, TipoAccion.CONFIRMAR_CONTENIDO)
    assert ev.responder(g1.estado_grupo, a1.id, U).resultado.estado is Estado.AWAITING_CONFIRMATION  # queda otra foto posible
    g2 = toma(g1.estado_grupo, "sala_cajas_toma2")
    r = ev.responder(g2.estado_grupo, accion(g2, TipoAccion.CONFIRMAR_CONTENIDO).id, U)
    assert r.resultado.estado is Estado.MANUAL_REVIEW and "siguen desconocidos tras las dos fotografías" in r.motivo_revision
    assert r.resultado.objetos[3].contenido is None and r.resultado.objetos[3].peso_unitario_kg is None  # no se inventa nada


def test_peso_conocido_evita_la_revision_humana_aunque_el_contenido_sea_desconocido():
    g2 = toma(toma(nuevo(), "sala_cajas").estado_grupo, "sala_cajas_toma2")
    r = ev.responder(g2.estado_grupo, accion(g2, TipoAccion.CONFIRMAR_CONTENIDO).id, P, peso_unitario_kg=10)
    assert r.resultado.estado is Estado.AWAITING_CONFIRMATION
