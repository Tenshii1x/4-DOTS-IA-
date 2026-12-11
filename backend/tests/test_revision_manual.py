"""El negocio resuelve una cotización en manual_review desde el panel."""

from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import delete, func, select

from app.config import Settings, get_settings
from app.errors import AppError
from app.main import app
from app.models import Accion, Caso, Cotizacion, Tarifa, Vehiculo
from app.schemas.contrato import AccionRequerida, ObjetoInventario, SolicitudCotizacion, Traslado
from app.schemas.cotizacion import ResolucionRevision
from app.seed import cargar
from app.services import casos, pdf
from app.services import cotizaciones as servicio


def _objeto(nombre, medidas, peso=None, cantidad=1) -> ObjetoInventario:
    return ObjetoInventario(
        nombre=nombre,
        cantidad=cantidad,
        medidas_cm=medidas,
        origen_medidas="usuario" if medidas else "desconocido",
        peso_unitario_kg=peso,
        origen_peso="usuario" if peso else "desconocido",
    )


SOFA = _objeto("Sofá", (210, 90, 85), {"estimado": 45, "max": 58.5})
PIANO = _objeto("Piano de cola", (800, 300, 300), {"estimado": 400, "max": 500})  # no cabe en nada
TRASLADO = {"origen": "A", "destino": "B", "distancia_km": 20, "piso_origen": 2}
PRECIO_MANUAL = {"vehiculo_id": "rabon", "ayudantes": 4, "precio_min": 9500, "precio_max": 11000}


@pytest.fixture
def db(db_session):
    cargar(db_session, Path(get_settings().seeds_dir))
    return db_session


@pytest.fixture
def panel_token(client) -> str:
    token = "token-de-prueba"
    app.dependency_overrides[get_settings] = lambda: Settings(panel_token=token)
    return token


def _cotizacion(db, **traslado) -> str:
    datos = Traslado(**{**TRASLADO, **traslado})
    return servicio.crear_cotizacion(db, SolicitudCotizacion(traslado=datos)).cotizacion_id


def _en_revision(db, inventario=(SOFA,), **traslado) -> str:
    cotizacion_id = _cotizacion(db, **traslado)
    assert servicio.confirmar_inventario(db, cotizacion_id, list(inventario)).estado == "manual_review"
    return cotizacion_id


def _resolucion(**datos) -> ResolucionRevision:
    return ResolucionRevision.model_validate({"nota": "Revisado por operaciones", **datos})


def _codigo(error: pytest.ExceptionInfo[AppError]) -> tuple[int, str]:
    return error.value.status_code, error.value.codigo


def _fila(db, cotizacion_id) -> Cotizacion:
    return db.scalar(select(Cotizacion).where(Cotizacion.codigo == cotizacion_id))


# --- recalcular -------------------------------------------------------------------


def test_recalcular_con_la_distancia_corregida_completa_con_caso_y_pdf(db):
    cotizacion_id = _en_revision(db, distancia_km=None)

    resuelta = servicio.resolver_revision(
        db, cotizacion_id, _resolucion(decision="recalcular", traslado={**TRASLADO, "distancia_km": 15})
    )

    resultado = resuelta.resultado
    assert resuelta.motivo_previo == "Falta la distancia del traslado"
    assert resultado.estado == "completed" and resultado.motivo is None
    assert resultado.precio is not None and resultado.caso_id.startswith("CASO-")
    assert resultado.pdf_url == f"/api/cotizaciones/{cotizacion_id}/pdf"
    guardado = _fila(db, cotizacion_id)
    assert guardado.traslado["distancia_km"] == 15
    assert guardado.confirmado_version == guardado.version
    assert guardado.resultado["revision"]["decision"] == "recalcular"
    assert "nota" not in guardado.resultado["revision"]  # la nota vive solo en el historial
    [registro] = servicio.listar_revisiones(db, cotizacion_id)
    assert (registro.decision, registro.nota, registro.estado_resultante, registro.version) == (
        "recalcular",
        "Revisado por operaciones",
        "completed",
        guardado.version,
    )
    assert registro.motivo_previo == "Falta la distancia del traslado"


