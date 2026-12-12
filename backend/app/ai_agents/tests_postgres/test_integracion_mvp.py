"""INT-002: flujo COMBINADO P1 + P2 contra PostgreSQL REAL y SIN red: /analizar (P1) → /responder y /confirmar (P2 con la lógica semántica de P1).

Comando (contenedor del backend):  python -m pytest app/ai_agents/tests_postgres/test_integracion_mvp.py -q -rs -p no:cacheprovider
Las cotizaciones son propias de cada prueba y se borran al final (cascada); nunca se toca lo del equipo. Las rutas /responder y /confirmar jamás deben
contactar a un proveedor: un doble de `OpenRouterProvider` que falla si se llama, y el contador del Mock, lo vigilan.
"""

import uuid

import pytest

pytest.importorskip("sqlalchemy", reason="SQLAlchemy no está instalado: ejecuta estas pruebas en el contenedor del backend")

from sqlalchemy import func, select, text  # noqa: E402

from app.ai_agents.persistencia.modelos import AIEstadoGrupo, AIOperacion  # noqa: E402
from app.ai_agents.persistencia.repositorio import Repositorio  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.models import Caso, ConsumoIA, Cotizacion, SolicitudIdempotente  # noqa: E402

from test_endpoint_analizar import (  # noqa: E402,F401
    _morir_en_curso,
    analisis_foto,
    cliente,
    contador_proveedor,
    contar,
    cotizaciones_propias,
    entorno,
    enviar,
    estado_p2,
    eventos,
    id_interno,
    jpeg,
)


@pytest.fixture(autouse=True)
def sin_proveedores_en_responder(monkeypatch):
    """Cualquier llamada al proveedor real desde responder/confirmar sería un error: el doble lo delata."""
    import app.ai_agents.providers.openrouter as modulo

    llamadas: list = []

    class Prohibido:
        def __init__(self, *a, **k):
            llamadas.append("construido")

    monkeypatch.setattr(modulo, "OpenRouterProvider", Prohibido)
    return llamadas


def base(cot):
    return f"/api/ai/cotizaciones/{cot}"


def responder(c, cot, accion, metodo="descripcion", clave=None, **kw):
    cuerpo = {"accion_id": accion, "metodo": metodo, **kw}
    return c.post(f"{base(cot)}/responder", json=cuerpo, headers={"Idempotency-Key": clave} if clave else {})


def confirmar(c, cot, inventario, clave=None):
    return c.post(f"{base(cot)}/confirmar", json={"inventario": inventario, "confirmado": True}, headers={"Idempotency-Key": clave} if clave else {})


def accion_de(estado_o_analisis, tipo, objeto_id=None):
    lista = estado_o_analisis.get("acciones_requeridas") or estado_o_analisis.get("acciones_pendientes")
    return next(a for a in lista if a["tipo"] == tipo and (objeto_id is None or a["objeto_id"] == objeto_id))


def por_nombre(inventario, nombre):
    return [o for o in inventario if o["nombre"] == nombre]


def cajas(inventario):
    return [o for o in inventario if o["categoria"] == "cajas" or o["nombre"].lower().startswith("caja")]


def total(objetos):
    return sum(o["cantidad"] for o in objetos)


def primera_foto(c, cot, n=1, grupo="sala"):
    r = enviar(c, cot, grupo, jpeg(n), clave=f"clave-int-{uuid.uuid4().hex[:12]}")
    assert r.status_code == 200, r.text
    return analisis_foto(r.json()).model_dump(mode="json")


def tablas_agente(cot):
    with SessionLocal() as db:
        return db.scalar(select(AIEstadoGrupo.estado).where(AIEstadoGrupo.cotizacion_id == id_interno(cot)))


# ======================================================================================================================================
# A. una sola ruta de análisis y contrato unificado
# ======================================================================================================================================


def test_existe_exactamente_una_ruta_de_analisis(cliente):
    from app.main import app

    rutas = [(m, r.path) for r in _todas(app.routes) for m in sorted(getattr(r, "methods", None) or ()) if getattr(r, "path", "").endswith("/analizar")]
    assert rutas == [("POST", "/ai/cotizaciones/{cotizacion_id}/analizar")]  # registrada UNA sola vez (el prefijo /api lo pone el include)
    paths = cliente.get("/openapi.json").json()["paths"]
    assert [p for p in paths if p.endswith("/analizar")] == ["/api/ai/cotizaciones/{cotizacion_id}/analizar"]
    assert "AnalisisFoto" in str(paths["/api/ai/cotizaciones/{cotizacion_id}/analizar"]["post"]["responses"]["200"])


def _todas(rutas):
    """Recorre las rutas aunque FastAPI las guarde en `_IncludedRouter` (include_router perezoso)."""
    for r in rutas:
        yield r
        interno = getattr(r, "original_router", None)
        if interno is not None:
            yield from _todas(interno.routes)


def test_la_ruta_de_p2_no_evade_los_controles_de_p1(cliente, cotizaciones_propias, contador_proveedor):
    """La implementación de P1 es la única: los límites (3.ª foto, 7.ª foto, foto repetida) y la recepción acotada se aplican siempre."""
    cot = cotizaciones_propias()
    assert enviar(cliente, cot, "g", jpeg(900)).status_code == 200
    assert enviar(cliente, cot, "g", jpeg(901)).status_code == 200
    r = enviar(cliente, cot, "g", jpeg(902))
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "limite_de_fotos" and len(contador_proveedor) == 2


def test_la_respuesta_unificada_conserva_el_contrato_y_las_repeticiones_reproducen_lo_mismo(cliente, cotizaciones_propias):
    cot = cotizaciones_propias()
    r = enviar(cliente, cot, "sala", jpeg(910), clave="clave-unif-0001")
    cuerpo = analisis_foto(r.json())
    assert cuerpo.proveedor == "mock" and cuerpo.modelo == "mock-v1" and cuerpo.simulado is True
    (evento,) = eventos(cot)
    assert cuerpo.request_id == evento.request_id  # el identificador es el del evento CT-006 real, no uno inventado
    repetida = enviar(cliente, cot, "sala", jpeg(910), clave="clave-unif-0001")
    assert repetida.json() == r.json() and repetida.headers["idempotent-replayed"] == "true" and len(eventos(cot)) == 1


def test_tercer_fallo_tecnico_pasa_a_revision_manual_con_el_request_id_de_un_evento_real(cliente, cotizaciones_propias, monkeypatch):
    monkeypatch.setenv("AI_MOCK_SCENARIO", "error_conexion")
    cot = cotizaciones_propias()
    ultimo = None
    for i in range(3):
        ultimo = enviar(cliente, cot, "sala", jpeg(920 + i), clave=f"clave-fallo-00{i}")
    assert ultimo.status_code == 200 and ultimo.json()["estado"] == "manual_review"
    cuerpo = analisis_foto(ultimo.json())
    assert cuerpo.simulado is True and cuerpo.proveedor == "mock"
    assert cuerpo.request_id == eventos(cot)[-1].request_id  # el identificador es el de un evento que EXISTE (simulado); nunca uno inventado


# ======================================================================================================================================
# B. aclaraciones (responder) con la lógica semántica de P1
# ======================================================================================================================================


def test_reparto_de_cinco_cajas_por_contenido_conserva_la_cantidad_y_usa_el_catalogo(cliente, cotizaciones_propias, contador_proveedor, sin_proveedores_en_responder):
    cot = cotizaciones_propias()
    a = primera_foto(cliente, cot, 1)
    caja = next(o for o in a["objetos"] if o["nombre"] == "Caja cerrada")
    assert caja["cantidad"] == 5 and caja["peso_unitario_kg"] is None
    llamadas, ops, evs = len(contador_proveedor), contar(AIOperacion, cotizacion_id=id_interno(cot)), len(eventos(cot))

    r = responder(cliente, cot, accion_de(a, "confirmar_contenido")["id"], descripcion="2 de ropa, 2 de libros y 1 de utensilios de cocina")
    assert r.status_code == 200, r.text
    estado = r.json()
    hijas = [o for o in estado["inventario"] if o["categoria"] == "cajas"]
    assert total(hijas) == 5  # la cantidad total permanece en cinco
    assert sorted((o["catalogo_id"].rsplit("-", 1)[1], o["cantidad"]) for o in hijas) == [("cocina", 1), ("libros", 2), ("ropa", 2)]  # datos del catálogo, no inventados
    assert all(o["origen_peso"] == "catalogo" and o["origen_medidas"] == "catalogo" and o["peso_unitario_kg"]["estimado"] > 0 and o["medidas_cm"] for o in hijas)
    assert all(a["tipo"] != "confirmar_contenido" for a in estado["acciones_pendientes"])
    # sin proveedor: ni llamadas, ni operaciones, ni consumo nuevos
    assert (len(contador_proveedor), contar(AIOperacion, cotizacion_id=id_interno(cot)), len(eventos(cot))) == (llamadas, ops, evs)
    assert sin_proveedores_en_responder == []
    # y el estado del agente refleja EXACTAMENTE el inventario de P2 (no hay dos inventarios)
    guardado = tablas_agente(cot)
    assert sorted(o["id"] for o in guardado["inventario"]) == sorted(o["id"] for o in estado["inventario"] if o["grupo_id"] == "sala")


