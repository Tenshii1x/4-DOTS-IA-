"""Rutas del agente de IA (/api/ai/cotizaciones/...) tal como las llama el frontend."""

import io
import uuid
from pathlib import Path

import pytest
from PIL import Image
from sqlalchemy import select

from app.config import get_settings
from app.models import ConsumoIA
from app.seed import cargar

TRASLADO = {"origen": "Calle 1", "destino": "Calle 2", "distancia_km": 12}


@pytest.fixture(autouse=True)
def catalogo_cargado(db_session, monkeypatch):
    cargar(db_session, Path(get_settings().seeds_dir))
    monkeypatch.setenv("AI_PROVIDER", "mock")


def _foto(color=(180, 150, 120)) -> bytes:
    salida = io.BytesIO()
    Image.new("RGB", (640, 480), color).save(salida, "JPEG")
    return salida.getvalue()


def _cotizacion(client) -> str:
    return client.post("/api/cotizaciones", json={"traslado": TRASLADO}).json()["cotizacion_id"]


def _analizar(client, cid, grupo="sala-1", foto=None, clave=None):
    return client.post(
        f"/api/ai/cotizaciones/{cid}/analizar",
        data={"grupo_id": grupo},
        files={"fotos": ("sala.jpg", foto or _foto(), "image/jpeg")},
        headers={"Idempotency-Key": clave} if clave else {},
    )


def _accion(analisis, tipo):
    return next(a for a in analisis["acciones_requeridas"] if a["tipo"] == tipo)


def _aclarar_mesa(client, cid, analisis) -> dict:
    """La mesa del Mock es ambigua (4 o 6 personas): la persona lo aclara y el catálogo completa medidas y peso (variante)."""
    pregunta = _accion(analisis, "confirmar_peso")
    return client.post(f"/api/ai/cotizaciones/{cid}/responder",
                       json={"accion_id": pregunta["id"], "metodo": "descripcion", "descripcion": "de 6 personas"}).json()


def _grupos(client, cid) -> dict:
    return {g["grupo_id"]: g for g in client.get(f"/api/cotizaciones/{cid}/estado").json()["grupos"]}


# --- flujo completo -----------------------------------------------------------------


def test_flujo_completo_foto_pregunta_confirmacion_y_precio(client):
    cid = _cotizacion(client)

    analisis = _analizar(client, cid).json()
    assert analisis["simulado"] is True and analisis["proveedor"] == "mock"
    assert analisis["estado"] == "awaiting_information"
    por_nombre = {o["nombre"]: o for o in analisis["objetos"]}
    assert por_nombre["Sofá de tres plazas"]["catalogo_id"] == "sofa-3-plazas"  # catálogo de PostgreSQL
    caja = por_nombre["Caja cerrada"]
    assert caja["peso_unitario_kg"] is None and caja["requiere_revision"] is True
    pregunta = _accion(analisis, "confirmar_contenido")
    assert pregunta["objeto_id"] == caja["id"]

    estado = client.post(
        f"/api/ai/cotizaciones/{cid}/responder",
        json={"accion_id": pregunta["id"], "metodo": "descripcion", "descripcion": "son puros libros"},
    ).json()
    caja = next(o for o in estado["inventario"] if o["id"] == caja["id"])
    assert "libros" in caja["contenido"] and caja["catalogo_id"].endswith("libros") and caja["cantidad"] == 5
    assert caja["peso_unitario_kg"]["estimado"] > 0 and caja["origen_peso"] == "catalogo"  # peso del catálogo (no inventado)
    assert [a["tipo"] for a in estado["acciones_pendientes"]] == ["confirmar_peso"]  # solo queda la aclaración de la mesa
    estado = client.post(f"/api/ai/cotizaciones/{cid}/responder", json={"accion_id": estado["acciones_pendientes"][0]["id"], "metodo": "descripcion", "descripcion": "de 6 personas"}).json()
    assert estado["acciones_pendientes"] == []

    confirmado = client.post(
        f"/api/ai/cotizaciones/{cid}/confirmar", json={"inventario": estado["inventario"], "confirmado": True}
    ).json()
    assert confirmado["estado"] == "completed"

    resultado = client.get(f"/api/cotizaciones/{cid}").json()
    assert resultado["precio"]["moneda"] == "USD" and resultado["precio"]["min"] > 0
    assert client.get(f"/api/cotizaciones/{cid}/pdf").status_code == 200