def test_recalcular_sin_corregir_lo_que_falta_sigue_en_revision(db):
    cotizacion_id = _en_revision(db, distancia_km=None)
    version = _fila(db, cotizacion_id).version

    resuelta = servicio.resolver_revision(db, cotizacion_id, _resolucion(decision="recalcular"))

    assert resuelta.resultado.estado == "manual_review"
    assert resuelta.resultado.motivo == "Falta la distancia del traslado"
    assert resuelta.resultado.caso_id is None
    assert _fila(db, cotizacion_id).version == version  # sin cambios no sube la versión


def test_recalcular_resuelve_grupos_y_preguntas_pendientes(db):
    cotizacion_id = _cotizacion(db)
    for _ in range(servicio.MAX_REINTENTOS_TECNICOS):  # sala-01 queda en manual_review
        servicio.registrar_intento(db, cotizacion_id, "sala-01")
        servicio.anular_intento_por_fallo(db, cotizacion_id, "sala-01")
    pregunta = AccionRequerida(
        id="x",
        grupo_id="cocina-01",
        tipo="confirmar_contenido",
        pregunta="¿Qué hay en la caja?",
        metodos_permitidos=["descripcion"],
    )
    servicio.guardar_estado(db, cotizacion_id, "awaiting_information", [], [pregunta], grupo_id="cocina-01")
    assert servicio.confirmar_inventario(db, cotizacion_id, [SOFA]).estado == "manual_review"

    resuelta = servicio.resolver_revision(
        db, cotizacion_id, _resolucion(decision="recalcular", inventario=[SOFA.model_dump(mode="json")])
    )

    estado = servicio.recuperar_estado(db, cotizacion_id)
    assert resuelta.resultado.estado == "completed"
    assert estado.acciones_pendientes == []
    assert {(g.grupo_id, g.estado) for g in estado.grupos} == {
        ("sala-01", "awaiting_confirmation"),
        ("cocina-01", "awaiting_confirmation"),
    }
    accion = db.scalar(select(Accion).where(Accion.grupo_id == "cocina-01"))
    assert accion.respuesta == {"resuelta_por": "revision_manual"}


# --- precio manual ----------------------------------------------------------------


def test_precio_manual_cuando_nada_cabe(db):
    cotizacion_id = _en_revision(db, inventario=(SOFA, PIANO))

    resuelta = servicio.resolver_revision(
        db, cotizacion_id, _resolucion(decision="precio_manual", precio_manual=PRECIO_MANUAL)
    )

    resultado = resuelta.resultado
    assert "Piano de cola" in resuelta.motivo_previo
    assert resultado.estado == "completed"
    assert (resultado.vehiculo.id, resultado.ayudantes) == ("rabon", 4)
    assert (resultado.precio.min, resultado.precio.max, resultado.precio.moneda) == (
        Decimal("9500"),
        Decimal("11000"),
        "MXN",  # la moneda de la tarifa del servicio
    )
    assert resultado.volumen_m3 is not None  # volumen y peso siguen siendo los de las reglas
    assert resultado.caso_id.startswith("CASO-") and resultado.pdf_url is not None
    guardado = _fila(db, cotizacion_id).resultado
    assert guardado["desglose"] == {} and guardado["motivos"] == []
    assert guardado["revision"]["decision"] == "precio_manual"
    assert (guardado["precio"]["min"], guardado["precio"]["max"]) == ("9500.00", "11000.00")


def test_precio_manual_sin_inventario_da_422(db):
    cotizacion_id = _en_revision(db, inventario=())

    with pytest.raises(AppError) as error:
        servicio.resolver_revision(
            db, cotizacion_id, _resolucion(decision="precio_manual", precio_manual=PRECIO_MANUAL)
        )
    resuelta = servicio.resolver_revision(  # con el inventario corregido sí
        db,
        cotizacion_id,
        _resolucion(
            decision="precio_manual", inventario=[PIANO.model_dump(mode="json")], precio_manual=PRECIO_MANUAL
        ),
    )

    assert _codigo(error) == (422, "inventario_vacio")
    assert resuelta.resultado.estado == "completed"