def test_peso_manual_conserva_la_procedencia_y_una_segunda_foto_no_la_borra(cliente, cotizaciones_propias, monkeypatch):
    cot = cotizaciones_propias()
    a = primera_foto(cliente, cot, 2)
    caja = next(o for o in a["objetos"] if o["nombre"] == "Caja cerrada")
    r = responder(cliente, cot, accion_de(a, "confirmar_contenido", caja["id"])["id"], metodo="peso_manual", peso_unitario_kg=12.5)
    assert r.status_code == 200, r.text
    c1 = next(o for o in r.json()["inventario"] if o["id"] == caja["id"])
    assert c1["peso_unitario_kg"]["estimado"] == 12.5 and c1["origen_peso"] == "usuario"

    monkeypatch.setenv("AI_MOCK_SCENARIO", "sala_cajas_toma2_contenido")
    r2 = enviar(cliente, cot, "sala", jpeg(3), clave="clave-int-seg-001")
    assert r2.status_code == 200, r2.text
    inv = estado_p2(cliente, cot)["inventario"]
    cajas_ = [o for o in inv if o["nombre"] == "Caja cerrada"]
    assert len(cajas_) == 1 and cajas_[0]["cantidad"] == 5  # no se «restaura» ni se duplica
    assert cajas_[0]["peso_unitario_kg"]["estimado"] == 12.5 and cajas_[0]["origen_peso"] == "usuario"  # lo dicho por la persona sobrevive
    assert total([o for o in inv if o["categoria"] != "cajas" or o["nombre"] == "Caja cerrada"]) >= 5
    assert "peso" in tablas_agente(cot)["datos_usuario"].get(caja["id"], [])


def test_reparto_de_cajas_sobrevive_a_la_segunda_fotografia(cliente, cotizaciones_propias, monkeypatch):
    cot = cotizaciones_propias()
    a = primera_foto(cliente, cot, 4)
    responder(cliente, cot, accion_de(a, "confirmar_contenido")["id"], descripcion="2 de ropa, 2 de libros y 1 de utensilios de cocina")
    antes = sorted((o["catalogo_id"], o["contenido"], o["cantidad"]) for o in estado_p2(cliente, cot)["inventario"] if o["categoria"] == "cajas")
    assert sorted((c, n) for c, _, n in antes if c)[0][1] >= 1 and sum(n for _, _, n in antes) == 5
    monkeypatch.setenv("AI_MOCK_SCENARIO", "sala_cajas_toma2_contenido")
    assert enviar(cliente, cot, "sala", jpeg(5), clave="clave-int-seg-002").status_code == 200
    despues = sorted((o["catalogo_id"], o["contenido"], o["cantidad"]) for o in estado_p2(cliente, cot)["inventario"] if o["categoria"] == "cajas")
    assert despues == antes


def test_informacion_desconocida_no_inventa_el_peso_y_queda_para_revision(cliente, cotizaciones_propias):
    cot = cotizaciones_propias()
    a = primera_foto(cliente, cot, 6)
    caja = next(o for o in a["objetos"] if o["nombre"] == "Caja cerrada")
    r = responder(cliente, cot, accion_de(a, "confirmar_contenido", caja["id"])["id"], metodo="desconocido")
    assert r.status_code == 200, r.text
    c = next(o for o in r.json()["inventario"] if o["id"] == caja["id"])
    assert c["peso_unitario_kg"] is None and c["requiere_revision"] is True and c["cantidad"] == 5


def test_variante_aclarada_completa_medidas_y_peso_desde_el_catalogo(cliente, cotizaciones_propias):
    cot = cotizaciones_propias()
    a = primera_foto(cliente, cot, 7)
    mesa = next(o for o in a["objetos"] if o["nombre"] == "Mesa de comedor")
    assert mesa["catalogo_id"] is None
    r = responder(cliente, cot, accion_de(a, "confirmar_peso", mesa["id"])["id"], descripcion="de 6 personas")
    assert r.status_code == 200, r.text
    m = next(o for o in r.json()["inventario"] if o["id"] == mesa["id"])
    assert m["catalogo_id"] == "mesa-comedor-6" and m["medidas_cm"] and m["peso_unitario_kg"] and m["origen_peso"] == "catalogo"


def test_un_peso_dicho_por_la_persona_no_lo_pisa_una_variante_ni_el_catalogo(cliente, cotizaciones_propias):
    cot = cotizaciones_propias()
    a = primera_foto(cliente, cot, 8)
    mesa = next(o for o in a["objetos"] if o["nombre"] == "Mesa de comedor")
    r = responder(cliente, cot, accion_de(a, "confirmar_peso", mesa["id"])["id"], metodo="peso_manual", peso_unitario_kg=33)
    m = next(o for o in r.json()["inventario"] if o["id"] == mesa["id"])
    assert m["peso_unitario_kg"]["estimado"] == 33 and m["origen_peso"] == "usuario"


def test_respuestas_invalidas_y_repetidas(cliente, cotizaciones_propias):
    cot = cotizaciones_propias()
    a = primera_foto(cliente, cot, 9)
    accion = accion_de(a, "confirmar_contenido")["id"]
    assert responder(cliente, cot, "act-999", metodo="desconocido").status_code == 404
    assert cliente.post(f"{base(cot)}/responder", json={"accion_id": accion, "metodo": "fotografia"}).status_code == 422
    assert responder(cliente, cot, accion, metodo="desconocido").status_code == 200
    assert responder(cliente, cot, accion, metodo="desconocido").status_code == 409  # ya respondida


def test_responder_es_idempotente_y_no_repite_efectos(cliente, cotizaciones_propias):
    cot = cotizaciones_propias()
    a = primera_foto(cliente, cot, 10)
    accion = accion_de(a, "confirmar_contenido")["id"]
    r1 = responder(cliente, cot, accion, clave="clave-resp-0001", descripcion="3 de ropa y 2 de libros")
    r2 = responder(cliente, cot, accion, clave="clave-resp-0001", descripcion="3 de ropa y 2 de libros")
    assert r1.status_code == r2.status_code == 200 and r2.json() == r1.json() and r2.headers["idempotent-replayed"] == "true"
    assert total([o for o in r1.json()["inventario"] if o["categoria"] == "cajas"]) == 5
    assert responder(cliente, cot, accion, clave="clave-resp-0001", descripcion="otra cosa").status_code == 422  # misma llave, otro contenido
    with SessionLocal() as db:
        assert db.scalar(select(SolicitudIdempotente.operacion).where(SolicitudIdempotente.cotizacion_id == id_interno(cot))) == "responder"


def test_recuperacion_del_catalogo_al_responder_sin_otra_foto_ni_proveedor(cliente, cotizaciones_propias, monkeypatch, contador_proveedor):
    from app.ai_agents.enriquecimiento import AdaptadorCatalogoP2, CatalogoNoDisponible

    cot = cotizaciones_propias()
    caido = {"si": True}
    original = AdaptadorCatalogoP2.indice_catalogo

    def indice(self, tipo="mudanza"):
        if caido["si"]:
            raise CatalogoNoDisponible("simulado")
        return original(self, tipo)

    monkeypatch.setattr(AdaptadorCatalogoP2, "indice_catalogo", indice)
    a = primera_foto(cliente, cot, 11)
    assert all(o["catalogo_id"] is None for o in a["objetos"])
    pendientes = Repositorio(SessionLocal).estado_grupo(cot, "sala")[1]
    assert pendientes
    caido["si"] = False
    llamadas, evs = len(contador_proveedor), len(eventos(cot))
    accion = next(x for x in a["acciones_requeridas"] if x["tipo"] == "confirmar_contenido" or "desconocido" in x["metodos_permitidos"])
    televisor = next(o for o in a["objetos"] if o["nombre"] == "Televisor")
    peso = next((x for x in a["acciones_requeridas"] if x["objeto_id"] == televisor["id"] and "peso_manual" in x["metodos_permitidos"]), accion)
    r = responder(cliente, cot, peso["id"], metodo="peso_manual", peso_unitario_kg=21.5)
    assert r.status_code == 200, r.text
    inv = r.json()["inventario"]
    tv = next(o for o in inv if o["nombre"] == "Televisor")
    assert tv["catalogo_id"] == "television" and tv["medidas_cm"] and tv["peso_unitario_kg"]["estimado"] == 21.5 and tv["origen_peso"] == "usuario"
    assert next(o for o in inv if o["nombre"] == "Sofá de tres plazas")["catalogo_id"] == "sofa-3-plazas"  # lo pendiente se completó
    assert Repositorio(SessionLocal).estado_grupo(cot, "sala")[1] == []
    assert (len(contador_proveedor), len(eventos(cot))) == (llamadas, evs) and estado_p2(cliente, cot)["grupos"][0]["intentos_usuario"] == 1


