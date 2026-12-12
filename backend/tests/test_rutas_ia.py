"""Rutas de P2 del agente: POST /api/ai/cotizaciones/{id}/responder y /confirmar.

/analizar es de P1 (app.ai_agents.router) y se prueba en su rama. Aquí el inventario de
una foto se guarda como lo hace P1: registrar_intento + guardar_analisis (servicios de P2).
"""

import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import select, update

from app.config import get_settings
from app.models import Cotizacion, Grupo, SolicitudIdempotente
from app.schemas.contrato import (
    AccionRequerida,
    Calidad,
    Estado,
    MetodoRespuesta,
    ObjetoInventario,
    ResultadoAnalisis,
    TipoAccion,
)
from app.seed import cargar
from app.services import agente, catalogo, cotizaciones

TRASLADO = {"origen": "Calle 1", "destino": "Calle 2", "distancia_km": 12}


@pytest.fixture(autouse=True)
def catalogo_cargado(db_session):
    cargar(db_session, Path(get_settings().seeds_dir))


def _cotizacion(client) -> str:
    return client.post("/api/cotizaciones", json={"traslado": TRASLADO}).json()["cotizacion_id"]


def _analizar(db_session, cid: str, grupo: str = "sala-1") -> dict:
    """Lo que guarda el /analizar de P1 para una foto: sofá, mesa, TV y una caja cerrada con su pregunta."""
    intento = cotizaciones.registrar_intento(db_session, cid, grupo)
    nombres = ["Sofá de tres plazas", "Mesa de comedor", "Televisor", "Caja cerrada"]
    objetos = [
        catalogo.enriquecer_objeto(
            db_session, ObjetoInventario(id=f"obj-{i:03d}", grupo_id=grupo, nombre=nombre, cantidad=1)
        )
        for i, nombre in enumerate(nombres, start=1)
    ]
    caja = objetos[-1].model_copy(update={"requiere_revision": True})
    objetos[-1] = caja
    pregunta = AccionRequerida(
        id="act-001",
        objeto_id=caja.id,
        grupo_id=grupo,
        tipo=TipoAccion.CONFIRMAR_CONTENIDO,
        pregunta="¿Qué contiene la caja?",
        metodos_permitidos=[MetodoRespuesta.DESCRIPCION, MetodoRespuesta.PESO_MANUAL, MetodoRespuesta.DESCONOCIDO],
    )
    guardado = cotizaciones.guardar_analisis(
        db_session,
        ResultadoAnalisis(
            cotizacion_id=cid,
            grupo_id=grupo,
            intento=intento,
            estado=Estado.AWAITING_INFORMATION,
            calidad=Calidad.OK,
            objetos=objetos,
            acciones_requeridas=[pregunta],
        ),
    )
    db_session.flush()
    return guardado.model_dump(mode="json")


def _grupos(client, cid) -> dict:
    return {g["grupo_id"]: g for g in client.get(f"/api/cotizaciones/{cid}/estado").json()["grupos"]}


def _vencer(db_session, grupo: str) -> None:
    db_session.execute(
        update(Grupo)
        .where(Grupo.grupo_id == grupo)
        .values(analizando_desde=Grupo.analizando_desde - cotizaciones.ANALISIS_VENCIDO - timedelta(minutes=1))
    )


# --- flujo completo -----------------------------------------------------------------


def test_flujo_completo_pregunta_confirmacion_y_precio(client, db_session):
    cid = _cotizacion(client)
    analisis = _analizar(db_session, cid)
    [pregunta] = analisis["acciones_requeridas"]
    caja_id = pregunta["objeto_id"]

    estado = client.post(
        f"/api/ai/cotizaciones/{cid}/responder",
        json={"accion_id": pregunta["id"], "metodo": "descripcion", "descripcion": "son puros libros"},
    ).json()
    assert estado["acciones_pendientes"] == []
    caja = next(o for o in estado["inventario"] if o["id"] == caja_id)
    assert caja["contenido"] == "libros" and caja["catalogo_id"].endswith("libros")
    assert caja["peso_unitario_kg"]["estimado"] > 0 and caja["requiere_revision"] is False

    confirmado = client.post(
        f"/api/ai/cotizaciones/{cid}/confirmar", json={"inventario": estado["inventario"], "confirmado": True}
    ).json()
    assert confirmado["estado"] == "completed"

    resultado = client.get(f"/api/cotizaciones/{cid}").json()
    assert resultado["precio"]["moneda"] == "USD" and resultado["precio"]["min"] > 0
    assert client.get(f"/api/cotizaciones/{cid}/pdf").status_code == 200