def test_el_consumo_simulado_queda_registrado_en_cero(client, db_session):
    cid = _cotizacion(client)
    request_id = _analizar(client, cid).json()["request_id"]

    fila = db_session.scalar(select(ConsumoIA).where(ConsumoIA.request_id == request_id))
    assert fila is not None and fila.simulado is True and fila.costo_estimado_usd == 0


def test_contenido_no_reconocido_no_inventa_el_peso(client):
    cid = _cotizacion(client)
    analisis = _analizar(client, cid).json()
    pregunta = _accion(analisis, "confirmar_contenido")

    estado = client.post(
        f"/api/ai/cotizaciones/{cid}/responder",
        json={"accion_id": pregunta["id"], "metodo": "descripcion", "descripcion": "ropa y libros"},
    ).json()
    estado = _aclarar_mesa(client, cid, analisis)
    caja = next(o for o in estado["inventario"] if o["id"] == pregunta["objeto_id"])
    assert caja["peso_unitario_kg"] is None and caja["requiere_revision"] is True
    assert caja["contenido"] == "ropa y libros"

    # El cálculo acota la caja con el peso máximo de su tamaño en el catálogo: hay precio,
    # pero el peso estimado total queda desconocido (no se inventa).
    client.post(f"/api/ai/cotizaciones/{cid}/confirmar", json={"inventario": estado["inventario"], "confirmado": True})
    resultado = client.get(f"/api/cotizaciones/{cid}").json()
    assert resultado["estado"] == "completed" and resultado["peso_estimado_kg"] is None


def test_peso_manual_se_aplica_a_la_caja(client):
    cid = _cotizacion(client)
    pregunta = _accion(_analizar(client, cid).json(), "confirmar_contenido")

    estado = client.post(
        f"/api/ai/cotizaciones/{cid}/responder",
        json={"accion_id": pregunta["id"], "metodo": "peso_manual", "peso_unitario_kg": 12},
    ).json()
    caja = next(o for o in estado["inventario"] if o["id"] == pregunta["objeto_id"])
    assert caja["peso_unitario_kg"]["estimado"] == 12 and caja["origen_peso"] == "usuario"


# --- Idempotency-Key ----------------------------------------------------------------


def test_reintento_con_la_misma_llave_no_gasta_otra_foto(client):
    cid = _cotizacion(client)
    clave = str(uuid.uuid4())

    primera = _analizar(client, cid, clave=clave)
    segunda = _analizar(client, cid, clave=clave)

    assert segunda.status_code == 200 and segunda.json() == primera.json()
    assert segunda.headers["idempotent-replayed"] == "true"
    assert "idempotent-replayed" not in primera.headers
    assert _grupos(client, cid)["sala-1"]["intentos_usuario"] == 1


def test_la_misma_llave_con_otra_foto_es_un_error(client):
    cid = _cotizacion(client)
    clave = str(uuid.uuid4())
    _analizar(client, cid, clave=clave)

    respuesta = _analizar(client, cid, foto=_foto((10, 20, 30)), clave=clave)
    assert respuesta.status_code == 409 and respuesta.json()["error"]["codigo"] == "clave_reutilizada"


def test_responder_dos_veces_con_la_misma_llave_no_falla(client):
    cid = _cotizacion(client)
    pregunta = _accion(_analizar(client, cid).json(), "confirmar_contenido")
    cuerpo = {"accion_id": pregunta["id"], "metodo": "desconocido"}
    cabeceras = {"X-Client-Action-ID": str(uuid.uuid4())}

    primera = client.post(f"/api/ai/cotizaciones/{cid}/responder", json=cuerpo, headers=cabeceras)
    segunda = client.post(f"/api/ai/cotizaciones/{cid}/responder", json=cuerpo, headers=cabeceras)
    assert segunda.status_code == 200 and segunda.json() == primera.json()
    # Sin llave, repetir la respuesta sí es un conflicto: la pregunta ya está respondida.
    assert client.post(f"/api/ai/cotizaciones/{cid}/responder", json=cuerpo).status_code == 409