# ======================================================================================================================================
# concurrencia entre análisis, respuesta y confirmación
# ======================================================================================================================================


def test_responder_y_confirmar_se_rechazan_mientras_se_analiza_una_fotografia_del_grupo(cliente, cotizaciones_propias):
    cot = cotizaciones_propias()
    a = primera_foto(cliente, cot, 12)
    accion = accion_de(a, "confirmar_contenido")["id"]
    _morir_en_curso(cot, "sala", jpeg(13), "clave-ocupada-001")  # una segunda foto está en vuelo (reserva confirmada, sin terminar)
    r = responder(cliente, cot, accion, metodo="desconocido")
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "grupo_ocupado"
    assert confirmar(cliente, cot, estado_p2(cliente, cot)["inventario"]).status_code == 409
    # nada cambió: la acción sigue pendiente y no hay respuesta guardada
    assert any(x["id"] == accion for x in estado_p2(cliente, cot)["acciones_pendientes"])


def test_un_grupo_distinto_no_bloquea_la_respuesta_de_otro_grupo_pero_si_la_confirmacion(cliente, cotizaciones_propias):
    cot = cotizaciones_propias()
    a = primera_foto(cliente, cot, 14, grupo="cocina")
    _morir_en_curso(cot, "sala", jpeg(15), "clave-ocupada-002")
    assert responder(cliente, cot, accion_de(a, "confirmar_contenido")["id"], metodo="desconocido").status_code == 200
    assert confirmar(cliente, cot, estado_p2(cliente, cot)["inventario"]).status_code == 409


# ======================================================================================================================================
# C. confirmación (motor de P2) y estado coordinado
# ======================================================================================================================================


def con_distancia(cliente, cot):
    r = cliente.put(f"/api/cotizaciones/{cot}/traslado", json={"origen": "Origen 1", "destino": "Destino 2", "distancia_km": 12, "piso_origen": 0, "piso_destino": 1,
                                                            "elevador_origen": False, "elevador_destino": False, "acceso": "normal"})
    assert r.status_code == 200, r.text


def flujo_completo(cliente, cot):
    con_distancia(cliente, cot)
    a = primera_foto(cliente, cot, 20)
    caja = next(o for o in a["objetos"] if o["nombre"] == "Caja cerrada")
    mesa = next(o for o in a["objetos"] if o["nombre"] == "Mesa de comedor")
    responder(cliente, cot, accion_de(a, "confirmar_contenido", caja["id"])["id"], descripcion="2 de ropa, 2 de libros y 1 de utensilios de cocina")
    estado = responder(cliente, cot, accion_de(a, "confirmar_peso", mesa["id"])["id"], descripcion="de 6 personas").json()
    assert estado["acciones_pendientes"] == []
    return estado


def test_confirmacion_completa_calcula_precio_pdf_caso_y_seguimiento_y_conserva_los_datos(cliente, cotizaciones_propias, sin_proveedores_en_responder):
    cot = cotizaciones_propias()
    estado = flujo_completo(cliente, cot)
    inventario = estado["inventario"]
    r = confirmar(cliente, cot, inventario, clave="clave-conf-0001")
    assert r.status_code == 200 and r.json()["estado"] == "completed", r.text
    resultado = cliente.get(f"/api/cotizaciones/{cot}").json()
    assert resultado["precio"]["min"] > 0 and resultado["peso_estimado_kg"] and resultado["volumen_m3"] and resultado["vehiculo"] and resultado["estado"] == "completed"
    assert cliente.get(f"/api/cotizaciones/{cot}/pdf").status_code == 200
    assert resultado["seguimiento_url"].startswith("/api/seguimiento/") and cliente.get(resultado["seguimiento_url"]).status_code == 200
    with SessionLocal() as db:
        assert db.scalar(select(Caso.id).where(Caso.cotizacion_id == id_interno(cot))) is not None
    final = {o["id"]: o for o in estado_p2(cliente, cot)["inventario"]}
    assert set(final) == {o["id"] for o in inventario}  # mismos identificadores
    for o in inventario:
        for campo in ("nombre", "cantidad", "contenido", "origen_peso", "origen_medidas", "catalogo_id", "peso_unitario_kg", "medidas_cm"):
            assert final[o["id"]][campo] == o[campo], (o["id"], campo)
    assert sin_proveedores_en_responder == []
    # el estado del agente quedó coordinado con lo confirmado
    guardado = tablas_agente(cot)
    assert guardado["estado"] == "completed" and {o["id"] for o in guardado["inventario"]} == set(final)


def test_confirmar_es_idempotente_y_no_crea_otro_caso(cliente, cotizaciones_propias):
    cot = cotizaciones_propias()
    inventario = flujo_completo(cliente, cot)["inventario"]
    r1 = confirmar(cliente, cot, inventario, clave="clave-conf-0002")
    r2 = confirmar(cliente, cot, inventario, clave="clave-conf-0002")
    assert r2.status_code == 200 and r2.json() == r1.json() and r2.headers["idempotent-replayed"] == "true"
    with SessionLocal() as db:
        assert len(list(db.scalars(select(Caso.id).where(Caso.cotizacion_id == id_interno(cot))))) == 1
    otro = [dict(o, cantidad=o["cantidad"] + 1) if i == 0 else o for i, o in enumerate(inventario)]
    assert confirmar(cliente, cot, otro, clave="clave-conf-0002").status_code == 422  # misma llave, otro inventario
    assert confirmar(cliente, cot, inventario).status_code == 409  # sin llave, la cotización ya está completada


def test_con_acciones_bloqueantes_la_confirmacion_no_calcula_y_pasa_a_revision_manual(cliente, cotizaciones_propias):
    cot = cotizaciones_propias()
    con_distancia(cliente, cot)
    a = primera_foto(cliente, cot, 21)
    r = confirmar(cliente, cot, a["objetos"])
    assert r.status_code == 200 and r.json()["estado"] == "manual_review" and "Quedan preguntas sin resolver" in (r.json()["motivo"] or "")
    resultado = cliente.get(f"/api/cotizaciones/{cot}").json()
    assert resultado.get("precio") is None
    with SessionLocal() as db:
        assert db.scalar(select(Caso.id).where(Caso.cotizacion_id == id_interno(cot))) is None
    assert tablas_agente(cot)["estado"] == "manual_review"  # el agente sigue la revisión manual de P2


def test_la_edicion_deliberada_de_cantidad_medidas_y_peso_se_conserva_con_su_procedencia(cliente, cotizaciones_propias):
    cot = cotizaciones_propias()
    inventario = flujo_completo(cliente, cot)["inventario"]
    sofa = next(o for o in inventario if o["nombre"] == "Sofá de tres plazas")
    sofa.update(cantidad=2, medidas_cm=[200, 90, 80], origen_medidas="usuario", peso_unitario_kg={"min": None, "estimado": 70, "max": None}, origen_peso="usuario")
    r = confirmar(cliente, cot, inventario)
    assert r.status_code == 200, r.text
    guardado = next(o for o in estado_p2(cliente, cot)["inventario"] if o["id"] == sofa["id"])
    assert guardado["cantidad"] == 2 and guardado["medidas_cm"] == [200, 90, 80] and guardado["origen_medidas"] == "usuario"
    assert guardado["peso_unitario_kg"]["estimado"] == 70 and guardado["origen_peso"] == "usuario"
    campos = tablas_agente(cot)["datos_usuario"][sofa["id"]]
    assert "peso" in campos and "medidas" in campos  # el agente conoce la procedencia usuario