def test_el_historial_no_se_pierde_si_p1_vuelve_a_calcular(db):
    cotizacion_id = _en_revision(db, distancia_km=None)
    servicio.resolver_revision(db, cotizacion_id, _resolucion(decision="recalcular", nota="Primera"))
    servicio.confirmar_inventario(db, cotizacion_id, [SOFA])  # P1 reescribe el resultado
    servicio.resolver_revision(
        db, cotizacion_id, _resolucion(decision="recalcular", nota="Segunda", traslado=TRASLADO)
    )

    historial = servicio.listar_revisiones(db, cotizacion_id)

    assert [(r.nota, r.estado_resultante) for r in historial] == [
        ("Primera", "manual_review"),
        ("Segunda", "completed"),
    ]


def test_el_pdf_dice_que_el_precio_lo_fijo_el_negocio(db):
    manual = _en_revision(db, inventario=(SOFA, PIANO))
    servicio.resolver_revision(db, manual, _resolucion(decision="precio_manual", precio_manual=PRECIO_MANUAL))
    por_reglas = _en_revision(db, distancia_km=None)
    servicio.resolver_revision(db, por_reglas, _resolucion(decision="recalcular", traslado=TRASLADO))

    def html(cotizacion_id):
        caso = _fila(db, cotizacion_id).caso
        return pdf.construir_html(casos._datos_pdf(caso))

    assert "Precio definido por el negocio" in html(manual)
    assert "Precio definido por el negocio" not in html(por_reglas)
    assert "Revisado por operaciones" not in html(manual)  # la nota es interna


def test_precio_manual_con_otra_moneda(db):
    cotizacion_id = _en_revision(db, inventario=(PIANO,))

    resuelta = servicio.resolver_revision(
        db,
        cotizacion_id,
        _resolucion(decision="precio_manual", precio_manual={**PRECIO_MANUAL, "moneda": "USD"}),
    )

    assert resuelta.resultado.precio.moneda == "USD"


def test_sin_tarifa_el_precio_manual_pide_la_moneda(db):
    cotizacion_id = _en_revision(db, inventario=(PIANO,))
    tipo_id = _fila(db, cotizacion_id).tipo_servicio_id
    db.execute(delete(Tarifa).where(Tarifa.tipo_servicio_id == tipo_id))

    with pytest.raises(AppError) as error:
        servicio.resolver_revision(
            db, cotizacion_id, _resolucion(decision="precio_manual", precio_manual=PRECIO_MANUAL)
        )

    assert _codigo(error) == (422, "moneda_requerida")


@pytest.mark.parametrize("vehiculo_id", ["no-existe", "inactivo"])
def test_vehiculo_invalido_da_422_sin_tocar_la_cotizacion(db, vehiculo_id):
    cotizacion_id = _en_revision(db, inventario=(PIANO,))
    if vehiculo_id == "inactivo":
        db.scalar(select(Vehiculo).where(Vehiculo.codigo == "rabon")).activo = False
        vehiculo_id = "rabon"
    antes = servicio.recuperar_estado(db, cotizacion_id)

    with pytest.raises(AppError) as error:
        servicio.resolver_revision(
            db,
            cotizacion_id,
            _resolucion(
                decision="precio_manual",
                inventario=[SOFA.model_dump(mode="json")],
                precio_manual={**PRECIO_MANUAL, "vehiculo_id": vehiculo_id},
            ),
        )

    despues = servicio.recuperar_estado(db, cotizacion_id)
    assert _codigo(error) == (422, "vehiculo_invalido")
    assert (despues.estado, despues.version, len(despues.inventario)) == (
        antes.estado,
        antes.version,
        len(antes.inventario),
    )


# --- reglas generales -------------------------------------------------------------


def test_solo_se_resuelve_una_cotizacion_en_revision(db):
    sin_confirmar = _cotizacion(db)
    completada = _cotizacion(db)
    servicio.confirmar_inventario(db, completada, [SOFA])

    for cotizacion_id in (sin_confirmar, completada):
        with pytest.raises(AppError) as error:
            servicio.resolver_revision(db, cotizacion_id, _resolucion(decision="recalcular"))
        assert _codigo(error) == (409, "estado_incompatible")


