"""PDF de la cotización, registro del caso y seguimiento (CT-005)."""

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.config import Settings, get_settings
from app.errors import AppError
from app.main import app
from app.models import Caso
from app.schemas.caso import CambioEstadoCaso
from app.schemas.contrato import ObjetoInventario, ResultadoCotizacion, SolicitudCotizacion, Traslado
from app.seed import cargar
from app.services import casos
from app.services import cotizaciones as servicio
from app.services import pdf

SOFA = ObjetoInventario(
    nombre="Sofá 3 plazas",
    catalogo_id="sofa-3-plazas",
    medidas_cm=(210, 90, 85),
    origen_medidas="catalogo",
    peso_unitario_kg={"min": 31.5, "estimado": 45, "max": 58.5},
    origen_peso="catalogo",
)
CAJAS = ObjetoInventario(
    nombre="Caja con ropa",
    cantidad=10,
    contenido="ropa",
    medidas_cm=(50, 40, 40),
    origen_medidas="catalogo",
    peso_unitario_kg={"estimado": 9, "max": 12},
    origen_peso="usuario",
)
TRASLADO = Traslado(origen="Calle Uno 10", destino="Calle Dos 20", distancia_km=20, piso_origen=2)


def _codigo(error: pytest.ExceptionInfo[AppError]) -> tuple[int, str]:
    return error.value.status_code, error.value.codigo


# --- PDF sin BD ---------------------------------------------------------------------


def _datos(inventario=(SOFA, CAJAS)) -> pdf.DatosPDF:
    resultado = ResultadoCotizacion(
        cotizacion_id="COT-X",
        estado="completed",
        volumen_m3=2.4065,
        volumen_con_margen_m3=2.767475,
        peso_estimado_kg=135,
        peso_maximo_estimado_kg=178.5,
        vehiculo={"id": "camioneta", "nombre": "Camioneta 1.5 t", "capacidad_m3": 9, "carga_util_kg": 1500},
        ayudantes=2,
        precio={"min": Decimal(2200), "max": Decimal(2850), "moneda": "USD"},
        inventario=list(inventario),
    )
    return pdf.DatosPDF(
        folio="000042",
        caso_id="CASO-000007",
        emitido_en=datetime(2026, 12, 10, 18, 30, tzinfo=UTC),
        seguimiento_url="http://localhost:8000/api/seguimiento/abc",
        tipo_servicio="Mudanza",
        traslado=TRASLADO,
        resultado=resultado,
    )


def test_html_con_los_datos_de_la_cotizacion():
    html = pdf.construir_html(_datos())

    for texto in (
        "Folio 000042",
        "Caso CASO-000007",
        "10/12/2026 18:30",
        "Calle Uno 10 · piso 2 sin elevador",
        "Sofá 3 plazas",
        "(ropa)",
        "210 × 90 × 85",
        "2.41 m³ (2.77 m³ con margen)",
        "135 kg (máximo 178.5 kg)",
        "Camioneta 1.5 t",
        "$2,200.00 – $2,850.00 USD",
        "Catálogo / Usuario",
        "http://localhost:8000/api/seguimiento/abc",
        "Estimación preliminar basada en la información proporcionada y las referencias del catálogo",  # AI-010.B (antes: «no garantiza que todo quepa»)
    ):
        assert texto in html, texto


def test_ai010b_el_aviso_del_pdf_depende_de_quien_fijo_el_precio():
    auto = pdf.construir_html(_datos())
    manual = pdf.construir_html(pdf.DatosPDF(**{**_datos().__dict__, "precio_manual": True}))

    assert "Estimación preliminar basada en la información proporcionada y las referencias del catálogo. El precio final está sujeto a confirmación del servicio." in auto
    assert "Precio definido por el negocio después de revisar la solicitud." not in auto
    assert "Precio definido por el negocio después de revisar la solicitud." in manual
    assert "Estimación preliminar" not in manual and "sujeto a confirmación" not in manual  # un precio fijado por el negocio no se presenta como estimación
    assert "Precio estimado" in auto and "Precio estimado" not in manual  # el cuadro del precio ya distinguía ambos casos