def test_una_segunda_foto_despues_de_confirmar_en_revision_manual_no_restaura_el_inventario_anterior(cliente, cotizaciones_propias, monkeypatch):
    cot = cotizaciones_propias()
    a = primera_foto(cliente, cot, 22)
    inventario = [dict(o) for o in a["objetos"]]
    sofa = next(o for o in inventario if o["nombre"] == "Sofá de tres plazas")
    sofa.update(cantidad=3)  # la persona corrige la cantidad antes de confirmar
    assert confirmar(cliente, cot, inventario).json()["estado"] == "manual_review"
    monkeypatch.setenv("AI_MOCK_SCENARIO", "sala_cajas_toma2_contenido")
    r = enviar(cliente, cot, "sala", jpeg(23), clave="clave-int-seg-003")
    assert r.status_code == 200, r.text
    sofas = por_nombre(estado_p2(cliente, cot)["inventario"], "Sofá de tres plazas")
    assert len(sofas) == 1 and sofas[0]["cantidad"] in (3, 1)  # la 2.ª toma decide por su propia política; nunca duplica ni restaura la versión previa del agente
    assert len(por_nombre(estado_p2(cliente, cot)["inventario"], "Televisor")) == 1


# ======================================================================================================================================
# D. consumo, ámbitos de clave y COR-014 en el flujo combinado
# ======================================================================================================================================


def test_los_ambitos_de_las_claves_son_independientes_entre_analizar_y_responder(cliente, cotizaciones_propias):
    cot = cotizaciones_propias()
    clave = "clave-misma-0001"
    r = enviar(cliente, cot, "sala", jpeg(30), clave=clave)
    a = analisis_foto(r.json()).model_dump(mode="json")
    r2 = responder(cliente, cot, accion_de(a, "confirmar_contenido")["id"], metodo="desconocido", clave=clave)
    assert r.status_code == 200 and r2.status_code == 200  # analizar usa ai_operaciones; responder/confirmar, solicitudes_idempotentes
    assert contar(AIOperacion, cotizacion_id=id_interno(cot)) == 1


def test_responder_y_confirmar_no_dejan_eventos_de_consumo(cliente, cotizaciones_propias):
    cot = cotizaciones_propias()
    inventario = flujo_completo(cliente, cot)["inventario"]
    antes = len(eventos(cot))
    confirmar(cliente, cot, inventario)
    assert len(eventos(cot)) == antes == 1  # solo el del análisis (simulado)
    assert contar(ConsumoIA, cotizacion_id=id_interno(cot)) == 1


# ======================================================================================================================================
# catálogo combinado: búsqueda actualizada de P2 + política semántica de P1
# ======================================================================================================================================


@pytest.mark.parametrize("texto,esperado,tipo", [
    ("Sofá en U", "sofa-seccional-u", None), ("sofa en u", "sofa-seccional-u", None), ("Sofá en L", "sofa-seccional-l", None),
    ("Mesa de cocina", "mesa-cocina", None), ("Mesita de noche", "buro", None), ("Cajonera", "comoda", None), ("Closet", "ropero", None),
    ("Mesa de comedor de 6 personas", "mesa-comedor-6", None), ("caja grande de juguetes", "caja-grande-varios", None), ("caja con platos", "caja-mediana-cocina", None),
    ("Cama de perro", None, "incompatible"), ("Refrigerador Samsung", None, "incompatible"), ("velador", None, "variante_ambigua"), ("aparador", None, "variante_ambigua"),
])
def test_catalogo_combinado(texto, esperado, tipo):
    from app.ai_agents import enriquecimiento as enr
    from app.ai_agents.schemas.contrato import ObjetoInventario

    o, c = enr.enriquecer(ObjetoInventario(id="obj-001", nombre=texto), enr.AdaptadorCatalogoP2(fabrica=SessionLocal))
    assert o.catalogo_id == esperado and (tipo is None or c.tipo == tipo), (texto, o.catalogo_id, c.tipo)
    if esperado is None:  # nunca se inventan medidas ni peso (la cama de perro no hereda los de la cama matrimonial)
        assert o.medidas_cm is None and o.peso_unitario_kg is None and o.requiere_revision


def test_el_peso_del_usuario_no_se_pisa_con_la_busqueda_actualizada():
    from app.ai_agents import enriquecimiento as enr
    from app.ai_agents.schemas.contrato import ObjetoInventario, OrigenDato, PesoRango

    o = ObjetoInventario(id="obj-001", nombre="Sofá en U", peso_unitario_kg=PesoRango(estimado=111), origen_peso=OrigenDato.USUARIO)
    r, _ = enr.enriquecer(o, enr.AdaptadorCatalogoP2(fabrica=SessionLocal))
    assert r.catalogo_id == "sofa-seccional-u" and r.peso_unitario_kg.estimado == 111 and r.origen_peso is OrigenDato.USUARIO and r.medidas_cm


def test_barrido_completo_de_nombres_y_alias_con_las_seeds_actuales_de_p2():
    from app.ai_agents import enriquecimiento as enr
    from app.ai_agents import verificar_catalogo as vc

    r = vc.barrido(enr.AdaptadorCatalogoP2(fabrica=SessionLocal))
    assert r["incorrectos"] == [] and r["sin_resolver"] == [] and r["total"] >= 300, r["total"]


def test_las_palabras_vacias_de_p1_no_derivan_de_las_de_p2():
    from app.ai_agents import enriquecimiento as enr
    from app.services.texto import PALABRAS_VACIAS

    assert enr._PALABRAS_VACIAS_P2 == PALABRAS_VACIAS


# ======================================================================================================================================
# COR-015: la confirmación no degrada datos ya registrados
# ======================================================================================================================================


def _fotografia(c, cot):
    """Estado de todo lo que una confirmación rechazada NO puede tocar."""
    e = estado_p2(c, cot)
    with SessionLocal() as db:
        casos = len(list(db.scalars(select(Caso.id).where(Caso.cotizacion_id == id_interno(cot)))))
    return {"inv": e["inventario"], "acc": e["acciones_pendientes"], "estado": e["estado"], "casos": casos, "agente": tablas_agente(cot)}


def _payload_frontend_actual(inventario):
    """Reproduce `confirmInventory` de frontend/src/api.ts tal como está hoy (contenido null; origen 'catalogo' o 'desconocido')."""
    return [{"id": o["id"] if o["id"].startswith("obj-") else None, "grupo_id": o["grupo_id"] or "inventario", "catalogo_id": o["catalogo_id"], "nombre": o["nombre"],
             "cantidad": o["cantidad"], "medidas_cm": o["medidas_cm"], "origen_medidas": "catalogo" if o["medidas_cm"] else "desconocido", "contenido": None,
             "peso_unitario_kg": None if o["peso_unitario_kg"] is None else {"min": o["peso_unitario_kg"]["min"], "estimado": o["peso_unitario_kg"]["estimado"], "max": o["peso_unitario_kg"]["max"]},
             "origen_peso": "desconocido" if o["peso_unitario_kg"] is None else "catalogo", "requiere_revision": o["requiere_revision"]} for o in inventario]


def _rechazada(c, cot, inventario, campo=None, objeto=None):
    antes = _fotografia(c, cot)
    r = confirmar(c, cot, inventario, clave="clave-cor15-" + str(abs(hash(str(inventario))))[:10])
    assert r.status_code == 422 and r.json()["error"]["codigo"] == "confirmacion_degrada_datos", r.text
    detalles = r.json()["error"]["detalles"]["objetos"]
    if campo:
        assert any(d["campo"] == campo and (objeto is None or d["objeto_id"] == objeto) for d in detalles), detalles
    assert _fotografia(c, cot) == antes  # no cambió nada: ni inventario, ni acciones, ni estado, ni caso, ni estado del agente
    return detalles


def _caja_con_peso_manual(c, cot):
    a = primera_foto(c, cot, 30)
    con_distancia(c, cot)
    caja = next(o for o in a["objetos"] if o["nombre"] == "Caja cerrada")
    mesa = next(o for o in a["objetos"] if o["nombre"] == "Mesa de comedor")
    r = responder(c, cot, accion_de(a, "confirmar_contenido", caja["id"])["id"], descripcion="libros")
    assert r.status_code == 200
    r = responder(c, cot, accion_de(a, "confirmar_peso", mesa["id"])["id"], descripcion="de 6 personas")
    return r.json()["inventario"]


def test_cor015_contenido_null_sobre_una_caja_con_contenido_se_rechaza(cliente, cotizaciones_propias):
    cot = cotizaciones_propias()
    inv = _caja_con_peso_manual(cliente, cot)
    caja = next(o for o in inv if o["nombre"] == "Caja cerrada")
    assert caja["contenido"]
    _rechazada(cliente, cot, [dict(o, contenido=None) if o["id"] == caja["id"] else o for o in inv], "contenido", caja["id"])
    _rechazada(cliente, cot, [dict(o, contenido="  ") if o["id"] == caja["id"] else o for o in inv], "contenido", caja["id"])