@pytest.mark.parametrize(
    "datos",
    [
        {"decision": "precio_manual"},  # falta precio_manual
        {"decision": "recalcular", "precio_manual": PRECIO_MANUAL},  # sobra
        {"decision": "precio_manual", "precio_manual": {**PRECIO_MANUAL, "precio_min": 12000}},  # min > max
        {"decision": "precio_manual", "precio_manual": {**PRECIO_MANUAL, "precio_min": 0}},
        {"decision": "precio_manual", "precio_manual": {**PRECIO_MANUAL, "precio_min": 0.5}},  # menos de 1
        {"decision": "precio_manual", "precio_manual": {**PRECIO_MANUAL, "precio_min": 100.001}},  # 3 decimales
        {"decision": "precio_manual", "precio_manual": {**PRECIO_MANUAL, "precio_max": 10_000_000.01}},
        {"decision": "recalcular", "nota": ""},
        {"decision": "recalcular", "inventario": []},
        {"decision": "otra"},
    ],
)
def test_resoluciones_invalidas(datos):
    with pytest.raises(ValueError):
        _resolucion(**datos)


def test_el_precio_manual_se_guarda_con_dos_decimales():
    resolucion = _resolucion(
        decision="precio_manual", precio_manual={**PRECIO_MANUAL, "precio_min": "1E+3", "precio_max": 1000.5}
    )

    assert (str(resolucion.precio_manual.precio_min), str(resolucion.precio_manual.precio_max)) == (
        "1000.00",
        "1000.50",
    )


# --- HTTP -------------------------------------------------------------------------


def test_por_http_pide_el_token_del_panel(client, db, panel_token):
    cotizacion_id = _en_revision(db, distancia_km=None)
    ruta = f"/api/cotizaciones/{cotizacion_id}/revision"
    cuerpo = {"decision": "recalcular", "nota": "x"}

    sin_token = client.post(ruta, json=cuerpo)
    otro_token = client.post(ruta, json=cuerpo, headers={"X-Panel-Token": "otro"})

    assert (sin_token.status_code, otro_token.status_code) == (401, 401)
    assert _fila(db, cotizacion_id).estado == "manual_review"


def test_por_http_precio_manual(client, db, panel_token):
    cotizacion_id = _en_revision(db, inventario=(PIANO,))

    respuesta = client.post(
        f"/api/cotizaciones/{cotizacion_id}/revision",
        json={"decision": "precio_manual", "nota": "Cotizado con grúa", "precio_manual": PRECIO_MANUAL},
        headers={"X-Panel-Token": panel_token},
    )
    publico = client.get(f"/api/cotizaciones/{cotizacion_id}").json()

    cuerpo = respuesta.json()
    assert respuesta.status_code == 200
    assert (cuerpo["decision"], cuerpo["nota"]) == ("precio_manual", "Cotizado con grúa")
    assert cuerpo["resultado"]["precio"] == {"min": 9500.0, "max": 11000.0, "moneda": "MXN"}
    assert publico["estado"] == "completed"
    assert "revision" not in publico and "Cotizado con grúa" not in str(publico)  # la nota es interna
    casos_de_la_cotizacion = (
        select(func.count()).select_from(Caso).join(Cotizacion).where(Cotizacion.codigo == cotizacion_id)
    )
    assert db.scalar(casos_de_la_cotizacion) == 1


def test_por_http_historial_de_revisiones(client, db, panel_token):
    cotizacion_id = _en_revision(db, distancia_km=None)
    servicio.resolver_revision(db, cotizacion_id, _resolucion(decision="recalcular", traslado=TRASLADO))
    ruta = f"/api/cotizaciones/{cotizacion_id}/revisiones"

    respuesta = client.get(ruta, headers={"X-Panel-Token": panel_token})
    sin_token = client.get(ruta)
    inexistente = client.get("/api/cotizaciones/COT-NOEXISTE/revisiones", headers={"X-Panel-Token": panel_token})

    assert respuesta.status_code == 200
    assert [(r["decision"], r["nota"], r["estado_resultante"]) for r in respuesta.json()] == [
        ("recalcular", "Revisado por operaciones", "completed")
    ]
    assert (sin_token.status_code, inexistente.status_code) == (401, 404)


def test_por_http_cuerpo_invalido_da_422(client, db, panel_token):
    cotizacion_id = _en_revision(db, distancia_km=None)

    respuesta = client.post(
        f"/api/cotizaciones/{cotizacion_id}/revision",
        json={"decision": "precio_manual", "nota": "x"},
        headers={"X-Panel-Token": panel_token},
    )

    assert respuesta.status_code == 422
    assert respuesta.json()["error"]["codigo"] == "validacion"