def test_peso_desconocido_no_se_inventa_en_el_pdf():
    caja_cerrada = ObjetoInventario(
        nombre="Caja cerrada", medidas_cm=(50, 40, 40), origen_medidas="catalogo", requiere_revision=True
    )
    datos = _datos([caja_cerrada])
    sin_peso = pdf.DatosPDF(
        **{**datos.__dict__, "resultado": datos.resultado.model_copy(update={"peso_estimado_kg": None})}
    )

    html = pdf.construir_html(sin_peso)

    assert "desconocido" in html
    assert "Requiere revisión" in html
    assert "No se conoce el peso de todos los objetos" in html


def test_el_texto_del_usuario_se_escapa():
    malicioso = SOFA.model_copy(update={"nombre": '<img src="http://169.254.169.254/x">'})

    html = pdf.construir_html(_datos([malicioso]))

    assert "<img" not in html
    assert "&lt;img" in html


def test_el_pdf_no_descarga_recursos_externos(monkeypatch):
    pedidas = []

    def espia(url, *args, **kwargs):
        pedidas.append(url)
        raise ValueError("bloqueado")

    monkeypatch.setattr(pdf, "_sin_recursos_externos", espia)

    contenido = pdf.html_a_pdf('<img src="http://127.0.0.1:9/secreto.png"><p>hola</p>')

    assert pedidas == ["http://127.0.0.1:9/secreto.png"]  # pasó por el bloqueo, no por la red
    assert contenido.startswith(b"%PDF")


def test_genera_un_pdf_real():
    contenido = pdf.generar(_datos())

    assert contenido.startswith(b"%PDF")
    assert len(contenido) > 5_000


# --- Caso al completar --------------------------------------------------------------


@pytest.fixture
def db(db_session):
    cargar(db_session, Path(get_settings().seeds_dir))
    return db_session


def _cotizacion(db, traslado=TRASLADO) -> str:
    return servicio.crear_cotizacion(db, SolicitudCotizacion(traslado=traslado)).cotizacion_id


def _completada(db) -> str:
    cotizacion_id = _cotizacion(db)
    servicio.confirmar_inventario(db, cotizacion_id, [SOFA, CAJAS])
    return cotizacion_id


def _casos(db) -> int:
    return db.scalar(select(func.count()).select_from(Caso))


def test_completar_registra_el_caso_con_pdf(db):
    cotizacion_id = _completada(db)

    resultado = servicio.obtener_resultado(db, cotizacion_id)
    contenido, nombre = casos.obtener_pdf(db, cotizacion_id)

    assert resultado.estado == "completed"
    assert resultado.caso_id.startswith("CASO-")
    assert resultado.pdf_url == f"/api/cotizaciones/{cotizacion_id}/pdf"
    assert resultado.seguimiento_url.startswith("/api/seguimiento/")
    assert contenido.startswith(b"%PDF")
    assert nombre == f"cotizacion-{servicio.cargar(db, cotizacion_id).folio}.pdf"


def test_registrar_el_caso_es_idempotente(db):
    cotizacion_id = _completada(db)
    antes = _casos(db)

    primero = casos.registrar_caso(db, cotizacion_id)
    segundo = casos.registrar_caso(db, cotizacion_id)

    assert primero.caso_id == segundo.caso_id == servicio.obtener_resultado(db, cotizacion_id).caso_id
    assert primero.seguimiento_url == segundo.seguimiento_url
    assert _casos(db) == antes


def test_sin_completar_no_hay_caso_ni_pdf(db):
    cotizacion_id = _cotizacion(db, TRASLADO.model_copy(update={"distancia_km": None}))
    servicio.confirmar_inventario(db, cotizacion_id, [SOFA])  # queda en manual_review

    resultado = servicio.obtener_resultado(db, cotizacion_id)
    with pytest.raises(AppError) as registrar:
        casos.registrar_caso(db, cotizacion_id)
    with pytest.raises(AppError) as descargar:
        casos.obtener_pdf(db, cotizacion_id)
    with pytest.raises(AppError) as regenerar:
        casos.generar_pdf(db, cotizacion_id)

    assert resultado.caso_id is None and resultado.pdf_url is None and resultado.seguimiento_url is None
    assert _codigo(registrar) == (409, "estado_incompatible")
    assert _codigo(descargar) == (404, "pdf_no_disponible")
    assert _codigo(regenerar) == (409, "caso_no_registrado")