def test_cor015_peso_manual_enviado_como_catalogo_se_rechaza(cliente, cotizaciones_propias):
    cot = cotizaciones_propias()
    a = primera_foto(cliente, cot, 31)
    caja = next(o for o in a["objetos"] if o["nombre"] == "Caja cerrada")
    assert responder(cliente, cot, accion_de(a, "confirmar_contenido", caja["id"])["id"], "peso_manual", peso_unitario_kg=12.5).status_code == 200
    inv = estado_p2(cliente, cot)["inventario"]
    guardada = next(o for o in inv if o["id"] == caja["id"])
    assert guardada["origen_peso"] == "usuario" and guardada["peso_unitario_kg"]["estimado"] == 12.5
    _rechazada(cliente, cot, [dict(o, origen_peso="catalogo") if o["id"] == caja["id"] else o for o in inv], "origen_peso", caja["id"])
    # peso conocido con origen 'desconocido' es incoherente: lo rechaza el propio esquema (422 `validacion`), sin efectos
    antes = _fotografia(cliente, cot)
    assert confirmar(cliente, cot, [dict(o, origen_peso="desconocido") if o["id"] == caja["id"] else o for o in inv], clave="clave-cor15-incoh").status_code == 422
    assert _fotografia(cliente, cot) == antes
    # peso borrado de verdad (null + 'desconocido')
    _rechazada(cliente, cot, [dict(o, peso_unitario_kg=None, origen_peso="desconocido") if o["id"] == caja["id"] else o for o in inv], "peso_unitario_kg", caja["id"])
    # y cambiar el valor sin declararse usuario también se rechaza
    _rechazada(cliente, cot, [dict(o, peso_unitario_kg={"min": None, "estimado": 99, "max": None}, origen_peso="catalogo") if o["id"] == caja["id"] else o for o in inv], "origen_peso", caja["id"])


def test_cor015_medidas_manuales_enviadas_como_catalogo_se_rechazan(cliente, cotizaciones_propias):
    cot = cotizaciones_propias()
    con_distancia(cliente, cot)
    a = primera_foto(cliente, cot, 33)  # con preguntas pendientes: la confirmación guarda el inventario y queda en revisión manual
    sofa = next(o for o in a["objetos"] if o["nombre"] == "Sofá de tres plazas")
    editado = [dict(o, medidas_cm=[200, 90, 80], origen_medidas="usuario") if o["id"] == sofa["id"] else o for o in a["objetos"]]
    assert confirmar(cliente, cot, editado, clave="clave-cor15-med-1").json()["estado"] == "manual_review"
    guardado = next(o for o in estado_p2(cliente, cot)["inventario"] if o["id"] == sofa["id"])
    assert guardado["medidas_cm"] == [200, 90, 80] and guardado["origen_medidas"] == "usuario"
    inv = estado_p2(cliente, cot)["inventario"]
    _rechazada(cliente, cot, [dict(o, origen_medidas="catalogo") if o["id"] == sofa["id"] else o for o in inv], "origen_medidas", sofa["id"])


def test_cor015_campos_omitidos_o_nulos_que_borrarian_informacion_se_rechazan(cliente, cotizaciones_propias):
    cot = cotizaciones_propias()
    inv = flujo_completo(cliente, cot)["inventario"]
    sofa = next(o for o in inv if o["nombre"] == "Sofá de tres plazas")
    for cambio, campo in (({"medidas_cm": None, "origen_medidas": "desconocido"}, "medidas_cm"), ({"peso_unitario_kg": None, "origen_peso": "desconocido"}, "peso_unitario_kg"),
                          ({"categoria": None}, "categoria"), ({"catalogo_id": None}, "catalogo_id")):
        _rechazada(cliente, cot, [dict(o, **cambio) if o["id"] == sofa["id"] else o for o in inv], campo, sofa["id"])
    omitido = [{k: v for k, v in o.items() if k not in ("medidas_cm", "peso_unitario_kg", "origen_peso", "origen_medidas", "categoria")} if o["id"] == sofa["id"] else o for o in inv]
    d = _rechazada(cliente, cot, omitido, None)
    assert {x["campo"] for x in d if x["objeto_id"] == sofa["id"]} >= {"medidas_cm", "peso_unitario_kg", "categoria"}
    _rechazada(cliente, cot, [dict(o, grupo_id="otro") if o["id"] == sofa["id"] else o for o in inv], "grupo_id", sofa["id"])


def test_cor015_el_payload_defectuoso_del_frontend_actual_se_rechaza_sin_efectos(cliente, cotizaciones_propias, sin_proveedores_en_responder):
    cot = cotizaciones_propias()
    inv = flujo_completo(cliente, cot)["inventario"]
    d = _rechazada(cliente, cot, _payload_frontend_actual(inv), "contenido")
    assert any(x["nombre"] == "Caja cerrada" for x in d) or any("Caja" in x["nombre"] for x in d)
    assert sin_proveedores_en_responder == []
    # tras el rechazo, la clave no queda reservada y el objeto completo se acepta
    assert confirmar(cliente, cot, inv, clave="clave-cor15-buena-1").status_code == 200


def test_cor015_objeto_completo_sin_cambios_cantidad_peso_y_objeto_nuevo_son_legitimos(cliente, cotizaciones_propias):
    cot = cotizaciones_propias()
    inv = flujo_completo(cliente, cot)["inventario"]
    tele = next(o for o in inv if o["nombre"] == "Televisor")
    sofa = next(o for o in inv if o["nombre"] == "Sofá de tres plazas")
    cambios = [dict(o, cantidad=3) if o["id"] == tele["id"] else
               dict(o, peso_unitario_kg={"min": None, "estimado": 61.5, "max": None}, origen_peso="usuario") if o["id"] == sofa["id"] else o for o in inv]
    nuevo = {"grupo_id": "sala", "catalogo_id": None, "nombre": "Pecera de 200 litros", "categoria": None, "cantidad": 1, "medidas_cm": None, "origen_medidas": "desconocido",
             "contenido": None, "peso_unitario_kg": None, "origen_peso": "desconocido", "requiere_revision": True}
    r = confirmar(cliente, cot, cambios + [nuevo], clave="clave-cor15-legit-1")
    assert r.status_code == 200, r.text
    final = {o["id"]: o for o in estado_p2(cliente, cot)["inventario"]}
    assert final[tele["id"]]["cantidad"] == 3
    assert final[sofa["id"]]["peso_unitario_kg"]["estimado"] == 61.5 and final[sofa["id"]]["origen_peso"] == "usuario"
    pecera = next(o for o in final.values() if o["nombre"] == "Pecera de 200 litros")
    assert pecera["peso_unitario_kg"] is None and pecera["medidas_cm"] is None  # desconocido: ni cero ni inventado


def test_cor015_objeto_completo_sin_modificaciones_se_acepta_y_la_repeticion_no_crea_otro_caso(cliente, cotizaciones_propias, sin_proveedores_en_responder):
    cot = cotizaciones_propias()
    inv = flujo_completo(cliente, cot)["inventario"]
    r1 = confirmar(cliente, cot, inv, clave="clave-cor15-ok-1")
    assert r1.status_code == 200 and r1.json()["estado"] == "completed"
    assert cliente.get(f"/api/cotizaciones/{cot}/pdf").status_code == 200
    r2 = confirmar(cliente, cot, inv, clave="clave-cor15-ok-1")
    assert r2.status_code == 200 and r2.json() == r1.json() and r2.headers["idempotent-replayed"] == "true"
    with SessionLocal() as db:
        assert len(list(db.scalars(select(Caso.id).where(Caso.cotizacion_id == id_interno(cot))))) == 1
    assert sin_proveedores_en_responder == []


def test_cor015_segunda_foto_tras_aclaracion_y_confirmacion_posterior(cliente, cotizaciones_propias, monkeypatch):
    cot = cotizaciones_propias()
    inv = _caja_con_peso_manual(cliente, cot)
    caja = next(o for o in inv if o["nombre"] == "Caja cerrada")
    contenido = caja["contenido"]
    monkeypatch.setenv("AI_MOCK_ESCENARIO", "sala_cajas_toma2_contenido")
    r = enviar(cliente, cot, "sala", jpeg(32), clave="clave-cor15-foto2")
    assert r.status_code == 200, r.text
    actual = estado_p2(cliente, cot)["inventario"]
    assert next(o for o in actual if o["id"] == caja["id"])["contenido"] == contenido  # la aclaración sobrevivió
    _rechazada(cliente, cot, [dict(o, contenido=None) if o["id"] == caja["id"] else o for o in actual], "contenido", caja["id"])


# ======================================================================================================================================
# COR-015.1: integridad de identificadores y eliminación explícita
# ======================================================================================================================================