def test_contenido_no_reconocido_no_inventa_el_peso(client, db_session):
    cid = _cotizacion(client)
    pregunta = _analizar(db_session, cid)["acciones_requeridas"][0]

    estado = client.post(
        f"/api/ai/cotizaciones/{cid}/responder",
        json={"accion_id": pregunta["id"], "metodo": "descripcion", "descripcion": "ropa y libros"},
    ).json()
    caja = next(o for o in estado["inventario"] if o["id"] == pregunta["objeto_id"])
    assert caja["peso_unitario_kg"] is None and caja["requiere_revision"] is True
    assert caja["contenido"] == "ropa y libros"

    # El cálculo acota la caja con el peso máximo de su tamaño en el catálogo: hay precio,
    # pero el peso estimado total queda desconocido (no se inventa).
    client.post(f"/api/ai/cotizaciones/{cid}/confirmar", json={"inventario": estado["inventario"], "confirmado": True})
    resultado = client.get(f"/api/cotizaciones/{cid}").json()
    assert resultado["estado"] == "completed" and resultado["peso_estimado_kg"] is None


def test_peso_manual_se_aplica_a_la_caja(client, db_session):
    cid = _cotizacion(client)
    pregunta = _analizar(db_session, cid)["acciones_requeridas"][0]

    estado = client.post(
        f"/api/ai/cotizaciones/{cid}/responder",
        json={"accion_id": pregunta["id"], "metodo": "peso_manual", "peso_unitario_kg": 12},
    ).json()
    caja = next(o for o in estado["inventario"] if o["id"] == pregunta["objeto_id"])
    assert caja["peso_unitario_kg"]["estimado"] == 12 and caja["origen_peso"] == "usuario"


def test_responder_solo_cambia_el_grupo_de_la_pregunta(client, db_session):
    cid = _cotizacion(client)
    pregunta = _analizar(db_session, cid, "sala-1")["acciones_requeridas"][0]
    _analizar(db_session, cid, "cocina-1")
    antes = {o["id"]: o for o in client.get(f"/api/cotizaciones/{cid}/estado").json()["inventario"]}

    estado = client.post(
        f"/api/ai/cotizaciones/{cid}/responder",
        json={"accion_id": pregunta["id"], "metodo": "descripcion", "descripcion": "libros"},
    ).json()
    despues = {o["id"]: o for o in estado["inventario"]}
    assert despues.keys() == antes.keys()
    cambiados = {i for i in antes if antes[i] != despues[i]}
    assert cambiados == {pregunta["objeto_id"]}


# --- Idempotency-Key ----------------------------------------------------------------


def test_responder_dos_veces_con_la_misma_llave_no_falla(client, db_session):
    cid = _cotizacion(client)
    pregunta = _analizar(db_session, cid)["acciones_requeridas"][0]
    cuerpo = {"accion_id": pregunta["id"], "metodo": "desconocido"}
    cabeceras = {"X-Client-Action-ID": str(uuid.uuid4())}

    primera = client.post(f"/api/ai/cotizaciones/{cid}/responder", json=cuerpo, headers=cabeceras)
    segunda = client.post(f"/api/ai/cotizaciones/{cid}/responder", json=cuerpo, headers=cabeceras)
    assert segunda.status_code == 200 and segunda.json() == primera.json()
    assert segunda.headers.get("idempotent-replayed") == "true"
    # Sin llave, repetir la respuesta sí es un conflicto: la pregunta ya está respondida.
    assert client.post(f"/api/ai/cotizaciones/{cid}/responder", json=cuerpo).status_code == 409


def test_confirmar_dos_veces_con_la_misma_llave_devuelve_lo_mismo(client, db_session):
    cid = _cotizacion(client)
    pregunta = _analizar(db_session, cid)["acciones_requeridas"][0]
    estado = client.post(
        f"/api/ai/cotizaciones/{cid}/responder",
        json={"accion_id": pregunta["id"], "metodo": "descripcion", "descripcion": "ropa"},
    ).json()
    cuerpo = {"inventario": estado["inventario"], "confirmado": True}
    cabeceras = {"Idempotency-Key": str(uuid.uuid4())}

    primera = client.post(f"/api/ai/cotizaciones/{cid}/confirmar", json=cuerpo, headers=cabeceras)
    segunda = client.post(f"/api/ai/cotizaciones/{cid}/confirmar", json=cuerpo, headers=cabeceras)
    assert primera.json()["estado"] == "completed"
    assert segunda.status_code == 200 and segunda.json() == primera.json()


def test_la_misma_llave_con_otra_respuesta_es_un_error(client, db_session):
    cid = _cotizacion(client)
    pregunta = _analizar(db_session, cid)["acciones_requeridas"][0]
    cabeceras = {"Idempotency-Key": str(uuid.uuid4())}
    client.post(
        f"/api/ai/cotizaciones/{cid}/responder", json={"accion_id": pregunta["id"], "metodo": "desconocido"}, headers=cabeceras
    )

    otra = client.post(
        f"/api/ai/cotizaciones/{cid}/responder",
        json={"accion_id": pregunta["id"], "metodo": "peso_manual", "peso_unitario_kg": 5},
        headers=cabeceras,
    )
    assert otra.status_code == 422 and otra.json()["error"]["codigo"] == "idempotency_key_reutilizada"


def test_llave_invalida(client, db_session):
    cid = _cotizacion(client)
    pregunta = _analizar(db_session, cid)["acciones_requeridas"][0]
    respuesta = client.post(
        f"/api/ai/cotizaciones/{cid}/responder",
        json={"accion_id": pregunta["id"], "metodo": "desconocido"},
        headers={"Idempotency-Key": "corta"},
    )
    assert respuesta.status_code == 422
    assert respuesta.json()["error"]["codigo"] == "idempotency_key_invalida"