def test_si_el_pdf_falla_el_caso_queda_y_se_puede_reintentar(db, monkeypatch, caplog):
    def falla(datos):
        raise RuntimeError("sin fuentes")

    monkeypatch.setattr(casos.documento, "generar", falla)
    cotizacion_id = _completada(db)
    sin_pdf = servicio.obtener_resultado(db, cotizacion_id)
    with pytest.raises(AppError) as descargar:
        casos.obtener_pdf(db, cotizacion_id)

    monkeypatch.undo()
    reintento = casos.registrar_caso(db, cotizacion_id)

    assert sin_pdf.estado == "completed"
    assert sin_pdf.caso_id is not None
    assert sin_pdf.pdf_url is None  # nunca se anuncia un PDF que no existe
    assert _codigo(descargar) == (404, "pdf_no_disponible")
    assert "No se pudo generar el PDF del caso" in caplog.text
    assert reintento.caso_id == sin_pdf.caso_id
    assert reintento.pdf_url is not None
    assert casos.obtener_pdf(db, cotizacion_id)[0].startswith(b"%PDF")


def test_regenerar_el_pdf(db):
    cotizacion_id = _completada(db)

    assert casos.generar_pdf(db, cotizacion_id).startswith(b"%PDF")


# --- Seguimiento y panel ------------------------------------------------------------


def _token(db, cotizacion_id) -> str:
    return servicio.obtener_resultado(db, cotizacion_id).seguimiento_url.rsplit("/", 1)[1]


def test_seguimiento_publico(db):
    cotizacion_id = _completada(db)

    seguimiento = casos.consultar_seguimiento(db, _token(db, cotizacion_id))

    assert seguimiento.estado == "registrado"
    assert [e.estado for e in seguimiento.historial] == ["registrado"]
    assert seguimiento.vehiculo == "Camioneta de caja 10 pies (1.3 t)"
    assert seguimiento.precio.moneda == "USD"


def test_seguimiento_con_token_invalido(db):
    with pytest.raises(AppError) as error:
        casos.consultar_seguimiento(db, "x" * 43)

    assert _codigo(error) == (404, "seguimiento_no_encontrado")


def test_el_panel_avanza_el_caso_y_las_notas_quedan_internas(db):
    cotizacion_id = _completada(db)
    caso_id = servicio.obtener_resultado(db, cotizacion_id).caso_id

    panel = casos.cambiar_estado(db, caso_id, CambioEstadoCaso(estado="contactado", nota="Llamar a las 5"))
    publico = casos.consultar_seguimiento(db, _token(db, cotizacion_id))

    assert panel.estado == "contactado"
    assert [(e.estado, e.nota) for e in panel.historial] == [("registrado", None), ("contactado", "Llamar a las 5")]
    assert [e.estado for e in publico.historial] == ["registrado", "contactado"]
    assert "nota" not in publico.model_dump_json()


def test_un_caso_cerrado_no_cambia(db):
    caso_id = servicio.obtener_resultado(db, _completada(db)).caso_id
    casos.cambiar_estado(db, caso_id, CambioEstadoCaso(estado="cancelado", nota="El cliente desistió"))

    with pytest.raises(AppError) as error:
        casos.cambiar_estado(db, caso_id, CambioEstadoCaso(estado="programado"))

    assert _codigo(error) == (409, "caso_cerrado")


def test_mismo_estado_sin_nota_no_agrega_historial(db):
    caso_id = servicio.obtener_resultado(db, _completada(db)).caso_id

    panel = casos.cambiar_estado(db, caso_id, CambioEstadoCaso(estado="registrado"))

    assert len(panel.historial) == 1


# --- HTTP ---------------------------------------------------------------------------


