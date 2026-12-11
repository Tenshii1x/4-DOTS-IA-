"""Rutas del agente de IA (/api/ai/cotizaciones/...) tal como las llama el frontend."""

import hashlib
import io
import time
import uuid
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from PIL import Image
from sqlalchemy import select, update

from app.ai_agents.providers import ErrorProveedor, MockProvider
from app.ai_agents.schemas.analisis import ConsumoProveedor, MetaEjecucion, RespuestaProvider
from app.config import get_settings
from app.models import ConsumoIA, Cotizacion, Grupo, SolicitudIdempotente
from app.seed import cargar
from app.services import agente, cotizaciones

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
    [pregunta] = analisis["acciones_requeridas"]
    assert pregunta["tipo"] == "confirmar_contenido" and pregunta["objeto_id"] == caja["id"]

    estado = client.post(
        f"/api/ai/cotizaciones/{cid}/responder",
        json={"accion_id": pregunta["id"], "metodo": "descripcion", "descripcion": "son puros libros"},
    ).json()
    assert estado["acciones_pendientes"] == []
    caja = next(o for o in estado["inventario"] if o["id"] == caja["id"])
    assert caja["contenido"] == "libros" and caja["catalogo_id"].endswith("libros")
    assert caja["peso_unitario_kg"]["estimado"] > 0 and caja["requiere_revision"] is False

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
    pregunta = _analizar(client, cid).json()["acciones_requeridas"][0]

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


def test_peso_manual_se_aplica_a_la_caja(client):
    cid = _cotizacion(client)
    pregunta = _analizar(client, cid).json()["acciones_requeridas"][0]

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
    assert respuesta.status_code == 422
    assert respuesta.json()["error"]["codigo"] == "idempotency_key_reutilizada"


def test_responder_dos_veces_con_la_misma_llave_no_falla(client):
    cid = _cotizacion(client)
    pregunta = _analizar(client, cid).json()["acciones_requeridas"][0]
    cuerpo = {"accion_id": pregunta["id"], "metodo": "desconocido"}
    cabeceras = {"X-Client-Action-ID": str(uuid.uuid4())}

    primera = client.post(f"/api/ai/cotizaciones/{cid}/responder", json=cuerpo, headers=cabeceras)
    segunda = client.post(f"/api/ai/cotizaciones/{cid}/responder", json=cuerpo, headers=cabeceras)
    assert segunda.status_code == 200 and segunda.json() == primera.json()
    # Sin llave, repetir la respuesta sí es un conflicto: la pregunta ya está respondida.
    assert client.post(f"/api/ai/cotizaciones/{cid}/responder", json=cuerpo).status_code == 409


def test_confirmar_dos_veces_con_la_misma_llave_devuelve_lo_mismo(client):
    cid = _cotizacion(client)
    pregunta = _analizar(client, cid).json()["acciones_requeridas"][0]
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


def test_llave_invalida(client):
    cid = _cotizacion(client)
    respuesta = _analizar(client, cid, clave="corta")
    assert respuesta.status_code == 422
    assert respuesta.json()["error"]["codigo"] == "idempotency_key_invalida"


# --- límites y errores ----------------------------------------------------------------


def test_tercera_foto_del_grupo_es_conflicto(client):
    cid = _cotizacion(client)
    assert _analizar(client, cid).status_code == 200
    assert _analizar(client, cid, foto=_foto((1, 2, 3))).json()["intento"] == 2

    respuesta = _analizar(client, cid, foto=_foto((4, 5, 6)))
    assert respuesta.status_code == 409
    assert respuesta.json()["error"]["codigo"] == "intentos_agotados"


def test_archivo_que_no_es_foto_no_gasta_intento(client):
    cid = _cotizacion(client)
    respuesta = _analizar(client, cid, foto=b"esto no es una imagen")

    assert respuesta.status_code == 422
    assert "sala-1" not in _grupos(client, cid)


def test_foto_demasiado_grande(client, monkeypatch):
    monkeypatch.setenv("AI_MAX_IMAGE_MB", "0.1")
    cid = _cotizacion(client)
    grande = io.BytesIO()
    Image.effect_noise((900, 900), 100).convert("RGB").save(grande, "PNG")

    respuesta = _analizar(client, cid, foto=grande.getvalue())
    assert respuesta.status_code == 413
    assert respuesta.json()["error"]["codigo"] == "imagen_demasiado_grande"


@pytest.mark.parametrize(
    ("datos", "con_foto", "codigo"),
    [
        ({}, True, "grupo_invalido"),
        ({"grupo_id": "../sala"}, True, "grupo_invalido"),
        ({"grupo_id": "sala-1"}, False, "foto_requerida"),
    ],
)
def test_formulario_incompleto(client, datos, con_foto, codigo):
    cid = _cotizacion(client)
    archivos = {"fotos": ("a.jpg", _foto(), "image/jpeg")} if con_foto else {"otro": ("a.txt", b"x", "text/plain")}

    respuesta = client.post(f"/api/ai/cotizaciones/{cid}/analizar", data=datos, files=archivos)
    assert respuesta.status_code == 422
    assert respuesta.json()["error"]["codigo"] == codigo