def test_confirmar_dos_veces_con_la_misma_llave_devuelve_lo_mismo(client):
    cid = _cotizacion(client)
    analisis = _analizar(client, cid).json()
    pregunta = _accion(analisis, "confirmar_contenido")
    client.post(f"/api/ai/cotizaciones/{cid}/responder", json={"accion_id": pregunta["id"], "metodo": "descripcion", "descripcion": "ropa"})
    estado = _aclarar_mesa(client, cid, analisis)
    cuerpo = {"inventario": estado["inventario"], "confirmado": True}
    cabeceras = {"Idempotency-Key": str(uuid.uuid4())}

    primera = client.post(f"/api/ai/cotizaciones/{cid}/confirmar", json=cuerpo, headers=cabeceras)
    segunda = client.post(f"/api/ai/cotizaciones/{cid}/confirmar", json=cuerpo, headers=cabeceras)
    assert primera.json()["estado"] == "completed"
    assert segunda.status_code == 200 and segunda.json() == primera.json()


def test_llave_invalida(client):
    cid = _cotizacion(client)
    respuesta = _analizar(client, cid, clave="corta")
    assert respuesta.status_code == 422
    assert respuesta.json()["error"]["codigo"] == "clave_invalida"


# --- límites y errores (el detalle de los límites de P1 está en app/ai_agents/tests_postgres) ---------------------------------------


def test_tercera_foto_del_grupo_es_conflicto(client):
    cid = _cotizacion(client)
    assert _analizar(client, cid).status_code == 200
    assert _analizar(client, cid, foto=_foto((1, 2, 3))).json()["intento"] == 2

    respuesta = _analizar(client, cid, foto=_foto((4, 5, 6)))
    assert respuesta.status_code == 409
    assert respuesta.json()["error"]["codigo"] == "limite_de_fotos"


def test_archivo_que_no_es_foto_no_gasta_intento(client):
    cid = _cotizacion(client)
    respuesta = client.post(f"/api/ai/cotizaciones/{cid}/analizar", data={"grupo_id": "sala-1"}, files={"fotos": ("x.jpg", b"no soy una foto", "image/jpeg")})
    assert respuesta.status_code == 422
    assert _grupos(client, cid) == {}


def test_cotizacion_inexistente(client):
    assert _analizar(client, "COT-NOEXISTE00000000000000000").status_code == 404


def test_una_sola_ruta_de_analisis_y_acepta_imagen_o_fotos(client):
    rutas = [p for p in client.get("/openapi.json").json()["paths"] if p.endswith("/analizar")]
    assert rutas == ["/api/ai/cotizaciones/{cotizacion_id}/analizar"]
    cid = _cotizacion(client)
    r = client.post(f"/api/ai/cotizaciones/{cid}/analizar", data={"grupo_id": "g"}, files={"imagen": ("a.jpg", _foto(), "image/jpeg")})
    assert r.status_code == 200 and r.json()["simulado"] is True


def test_el_analisis_responde_con_el_contrato_unificado(client):
    cid = _cotizacion(client)
    r = _analizar(client, cid)
    cuerpo = r.json()
    assert {"cotizacion_id", "grupo_id", "intento", "estado", "calidad", "objetos", "acciones_requeridas"} <= set(cuerpo)
    assert cuerpo["proveedor"] == "mock" and cuerpo["modelo"] == "mock-v1" and cuerpo["simulado"] is True and cuerpo["request_id"].startswith("ai-")
    assert r.headers["x-simulado"] == "true" and r.headers["x-fotos-usadas"] == "1" and r.headers["x-fotos-restantes"] == "1"