def _rechazo_ids(c, cot, cuerpo, codigo, tipos=None, clave=None):
    antes = _fotografia(c, cot)
    clave = clave or "clave-cor151-" + str(abs(hash(str(cuerpo))))[:10]
    r = c.post(f"{base(cot)}/confirmar", json=cuerpo, headers={"Idempotency-Key": clave})
    assert r.status_code == 422 and r.json()["error"]["codigo"] == codigo, r.text
    if tipos is not None:
        assert {p["tipo"] for p in r.json()["error"]["detalles"]["problemas"]} == set(tipos), r.text
    assert _fotografia(c, cot) == antes  # sin efectos: inventario, acciones, estado, caso y estado del agente intactos
    return clave, r


def _cuerpo(inv, eliminados=None):
    c = {"inventario": inv, "confirmado": True}
    if eliminados is not None:
        c["ids_eliminados"] = eliminados
    return c


def test_cor151_id_arbitrario_en_lugar_de_un_objeto_existente_se_rechaza(cliente, cotizaciones_propias):
    cot = cotizaciones_propias()
    inv = flujo_completo(cliente, cot)["inventario"]
    sofa = next(o for o in inv if o["nombre"] == "Sofá de tres plazas")
    _rechazo_ids(cliente, cot, _cuerpo([dict(o, id="obj-999") if o["id"] == sofa["id"] else o for o in inv]), "identificadores_invalidos", {"id_desconocido"})
    _rechazo_ids(cliente, cot, _cuerpo([dict(o, id="cualquier-cosa") if o["id"] == sofa["id"] else o for o in inv]), "identificadores_invalidos", {"id_desconocido"})
    _rechazo_ids(cliente, cot, _cuerpo([dict(o, id="") if o["id"] == sofa["id"] else o for o in inv]), "identificadores_invalidos", {"id_desconocido"})


def test_cor151_id_de_otra_cotizacion_se_rechaza(cliente, cotizaciones_propias):
    cot, otra = cotizaciones_propias(), cotizaciones_propias()
    inv = flujo_completo(cliente, cot)["inventario"]
    inv_otra = flujo_completo(cliente, otra)["inventario"]
    nuevo = {"nombre": "Pecera de 200 litros", "cantidad": 1, "grupo_id": "sala", "origen_medidas": "desconocido", "origen_peso": "desconocido"}
    assert confirmar(cliente, otra, inv_otra + [nuevo]).status_code == 200
    ajeno = max(o["id"] for o in estado_p2(cliente, otra)["inventario"])
    assert ajeno not in {o["id"] for o in inv}
    _rechazo_ids(cliente, cot, _cuerpo(inv + [dict(nuevo, id=ajeno)]), "identificadores_invalidos", {"id_desconocido"})
    _rechazo_ids(cliente, cot, _cuerpo(inv, [ajeno]), "identificadores_invalidos", {"id_eliminado_desconocido"})


def test_cor151_id_duplicado_en_el_inventario_se_rechaza(cliente, cotizaciones_propias):
    cot = cotizaciones_propias()
    inv = flujo_completo(cliente, cot)["inventario"]
    _rechazo_ids(cliente, cot, _cuerpo(inv + [dict(inv[0])]), "identificadores_invalidos", {"id_duplicado"})


def test_cor151_objeto_protegido_omitido_y_recreado_sin_id_se_rechaza(cliente, cotizaciones_propias):
    cot = cotizaciones_propias()
    inv = _caja_con_peso_manual(cliente, cot)
    caja = next(o for o in inv if o["nombre"] == "Caja cerrada")
    recreada = {k: v for k, v in caja.items() if k != "id"} | {"contenido": None}
    cuerpo = _cuerpo([o for o in inv if o["id"] != caja["id"]] + [recreada])
    _, r = _rechazo_ids(cliente, cot, cuerpo, "confirmacion_degrada_datos")
    assert [(d["objeto_id"], d["campo"]) for d in r.json()["error"]["detalles"]["objetos"]] == [(caja["id"], "id")]
    recreada_id_null = dict(recreada, id=None)
    _rechazo_ids(cliente, cot, _cuerpo([o for o in inv if o["id"] != caja["id"]] + [recreada_id_null]), "confirmacion_degrada_datos")


def test_cor151_objeto_omitido_accidentalmente_se_rechaza_y_la_clave_sirve_despues_de_corregir(cliente, cotizaciones_propias):
    cot = cotizaciones_propias()
    inv = flujo_completo(cliente, cot)["inventario"]
    tele = next(o for o in inv if o["nombre"] == "Televisor")
    clave, r = _rechazo_ids(cliente, cot, _cuerpo([o for o in inv if o["id"] != tele["id"]]), "confirmacion_degrada_datos", clave="clave-cor151-reuso")
    assert r.json()["error"]["detalles"]["objetos"][0]["objeto_id"] == tele["id"]
    ok = cliente.post(f"{base(cot)}/confirmar", json=_cuerpo(inv), headers={"Idempotency-Key": clave})  # la MISMA clave con el cuerpo corregido
    assert ok.status_code == 200 and ok.json()["estado"] == "completed" and "idempotent-replayed" not in ok.headers, ok.text


def test_cor151_eliminacion_explicita_valida_incluso_con_datos_del_usuario(cliente, cotizaciones_propias):
    cot = cotizaciones_propias()
    con_distancia(cliente, cot)
    a = primera_foto(cliente, cot, 40)
    caja = next(o for o in a["objetos"] if o["nombre"] == "Caja cerrada")
    assert responder(cliente, cot, accion_de(a, "confirmar_contenido", caja["id"])["id"], "peso_manual", peso_unitario_kg=12.5).status_code == 200
    mesa = next(o for o in a["objetos"] if o["nombre"] == "Mesa de comedor")
    assert responder(cliente, cot, accion_de(a, "confirmar_peso", mesa["id"])["id"], descripcion="de 6 personas").status_code == 200
    inv = estado_p2(cliente, cot)["inventario"]
    assert next(o for o in inv if o["id"] == caja["id"])["origen_peso"] == "usuario"
    r = cliente.post(f"{base(cot)}/confirmar", json=_cuerpo([o for o in inv if o["id"] != caja["id"]], [caja["id"]]), headers={"Idempotency-Key": "clave-cor151-elim-1"})
    assert r.status_code == 200, r.text
    assert caja["id"] not in {o["id"] for o in estado_p2(cliente, cot)["inventario"]}


def test_cor151_contradicciones_y_duplicados_en_ids_eliminados_se_rechazan(cliente, cotizaciones_propias):
    cot = cotizaciones_propias()
    inv = flujo_completo(cliente, cot)["inventario"]
    tele = next(o for o in inv if o["nombre"] == "Televisor")
    resto = [o for o in inv if o["id"] != tele["id"]]
    _rechazo_ids(cliente, cot, _cuerpo(inv, [tele["id"]]), "identificadores_invalidos", {"id_en_inventario_y_eliminado"})  # está en ambos
    _rechazo_ids(cliente, cot, _cuerpo(resto, ["obj-777"]), "identificadores_invalidos", {"id_eliminado_desconocido"})
    _rechazo_ids(cliente, cot, _cuerpo(resto, [tele["id"], tele["id"]]), "identificadores_invalidos", {"id_eliminado_duplicado"})


def test_cor151_objeto_nuevo_sin_id_y_confirmacion_sin_ids_eliminados_siguen_funcionando(cliente, cotizaciones_propias):
    cot = cotizaciones_propias()
    inv = flujo_completo(cliente, cot)["inventario"]
    nuevo = {"nombre": "Pecera de 200 litros", "cantidad": 1, "grupo_id": "sala", "origen_medidas": "desconocido", "origen_peso": "desconocido"}
    r1 = cliente.post(f"{base(cot)}/confirmar", json=_cuerpo(inv + [dict(nuevo, id=None)]), headers={"Idempotency-Key": "clave-cor151-nuevo"})  # sin el campo ids_eliminados
    assert r1.status_code == 200, r1.text
    ids = [o["id"] for o in estado_p2(cliente, cot)["inventario"]]
    assert len(ids) == len(inv) + 1 and len(set(ids)) == len(ids)  # el servidor asignó el id del nuevo
    r2 = cliente.post(f"{base(cot)}/confirmar", json=_cuerpo(inv + [dict(nuevo, id=None)]), headers={"Idempotency-Key": "clave-cor151-nuevo"})
    assert r2.json() == r1.json() and r2.headers["idempotent-replayed"] == "true"
    assert len(estado_p2(cliente, cot)["inventario"]) == len(inv) + 1  # la repetición no añadió otro objeto nuevo