def test_cotizacion_inexistente(client):
    assert _analizar(client, "COT-NOEXISTE").status_code == 404


def test_fallo_del_proveedor_devuelve_la_foto_al_grupo(client, monkeypatch):
    class ProveedorCaido(MockProvider):
        def analizar(self, solicitud):
            raise ErrorProveedor("conexion", "No se pudo conectar (prueba)")

    monkeypatch.setattr(agente, "_proveedor", lambda cfg: ProveedorCaido())
    cid = _cotizacion(client)

    respuesta = _analizar(client, cid)
    assert respuesta.status_code == 503
    assert respuesta.json()["error"]["codigo"] == "proveedor_conexion"
    grupo = _grupos(client, cid)["sala-1"]
    assert grupo["estado"] == "failed" and grupo["intentos_usuario"] == 0 and grupo["reintentos_tecnicos"] == 1

    monkeypatch.setattr(agente, "_proveedor", lambda cfg: MockProvider())
    assert _analizar(client, cid).json()["intento"] == 1  # el reintento no gastó la foto


def test_proveedor_real_apagado_no_gasta_intento(client, monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "openrouter")
    monkeypatch.setenv("AI_LAB_REAL_ENABLED", "false")
    cid = _cotizacion(client)

    respuesta = _analizar(client, cid)
    assert respuesta.status_code == 503
    assert respuesta.json()["error"]["codigo"] == "modo_real_deshabilitado"
    assert _grupos(client, cid) == {}


def test_proveedor_real_se_llama_con_la_foto_procesada(client, monkeypatch):
    """Un proveedor no simulado se llama con analizar_async y la foto ya procesada."""
    recibido = {}

    class ProveedorReal:
        nombre, modelo, simulado = "openrouter", "modelo/prueba", False

        async def analizar_async(self, solicitud, imagen):
            recibido["mime"] = imagen.tipo_mime
            consumo = ConsumoProveedor(
                request_id="cc-prueba-1", proveedor="openrouter", modelo="modelo/prueba", tokens_entrada=10,
                tokens_salida=5, imagenes=1, costo_reportado_usd=Decimal("0.0001"), simulado=False,
            )
            meta = MetaEjecucion(simulado=False, proveedor="openrouter", modelo="modelo/prueba", request_id="cc-prueba-1")
            return RespuestaProvider(detecciones=[{"nombre": "Lavadora", "cantidad": 1}], consumo=consumo, meta=meta)

    monkeypatch.setattr(agente, "_proveedor", lambda cfg: ProveedorReal())
    monkeypatch.setattr(agente, "_registrar_consumo", lambda *a, **k: None)
    cid = _cotizacion(client)

    analisis = _analizar(client, cid).json()
    assert recibido["mime"] == "image/jpeg"
    assert analisis["simulado"] is False and analisis["request_id"] == "cc-prueba-1"
    assert [o["catalogo_id"] for o in analisis["objetos"]] == ["lavadora"]
    assert analisis["estado"] == "awaiting_confirmation"


def test_envio_sin_content_length_se_corta_al_pasar_el_limite(client, monkeypatch):
    """Chunked (sin Content-Length): el tope se aplica al cuerpo recibido, no al encabezado."""
    monkeypatch.setenv("AI_MAX_IMAGE_MB", "0.1")
    cid = _cotizacion(client)
    limite = "--lim"
    inicio = (f"{limite}\r\nContent-Disposition: form-data; name=\"grupo_id\"\r\n\r\nsala-1\r\n"
              f"{limite}\r\nContent-Disposition: form-data; name=\"fotos\"; filename=\"a.jpg\"\r\n"
              "Content-Type: image/jpeg\r\n\r\n").encode()
    def cuerpo():
        yield inicio
        for _ in range(40):  # 2.5 MB
            yield b"\xff" * 64 * 1024

    respuesta = client.post(
        f"/api/ai/cotizaciones/{cid}/analizar",
        content=cuerpo(),
        headers={"Content-Type": "multipart/form-data; boundary=lim"},
    )
    assert respuesta.status_code == 413


def _reserva(db_session, cid, clave, grupo="sala-1", foto=None):
    cotizacion = db_session.scalar(select(Cotizacion).where(Cotizacion.codigo == cid))
    huella = agente._huella("analizar", grupo, hashlib.sha256(foto or _foto()).hexdigest())
    db_session.add(SolicitudIdempotente(cotizacion_id=cotizacion.id, clave=clave, operacion="analizar", huella=huella))
    db_session.flush()
    return cotizacion