def test_cotizacion_inexistente(client):
    respuesta = client.post(
        "/api/ai/cotizaciones/COT-NOEXISTE123/responder",
        json={"accion_id": "act-001", "metodo": "desconocido"},
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )
    assert respuesta.status_code == 404


def _reserva(db_session, cid, clave, cuerpo):
    cotizacion = db_session.scalar(select(Cotizacion).where(Cotizacion.codigo == cid))
    from app.schemas.contrato import RespuestaAccion

    huella = agente._huella("responder", RespuestaAccion.model_validate(cuerpo).model_dump_json())
    db_session.add(SolicitudIdempotente(cotizacion_id=cotizacion.id, clave=clave, operacion="responder", huella=huella))
    db_session.flush()
    return cotizacion


def test_reintento_mientras_la_primera_sigue_en_curso(client, db_session):
    cid = _cotizacion(client)
    pregunta = _analizar(db_session, cid)["acciones_requeridas"][0]
    cuerpo = {"accion_id": pregunta["id"], "metodo": "desconocido"}
    clave = str(uuid.uuid4())
    _reserva(db_session, cid, clave, cuerpo)

    respuesta = client.post(f"/api/ai/cotizaciones/{cid}/responder", json=cuerpo, headers={"Idempotency-Key": clave})
    assert respuesta.status_code == 409
    assert respuesta.json()["error"]["codigo"] == "solicitud_en_curso"


def test_reserva_de_una_peticion_que_murio_se_retoma(client, db_session):
    cid = _cotizacion(client)
    pregunta = _analizar(db_session, cid)["acciones_requeridas"][0]
    cuerpo = {"accion_id": pregunta["id"], "metodo": "desconocido"}
    clave = str(uuid.uuid4())
    cotizacion = _reserva(db_session, cid, clave, cuerpo)
    db_session.execute(
        update(SolicitudIdempotente)
        .where(SolicitudIdempotente.cotizacion_id == cotizacion.id)
        .values(creado_en=SolicitudIdempotente.creado_en - agente.RESERVA_VENCIDA - timedelta(minutes=1))
    )

    respuesta = client.post(f"/api/ai/cotizaciones/{cid}/responder", json=cuerpo, headers={"Idempotency-Key": clave})
    assert respuesta.status_code == 200 and "idempotent-replayed" not in respuesta.headers


def test_si_falla_la_llave_se_libera_para_el_reintento(client, db_session, monkeypatch):
    cid = _cotizacion(client)
    pregunta = _analizar(db_session, cid)["acciones_requeridas"][0]
    cuerpo = {"accion_id": pregunta["id"], "metodo": "desconocido"}
    cabeceras = {"Idempotency-Key": str(uuid.uuid4())}
    original = cotizaciones.registrar_respuesta

    def falla_una_vez(*args, **kwargs):
        monkeypatch.setattr(cotizaciones, "registrar_respuesta", original)
        raise RuntimeError("fallo inesperado (prueba)")

    monkeypatch.setattr(cotizaciones, "registrar_respuesta", falla_una_vez)
    with pytest.raises(RuntimeError):
        client.post(f"/api/ai/cotizaciones/{cid}/responder", json=cuerpo, headers=cabeceras)

    respuesta = client.post(f"/api/ai/cotizaciones/{cid}/responder", json=cuerpo, headers=cabeceras)
    assert respuesta.status_code == 200 and "idempotent-replayed" not in respuesta.headers


# --- análisis que nunca terminó -------------------------------------------------------


def test_confirmar_libera_un_analisis_que_nunca_termino(client, db_session):
    """Si el proceso murió a media llamada, el grupo no se queda en analyzing para siempre:
    la foto vuelve al grupo (fallo técnico) y la liberación no se deshace aunque confirmar falle."""
    cid = _cotizacion(client)
    _analizar(db_session, cid, "cocina-1")
    inventario = client.get(f"/api/cotizaciones/{cid}/estado").json()["inventario"]
    cotizaciones.registrar_intento(db_session, cid, "sala-1")
    _vencer(db_session, "sala-1")

    respuesta = client.post(
        f"/api/ai/cotizaciones/{cid}/confirmar",
        json={"inventario": inventario, "confirmado": True},
        headers={"Idempotency-Key": str(uuid.uuid4())},
    )
    assert respuesta.status_code == 409
    grupo = _grupos(client, cid)["sala-1"]
    assert grupo["estado"] == "failed" and grupo["intentos_usuario"] == 0 and grupo["reintentos_tecnicos"] == 1


def test_analisis_reciente_no_se_libera(client, db_session):
    cid = _cotizacion(client)
    cotizaciones.registrar_intento(db_session, cid, "sala-1")

    assert cotizaciones.liberar_analisis_vencidos(db_session, cid) == []
    assert _grupos(client, cid)["sala-1"]["estado"] == "analyzing"