def test_cor151_ids_eliminados_forma_parte_de_la_identidad_de_la_solicitud(cliente, cotizaciones_propias):
    cot = cotizaciones_propias()
    inv = flujo_completo(cliente, cot)["inventario"]
    tele = next(o for o in inv if o["nombre"] == "Televisor")
    resto = [o for o in inv if o["id"] != tele["id"]]
    assert cliente.post(f"{base(cot)}/confirmar", json=_cuerpo(resto, [tele["id"]]), headers={"Idempotency-Key": "clave-cor151-ident"}).status_code == 200
    otra = cliente.post(f"{base(cot)}/confirmar", json=_cuerpo(resto, []), headers={"Idempotency-Key": "clave-cor151-ident"})
    assert otra.status_code == 422 and otra.json()["error"]["codigo"] == "idempotency_key_reutilizada", otra.text


# ======================================================================================================================================
# COR-016: la revisión manual recupera primero las operaciones vencidas de P1
# ======================================================================================================================================


def _panel(cliente):
    from app.config import Settings, get_settings
    from app.main import app

    app.dependency_overrides[get_settings] = lambda: Settings(panel_token="token-de-prueba-cor016")
    return {"X-Panel-Token": "token-de-prueba-cor016"}


@pytest.fixture
def panel(cliente):
    from app.config import get_settings
    from app.main import app

    antes = app.dependency_overrides.get(get_settings)
    cab = _panel(cliente)
    yield cab
    if antes is None:
        app.dependency_overrides.pop(get_settings, None)
    else:
        app.dependency_overrides[get_settings] = antes


def _grupo_a_revision_y_grupo_b_en_vuelo(cliente, cot, monkeypatch, minutos=15):
    """Grupo `a` en manual_review (3 fallos técnicos) → la cotización está en manual_review; el grupo `b` queda con una operación P1 `proveedor_en_curso` abandonada."""
    monkeypatch.setenv("AI_MOCK_SCENARIO", "error_conexion")
    for i in range(3):
        enviar(cliente, cot, "a", jpeg(950 + i), clave=f"clave-c16-a-{i}")
    monkeypatch.delenv("AI_MOCK_SCENARIO")
    assert estado_p2(cliente, cot)["estado"] == "manual_review"
    _morir_en_curso(cot, "b", jpeg(960), "clave-c16-b-0001")
    with SessionLocal() as db:
        db.execute(text("update ai_operaciones set actualizado_en = now() - make_interval(mins => :m) where cotizacion_id=:c and grupo_id='b'"), {"m": minutos, "c": id_interno(cot)})
        db.execute(text("update grupos set analizando_desde = now() - make_interval(mins => :m) where cotizacion_id=:c and grupo_id='b'"), {"m": minutos, "c": id_interno(cot)})
        db.commit()


def _estado_b(cliente, cot):
    g = next(x for x in estado_p2(cliente, cot)["grupos"] if x["grupo_id"] == "b")
    return g["estado"], g["intentos_usuario"], g["reintentos_tecnicos"]


def _operaciones(cot, grupo="b"):
    with SessionLocal() as db:
        return [(o.estado, o.codigo_error, o.foto_contada) for o in db.scalars(select(AIOperacion).where(AIOperacion.cotizacion_id == id_interno(cot), AIOperacion.grupo_id == grupo))]


RESOLUCION = {"decision": "precio_manual", "nota": "revisión de prueba COR-016",
              "precio_manual": {"vehiculo_id": "camioneta", "ayudantes": 1, "precio_min": "100.00", "precio_max": "150.00"}}


def _resolver(cliente, cot, panel, cuerpo=None):
    return cliente.post(f"/api/cotizaciones/{cot}/revision", json=cuerpo or {"decision": "recalcular", "nota": "recalcular tras recuperar"}, headers=panel)


def test_cor016_revision_recupera_primero_la_operacion_de_p1_vencida_una_sola_vez(cliente, cotizaciones_propias, monkeypatch, contador_proveedor, panel):
    cot = cotizaciones_propias()
    _grupo_a_revision_y_grupo_b_en_vuelo(cliente, cot, monkeypatch)
    assert _estado_b(cliente, cot) == ("analyzing", 1, 0) and _operaciones(cot) == [("proveedor_en_curso", None, True)]
    llamadas = len(contador_proveedor)
    _resolver(cliente, cot, panel)  # puede terminar en 200/409/422 según el inventario: lo que importa es la recuperación
    assert _operaciones(cot) == [("resultado_desconocido", "resultado_desconocido", False)]  # terminalizada como resultado desconocido
    assert _estado_b(cliente, cot) == ("failed", 0, 1)  # foto devuelta UNA vez y UN fallo técnico (no dos: P2 ya no ve el grupo en analyzing)
    assert len(contador_proveedor) == llamadas  # ninguna llamada nueva
    # B. repetir la recuperación no vuelve a tocar los contadores
    _resolver(cliente, cot, panel)
    _resolver(cliente, cot, panel)
    assert _estado_b(cliente, cot) == ("failed", 0, 1) and _operaciones(cot) == [("resultado_desconocido", "resultado_desconocido", False)]
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(AIOperacion).where(AIOperacion.cotizacion_id == id_interno(cot), AIOperacion.estado.in_(("reservada", "proveedor_en_curso")))) == 0


def test_cor016_la_revision_completada_no_deja_operaciones_activas(cliente, cotizaciones_propias, monkeypatch, panel):
    cot = cotizaciones_propias()
    con_distancia(cliente, cot)
    _grupo_a_revision_y_grupo_b_en_vuelo(cliente, cot, monkeypatch)
    r = _resolver(cliente, cot, panel)
    with SessionLocal() as db:
        activas = db.scalar(select(func.count()).select_from(AIOperacion).where(AIOperacion.cotizacion_id == id_interno(cot), AIOperacion.estado.in_(("reservada", "proveedor_en_curso"))))
    assert activas == 0, r.text


def test_cor016_operacion_vigente_no_se_libera_ni_se_completa_la_revision(cliente, cotizaciones_propias, monkeypatch, panel):
    cot = cotizaciones_propias()
    _grupo_a_revision_y_grupo_b_en_vuelo(cliente, cot, monkeypatch, minutos=0)
    antes = (_estado_b(cliente, cot), _operaciones(cot))
    r = _resolver(cliente, cot, panel)
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "estado_incompatible", r.text
    assert (_estado_b(cliente, cot), _operaciones(cot)) == antes == ((("analyzing", 1, 0)), [("proveedor_en_curso", None, True)])


def test_cor016_un_grupo_heredado_de_p2_sin_operacion_de_p1_sigue_recuperandose_a_los_diez_minutos(cliente, cotizaciones_propias, monkeypatch, panel):
    cot = cotizaciones_propias()
    _grupo_a_revision_y_grupo_b_en_vuelo(cliente, cot, monkeypatch, minutos=15)
    with SessionLocal() as db:  # lo que dejaría P2: el grupo en analyzing SIN fila de P1
        db.execute(text("delete from ai_operaciones where cotizacion_id=:c and grupo_id='b'"), {"c": id_interno(cot)})
        db.commit()
    _resolver(cliente, cot, panel)
    assert _estado_b(cliente, cot) == ("failed", 0, 1)  # lo liberó el mecanismo de P2, una vez
    _resolver(cliente, cot, panel)
    assert _estado_b(cliente, cot) == ("failed", 0, 1)


def test_cor016_la_clave_de_una_operacion_desconocida_no_reenvia_la_llamada(cliente, cotizaciones_propias, monkeypatch, contador_proveedor, panel):
    cot = cotizaciones_propias()
    _grupo_a_revision_y_grupo_b_en_vuelo(cliente, cot, monkeypatch)
    _resolver(cliente, cot, panel)  # recupera
    llamadas = len(contador_proveedor)
    r = enviar(cliente, cot, "b", jpeg(960), clave="clave-c16-b-0001")
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "resultado_desconocido"
    assert len(contador_proveedor) == llamadas and _estado_b(cliente, cot) == ("failed", 0, 1)


def test_cor016_una_resolucion_rechazada_deja_la_recuperacion_persistida_y_coherente(cliente, cotizaciones_propias, monkeypatch, panel):
    cot = cotizaciones_propias()
    _grupo_a_revision_y_grupo_b_en_vuelo(cliente, cot, monkeypatch)
    r = _resolver(cliente, cot, panel)  # la cotización no tiene objetos: el servicio de P2 la rechaza DESPUÉS de la recuperación
    assert r.status_code == 422 and r.json()["error"]["codigo"] == "inventario_vacio", r.text
    assert _operaciones(cot) == [("resultado_desconocido", "resultado_desconocido", False)] and _estado_b(cliente, cot) == ("failed", 0, 1)
    _resolver(cliente, cot, panel)
    assert _estado_b(cliente, cot) == ("failed", 0, 1)