@pytest.fixture
def panel_token(client) -> str:
    token = "token-de-prueba"
    app.dependency_overrides[get_settings] = lambda: Settings(panel_token=token)
    return token


def test_descargar_el_pdf_por_http(client, db):
    cotizacion_id = _completada(db)

    respuesta = client.get(f"/api/cotizaciones/{cotizacion_id}/pdf")

    assert respuesta.status_code == 200
    assert respuesta.headers["content-type"] == "application/pdf"
    assert respuesta.headers["cache-control"] == "no-store"
    assert 'filename="cotizacion-' in respuesta.headers["content-disposition"]
    assert respuesta.content.startswith(b"%PDF")


def test_pdf_antes_de_completar_por_http(client, db):
    respuesta = client.get(f"/api/cotizaciones/{_cotizacion(db)}/pdf")

    assert respuesta.status_code == 404
    assert respuesta.json()["error"]["codigo"] == "pdf_no_disponible"


def test_reintentar_el_caso_por_http(client, db):
    cotizacion_id = _completada(db)
    caso_id = servicio.obtener_resultado(db, cotizacion_id).caso_id

    respuesta = client.post(f"/api/cotizaciones/{cotizacion_id}/caso")

    assert respuesta.status_code == 200
    assert respuesta.json()["caso_id"] == caso_id


def test_seguimiento_por_http_sin_datos_sensibles(client, db):
    cotizacion_id = _completada(db)

    respuesta = client.get(servicio.obtener_resultado(db, cotizacion_id).seguimiento_url)

    assert respuesta.status_code == 200
    assert respuesta.headers["cache-control"] == "no-store"
    assert cotizacion_id not in respuesta.text
    assert "Calle Uno" not in respuesta.text
    # AI-010.B (tarifas experimentales): camioneta 60 (incluye 15 km y 1 ayudante) + 5 km × 1.25 + 1 ayudante adicional × 20 (el sofá es de dos personas)
    # + 2 pisos × 5 = 96.25; rango −10 % / +15 % redondeado a 10: 80–120. (Antes, con las tarifas de ejemplo, 370–480.)
    assert respuesta.json()["precio"] == {"min": 80.0, "max": 120.0, "moneda": "USD"}


def test_panel_de_casos_por_http(client, db, panel_token):
    cotizacion_id = _completada(db)
    caso_id = servicio.obtener_resultado(db, cotizacion_id).caso_id
    cabecera = {"X-Panel-Token": panel_token}

    listado = client.get("/api/casos", headers=cabecera)
    cambio = client.patch(
        f"/api/casos/{caso_id}/estado", headers=cabecera, json={"estado": "programado", "nota": "Sábado 9:00"}
    )
    filtrado = client.get("/api/casos", params={"estado": "programado"}, headers=cabecera)

    assert listado.status_code == 200
    assert caso_id in [c["caso_id"] for c in listado.json()]
    assert cambio.status_code == 200
    ultimo = cambio.json()["historial"][-1]
    assert (ultimo["estado"], ultimo["nota"]) == ("programado", "Sábado 9:00")
    assert [c["caso_id"] for c in filtrado.json()] == [caso_id]


def test_panel_de_casos_pide_token(client, db, panel_token):
    caso_id = servicio.obtener_resultado(db, _completada(db)).caso_id

    sin_token = client.get("/api/casos")
    cambio_sin_token = client.patch(f"/api/casos/{caso_id}/estado", json={"estado": "cancelado"})

    assert sin_token.status_code == 401
    assert cambio_sin_token.status_code == 401
    assert casos.detalle_caso(db, caso_id).estado == "registrado"


def test_panel_valida_caso_y_estado(client, db, panel_token):
    cabecera = {"X-Panel-Token": panel_token}

    assert client.get("/api/casos/COT-123", headers=cabecera).status_code == 422
    assert client.get("/api/casos/CASO-999999", headers=cabecera).json()["error"]["codigo"] == "caso_no_encontrado"
    assert (
        client.patch("/api/casos/CASO-000001/estado", headers=cabecera, json={"estado": "volando"}).status_code
        == 422
    )