def test_reintento_mientras_la_primera_sigue_en_curso(client, db_session):
    cid = _cotizacion(client)
    clave = str(uuid.uuid4())
    _reserva(db_session, cid, clave)

    respuesta = _analizar(client, cid, clave=clave)
    assert respuesta.status_code == 409
    assert respuesta.json()["error"]["codigo"] == "solicitud_en_curso"
    assert "sala-1" not in _grupos(client, cid)  # no gastó la foto


def test_reserva_de_una_peticion_que_murio_se_retoma(client, db_session):
    cid = _cotizacion(client)
    clave = str(uuid.uuid4())
    cotizacion = _reserva(db_session, cid, clave)
    db_session.execute(
        update(SolicitudIdempotente)
        .where(SolicitudIdempotente.cotizacion_id == cotizacion.id)
        .values(creado_en=SolicitudIdempotente.creado_en - agente.RESERVA_VENCIDA - timedelta(minutes=1))
    )

    assert _analizar(client, cid, clave=clave).status_code == 200


def test_si_falla_la_llave_se_libera_para_el_reintento(client, monkeypatch):
    class ProveedorCaido(MockProvider):
        def analizar(self, solicitud):
            raise ErrorProveedor("timeout", "Tardó demasiado (prueba)")

    cid = _cotizacion(client)
    clave = str(uuid.uuid4())
    monkeypatch.setattr(agente, "_proveedor", lambda cfg: ProveedorCaido())
    assert _analizar(client, cid, clave=clave).status_code == 504

    monkeypatch.setattr(agente, "_proveedor", lambda cfg: MockProvider())
    respuesta = _analizar(client, cid, clave=clave)
    assert respuesta.status_code == 200 and "idempotent-replayed" not in respuesta.headers
    assert respuesta.json()["intento"] == 1


def test_error_al_guardar_devuelve_la_foto(client, monkeypatch):
    cid = _cotizacion(client)

    def falla(*_a, **_k):
        raise RuntimeError("fallo inesperado (prueba)")

    monkeypatch.setattr(cotizaciones, "guardar_analisis", falla)
    with pytest.raises(RuntimeError):
        _analizar(client, cid)
    grupo = _grupos(client, cid)["sala-1"]
    assert grupo["estado"] == "failed" and grupo["intentos_usuario"] == 0


def test_analisis_que_nunca_termino_se_libera(client, db_session):
    """Si el proceso murió a media llamada, el grupo no se queda en analyzing para siempre."""
    cid = _cotizacion(client)
    cotizaciones.registrar_intento(db_session, cid, "sala-1")
    db_session.execute(
        update(Grupo)
        .where(Grupo.grupo_id == "sala-1")
        .values(analizando_desde=Grupo.analizando_desde - cotizaciones.ANALISIS_VENCIDO - timedelta(minutes=1))
    )
    assert _grupos(client, cid)["sala-1"]["estado"] == "analyzing"

    analisis = _analizar(client, cid).json()
    assert analisis["intento"] == 1  # la foto perdida no contó
    assert _grupos(client, cid)["sala-1"]["reintentos_tecnicos"] == 1


def test_analisis_reciente_no_se_libera(client, db_session):
    cid = _cotizacion(client)
    cotizaciones.registrar_intento(db_session, cid, "sala-1")

    assert cotizaciones.liberar_analisis_vencidos(db_session, cid) == []
    assert _grupos(client, cid)["sala-1"]["estado"] == "analyzing"



def test_subida_lenta_se_corta():
    """Un cuerpo que no termina de llegar se corta con 408 (no retiene la petición)."""
    import asyncio

    from starlette.requests import Request

    from app.errors import AppError
    from app.routers import ia

    async def nunca_llega():
        await asyncio.sleep(10)

    async def probar():
        peticion = Request({"type": "http", "method": "POST", "headers": []}, nunca_llega)
        limitada = ia._con_tope(peticion, 1000, 1000, 0.05)
        with pytest.raises(AppError) as error:
            await limitada.receive()
        return error.value

    error = asyncio.run(probar())
    assert error.status_code == 408 and error.codigo == "subida_lenta"


def test_la_liberacion_de_un_analisis_vencido_no_se_deshace(client, db_session):
    """Confirmar devuelve 409 por el grupo liberado, pero el grupo no vuelve a analyzing."""
    cid = _cotizacion(client)
    _analizar(client, cid, grupo="cocina-1")
    inventario = client.get(f"/api/cotizaciones/{cid}/estado").json()["inventario"]
    cotizaciones.registrar_intento(db_session, cid, "sala-1")
    db_session.execute(
        update(Grupo)
        .where(Grupo.grupo_id == "sala-1")
        .values(analizando_desde=Grupo.analizando_desde - cotizaciones.ANALISIS_VENCIDO - timedelta(minutes=1))
    )

    respuesta = client.post(f"/api/ai/cotizaciones/{cid}/confirmar", json={"inventario": inventario, "confirmado": True},
                            headers={"Idempotency-Key": str(uuid.uuid4())})
    assert respuesta.status_code == 409
    assert _grupos(client, cid)["sala-1"]["estado"] == "failed"