# ======================================================================================================================================
# COR-017: descripciones naturales del contenido de las cajas, por /responder y PostgreSQL
# ======================================================================================================================================


def _cajas_como_en_la_prueba_real(cliente, cot, nombre="caja de mudanza", cantidad=13, n=50):
    """Reproduce lo observado en la prueba visual: una línea «caja de mudanza» ×13 (nombre libre del modelo) con la pregunta de contenido pendiente."""
    a = primera_foto(cliente, cot, n)
    caja = next(o for o in a["objetos"] if o["nombre"] == "Caja cerrada")
    with SessionLocal() as db:
        db.execute(text("update inventario_items set nombre=:n, cantidad=:c where cotizacion_id=:id and codigo=:o"), {"n": nombre, "c": cantidad, "id": id_interno(cot), "o": caja["id"]})
        db.commit()
    return a, caja["id"], accion_de(a, "confirmar_contenido", caja["id"])["id"]


def _linea(cliente, cot, oid):
    return next(o for o in estado_p2(cliente, cot)["inventario"] if o["id"] == oid)


def test_cor017_caso_real_13_cajas_con_libros(cliente, cotizaciones_propias, contador_proveedor, sin_proveedores_en_responder):
    cot = cotizaciones_propias()
    a, oid, aid = _cajas_como_en_la_prueba_real(cliente, cot)
    llamadas, ops, evs = len(contador_proveedor), contar(AIOperacion, cotizacion_id=id_interno(cot)), len(eventos(cot))
    r = responder(cliente, cot, aid, descripcion="cajas contienen libros")
    assert r.status_code == 200, r.text
    c = _linea(cliente, cot, oid)
    assert c["cantidad"] == 13 and c["contenido"] == "libros" and c["catalogo_id"] == "caja-mediana-libros"
    assert c["peso_unitario_kg"] == {"min": 32, "estimado": 40, "max": 51} and c["origen_peso"] == "catalogo"
    assert c["peso_unitario_kg"]["estimado"] * c["cantidad"] == 520  # referencia del catálogo, no una medición
    assert all(x["tipo"] != "confirmar_contenido" for x in r.json()["acciones_pendientes"])
    assert (len(contador_proveedor), contar(AIOperacion, cotizacion_id=id_interno(cot)), len(eventos(cot))) == (llamadas, ops, evs) and sin_proveedores_en_responder == []


@pytest.mark.parametrize("texto,sufijo", [
    ("libros", "libros"), ("las cajas contienen libros", "libros"), ("dentro hay libros", "libros"), ("están llenas de libros", "libros"), ("todas contienen libros", "libros"),
    ("ropa", "ropa"), ("las cajas tienen ropa", "ropa"), ("contienen prendas de vestir", "ropa"), ("están llenas de ropa", "ropa"),
    ("utensilios de cocina", "cocina"), ("platos y vasos", "cocina"), ("ollas y sartenes", "cocina"), ("contienen trastes de cocina", "cocina"),
])
def test_cor017_descripciones_afirmativas_asignan_la_variante_del_catalogo(cliente, cotizaciones_propias, texto, sufijo):
    cot = cotizaciones_propias()
    _, oid, aid = _cajas_como_en_la_prueba_real(cliente, cot, n=51 + abs(hash(texto)) % 1000)
    assert responder(cliente, cot, aid, descripcion=texto).status_code == 200
    c = _linea(cliente, cot, oid)
    assert c["catalogo_id"] == f"caja-mediana-{sufijo}" and c["cantidad"] == 13 and c["origen_peso"] == "catalogo" and c["peso_unitario_kg"]["estimado"] > 0


@pytest.mark.parametrize("texto", ["No contienen libros", "Algunas tienen libros", "Creo que tienen ropa"])
def test_cor017_negacion_o_duda_no_asigna_contenido_ni_peso_y_pregunta_una_sola_vez(cliente, cotizaciones_propias, texto):
    cot = cotizaciones_propias()
    _, oid, aid = _cajas_como_en_la_prueba_real(cliente, cot, n=1100 + abs(hash(texto)) % 1000)
    r = responder(cliente, cot, aid, descripcion=texto)
    assert r.status_code == 200, r.text
    c = _linea(cliente, cot, oid)
    assert c["contenido"] is None and c["peso_unitario_kg"] is None and c["origen_peso"] == "desconocido" and c["cantidad"] == 13 and c["requiere_revision"]
    nuevas = [x for x in r.json()["acciones_pendientes"] if x["tipo"] == "confirmar_contenido" and x["objeto_id"] == oid]
    assert len(nuevas) == 1 and nuevas[0]["id"] != aid  # una acción válida de aclaración, no la misma
    r2 = responder(cliente, cot, nuevas[0]["id"], descripcion=texto)
    assert r2.status_code == 200
    assert not [x for x in r2.json()["acciones_pendientes"] if x["tipo"] == "confirmar_contenido"]  # sin ciclo: no se pregunta una tercera vez
    c2 = _linea(cliente, cot, oid)
    assert c2["contenido"] is None and c2["peso_unitario_kg"] is None and c2["cantidad"] == 13


def test_cor017_contenido_mixto_sin_reparto_no_distribuye_ni_asigna_variante(cliente, cotizaciones_propias):
    cot = cotizaciones_propias()
    _, oid, aid = _cajas_como_en_la_prueba_real(cliente, cot, n=1200)
    assert responder(cliente, cot, aid, descripcion="Ropa y libros").status_code == 200
    cajas = [o for o in estado_p2(cliente, cot)["inventario"] if o["categoria"] == "cajas"]
    assert [(o["id"], o["cantidad"]) for o in cajas] == [(oid, 13)] and cajas[0]["peso_unitario_kg"] is None and cajas[0]["catalogo_id"] == "caja-mediana"


def test_cor017_no_se_que_contienen_deja_el_contenido_y_el_peso_desconocidos(cliente, cotizaciones_propias):
    cot = cotizaciones_propias()
    _, oid, aid = _cajas_como_en_la_prueba_real(cliente, cot, n=1201)
    assert responder(cliente, cot, aid, descripcion="No sé qué contienen").status_code == 200
    c = _linea(cliente, cot, oid)
    assert c["contenido"] is None and c["peso_unitario_kg"] is None and c["cantidad"] == 13


def test_cor017_el_reparto_explicito_con_13_cajas_conserva_el_total(cliente, cotizaciones_propias):
    cot = cotizaciones_propias()
    _, oid, aid = _cajas_como_en_la_prueba_real(cliente, cot, n=1202)
    assert responder(cliente, cot, aid, descripcion="6 de ropa, 5 de libros y 2 de utensilios de cocina").status_code == 200
    cajas = [o for o in estado_p2(cliente, cot)["inventario"] if o["categoria"] == "cajas"]
    assert total(cajas) == 13 and sorted((o["catalogo_id"].rsplit("-", 1)[1], o["cantidad"]) for o in cajas) == [("cocina", 2), ("libros", 5), ("ropa", 6)]


def test_cor017_un_peso_manual_previo_no_se_modifica_al_aclarar_el_contenido(cliente, cotizaciones_propias):
    cot = cotizaciones_propias()
    _, oid, aid = _cajas_como_en_la_prueba_real(cliente, cot, n=1203)
    with SessionLocal() as db:  # la persona ya había dado 12.5 kg por caja
        db.execute(text("update inventario_items set peso_min_kg=null, peso_estimado_kg=12.5, peso_max_kg=null, origen_peso='usuario' where cotizacion_id=:id and codigo=:o"), {"id": id_interno(cot), "o": oid})
        db.commit()
    assert responder(cliente, cot, aid, descripcion="las cajas contienen libros").status_code == 200
    c = _linea(cliente, cot, oid)
    assert c["origen_peso"] == "usuario" and c["peso_unitario_kg"]["estimado"] == 12.5 and c["contenido"] == "libros" and c["cantidad"] == 13


def test_cor017_el_contenido_aclarado_sobrevive_a_una_segunda_fotografia(cliente, cotizaciones_propias, monkeypatch):
    cot = cotizaciones_propias()
    _, oid, aid = _cajas_como_en_la_prueba_real(cliente, cot, n=1204)
    assert responder(cliente, cot, aid, descripcion="las cajas contienen libros").status_code == 200
    antes = _linea(cliente, cot, oid)
    monkeypatch.setenv("AI_MOCK_SCENARIO", "sala_cajas_toma2_contenido")
    assert enviar(cliente, cot, "sala", jpeg(1205), clave="clave-c17-foto2").status_code == 200
    despues = _linea(cliente, cot, oid)
    for campo in ("contenido", "catalogo_id", "cantidad", "peso_unitario_kg", "origen_peso"):
        assert despues[campo] == antes[campo], campo
