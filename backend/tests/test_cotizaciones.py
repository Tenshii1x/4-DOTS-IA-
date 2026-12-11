"""Persistencia de cotizaciones: CT-001, CT-002 y CT-004 (pausar, reanudar, tomas y confirmación)."""

import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.config import Settings, get_settings
from app.main import app
from app.errors import AppError
from app.schemas.contrato import (
    AccionRequerida,
    ObjetoInventario,
    RespuestaAccion,
    ResultadoAnalisis,
    SolicitudCotizacion,
    Traslado,
)
from app.seed import cargar
from app.services import cotizaciones as servicio

TRASLADO = {"origen": "Origen", "destino": "Destino", "distancia_km": 20, "piso_origen": 2}

SOFA = {
    "id": "obj-001",
    "grupo_id": "sala-01",
    "catalogo_id": "sofa-3-plazas",
    "nombre": "Sofá de 3 plazas",
    "categoria": "sala",
    "cantidad": 1,
    "medidas_cm": [210, 90, 85],
    "origen_medidas": "catalogo",
    "peso_unitario_kg": {"min": 31.5, "estimado": 45, "max": 58.5},
    "origen_peso": "catalogo",
}
CAJAS = {
    "id": "obj-002",
    "grupo_id": "sala-01",
    "catalogo_id": "caja-mediana",
    "nombre": "Caja mediana",
    "categoria": "cajas",
    "cantidad": 5,
    "medidas_cm": [50, 40, 40],
    "origen_medidas": "catalogo",
    "peso_unitario_kg": None,
    "origen_peso": "desconocido",
    "requiere_revision": True,
}
PREGUNTA_CAJAS = {
    "id": "act-001",
    "objeto_id": "obj-002",
    "grupo_id": "sala-01",
    "tipo": "confirmar_contenido",
    "pregunta": "¿Qué contienen las cinco cajas?",
    "metodos_permitidos": ["descripcion", "fotografia", "peso_manual", "desconocido"],
}


@pytest.fixture(autouse=True)
def catalogo_cargado(db_session):
    cargar(db_session, Path(get_settings().seeds_dir))


@pytest.fixture
def cotizacion_id(db_session) -> str:
    creada = servicio.crear_cotizacion(db_session, SolicitudCotizacion(traslado=Traslado(**TRASLADO)))
    return creada.cotizacion_id


def _analisis(cotizacion_id, objetos, acciones=(), intento=1, calidad="ok", motivo="", grupo="sala-01"):
    return ResultadoAnalisis.model_validate(
        {
            "cotizacion_id": cotizacion_id,
            "grupo_id": grupo,
            "intento": intento,
            "estado": "awaiting_information" if acciones else "awaiting_confirmation",
            "calidad": calidad,
            "motivo": motivo,
            "objetos": list(objetos),
            "acciones_requeridas": list(acciones),
        }
    )


def _primera_foto(db, cotizacion_id) -> ResultadoAnalisis:
    servicio.registrar_intento(db, cotizacion_id, "sala-01")
    return servicio.guardar_analisis(db, _analisis(cotizacion_id, [SOFA, CAJAS], [PREGUNTA_CAJAS]))


def _codigo(error: pytest.ExceptionInfo) -> tuple[int, str]:
    return error.value.status_code, error.value.codigo


# --- CT-001 ---------------------------------------------------------------------


def test_crear_cotizacion_espera_fotos(db_session, cotizacion_id):
    estado = servicio.recuperar_estado(db_session, cotizacion_id)

    assert estado.estado == "awaiting_images"
    assert estado.traslado.piso_origen == 2
    assert estado.version == 1
    assert estado.confirmada is False


def test_el_id_publico_es_aleatorio_y_no_consecutivo(db_session):
    solicitud = SolicitudCotizacion(traslado=Traslado(**TRASLADO))
    ids = [servicio.crear_cotizacion(db_session, solicitud).cotizacion_id for _ in range(5)]

    assert all(re.fullmatch(r"COT-[2-9A-HJKMNP-Z]{26}", i) for i in ids)
    assert len(set(ids)) == 5
    assert not any(re.fullmatch(r"COT-\d+", i) for i in ids)


def test_crear_con_tipo_de_servicio_inexistente_da_404(db_session):
    with pytest.raises(AppError) as error:
        servicio.crear_cotizacion(
            db_session, SolicitudCotizacion(tipo_servicio="cohetes", traslado=Traslado(**TRASLADO))
        )

    assert _codigo(error) == (404, "tipo_servicio_no_encontrado")


# --- Tomas por grupo --------------------------------------------------------------


def test_maximo_dos_fotos_por_grupo(db_session, cotizacion_id):
    assert servicio.registrar_intento(db_session, cotizacion_id, "sala-01") == 1
    assert servicio.registrar_intento(db_session, cotizacion_id, "sala-01") == 2
    assert servicio.registrar_intento(db_session, cotizacion_id, "cocina-01") == 1

    with pytest.raises(AppError) as error:
        servicio.registrar_intento(db_session, cotizacion_id, "sala-01")

    assert _codigo(error) == (409, "intentos_agotados")
    assert servicio.recuperar_estado(db_session, cotizacion_id).estado == "analyzing"


def test_fallo_tecnico_no_cuenta_como_toma(db_session, cotizacion_id):
    servicio.registrar_intento(db_session, cotizacion_id, "sala-01")
    servicio.anular_intento_por_fallo(db_session, cotizacion_id, "sala-01")

    estado = servicio.recuperar_estado(db_session, cotizacion_id)
    assert estado.estado == "failed"
    assert estado.grupos[0].intentos_usuario == 0
    assert estado.grupos[0].intentos_restantes == 2
    assert estado.grupos[0].reintentos_tecnicos == 1
    assert servicio.registrar_intento(db_session, cotizacion_id, "sala-01") == 1


def test_demasiados_fallos_tecnicos_da_429(db_session, cotizacion_id):
    for _ in range(servicio.MAX_REINTENTOS_TECNICOS):
        servicio.registrar_intento(db_session, cotizacion_id, "sala-01")
        servicio.anular_intento_por_fallo(db_session, cotizacion_id, "sala-01")

    with pytest.raises(AppError) as error:
        servicio.registrar_intento(db_session, cotizacion_id, "sala-01")

    assert _codigo(error) == (429, "reintentos_agotados")


# --- CT-002: guardar el análisis -------------------------------------------------


def test_guardar_analisis_asigna_ids_del_servidor_y_traduce_la_accion(db_session, cotizacion_id):
    servicio.registrar_intento(db_session, cotizacion_id, "cocina-01")
    servicio.guardar_analisis(
        db_session, _analisis(cotizacion_id, [{**SOFA, "grupo_id": "cocina-01"}], grupo="cocina-01")
    )

    guardado = _primera_foto(db_session, cotizacion_id)

    # obj-001 ya era de cocina-01: los objetos de sala-01 reciben IDs nuevos y no lo pisan.
    assert [o.id for o in guardado.objetos] == ["obj-002", "obj-003"]
    assert guardado.acciones_requeridas[0].objeto_id == "obj-003"
    assert guardado.intento == 1
    estado = servicio.recuperar_estado(db_session, cotizacion_id)
    assert estado.estado == "awaiting_information"
    assert len(estado.inventario) == 3
    assert [a.id for a in estado.acciones_pendientes] == ["act-001"]


def test_segunda_foto_actualiza_el_grupo_sin_sumar_repetidos(db_session, cotizacion_id):
    primera = _primera_foto(db_session, cotizacion_id)
    sofa = primera.objetos[0].model_dump()

    servicio.registrar_intento(db_session, cotizacion_id, "sala-01")
    segunda = servicio.guardar_analisis(db_session, _analisis(cotizacion_id, [sofa], intento=2))

    assert [o.id for o in segunda.objetos] == [sofa["id"]]
    assert segunda.intento == 2
    estado = servicio.recuperar_estado(db_session, cotizacion_id)
    assert len(estado.inventario) == 1
    assert estado.acciones_pendientes == []  # la pregunta de las cajas ya no aplica


def test_segunda_foto_insuficiente_pasa_a_revision_manual(db_session, cotizacion_id):
    _primera_foto(db_session, cotizacion_id)
    servicio.registrar_intento(db_session, cotizacion_id, "sala-01")

    guardado = servicio.guardar_analisis(
        db_session,
        _analisis(cotizacion_id, [SOFA], intento=2, calidad="repetir", motivo="La foto salió borrosa"),
    )

    assert guardado.estado == "manual_review"
    assert guardado.motivo == "La foto salió borrosa"
    assert servicio.recuperar_estado(db_session, cotizacion_id).estado == "manual_review"


def test_accion_que_apunta_a_un_objeto_inexistente_da_422(db_session, cotizacion_id):
    accion = {**PREGUNTA_CAJAS, "objeto_id": "obj-999"}

    with pytest.raises(AppError) as error:
        servicio.guardar_estado(
            db_session,
            cotizacion_id,
            "awaiting_information",
            [ObjetoInventario(**SOFA)],
            [AccionRequerida(**accion)],
            grupo_id="sala-01",
        )

    assert _codigo(error) == (422, "accion_invalida")


def test_el_agente_no_puede_marcar_completed(db_session, cotizacion_id):
    with pytest.raises(AppError) as error:
        servicio.guardar_estado(db_session, cotizacion_id, "completed")

    assert _codigo(error) == (409, "estado_incompatible")


def test_pausar_y_reanudar(db_session, cotizacion_id):
    _primera_foto(db_session, cotizacion_id)
    db_session.expunge_all()  # como si fuera otra petición, horas después

    estado = servicio.recuperar_estado(db_session, cotizacion_id)

    assert [o.nombre for o in estado.inventario] == ["Sofá de 3 plazas", "Caja mediana"]
    assert estado.inventario[1].peso_unitario_kg is None
    assert estado.acciones_pendientes[0].pregunta == "¿Qué contienen las cinco cajas?"
    assert estado.grupos[0].intentos_restantes == 1


# --- CT-004: responder ------------------------------------------------------------


def test_responder_con_peso_manual_lo_aplica_al_objeto(db_session, cotizacion_id):
    accion = _primera_foto(db_session, cotizacion_id).acciones_requeridas[0]

    servicio.registrar_respuesta(
        db_session,
        cotizacion_id,
        RespuestaAccion(accion_id=accion.id, metodo="peso_manual", peso_unitario_kg=12),
    )

    estado = servicio.recuperar_estado(db_session, cotizacion_id)
    cajas = estado.inventario[1]
    assert cajas.peso_unitario_kg.estimado == 12
    assert cajas.origen_peso == "usuario"
    assert cajas.requiere_revision is False
    assert estado.acciones_pendientes == []
    assert estado.estado == "awaiting_confirmation"


def test_responder_dos_veces_da_409(db_session, cotizacion_id):
    accion = _primera_foto(db_session, cotizacion_id).acciones_requeridas[0]
    respuesta = RespuestaAccion(accion_id=accion.id, metodo="desconocido")
    servicio.registrar_respuesta(db_session, cotizacion_id, respuesta)

    with pytest.raises(AppError) as error:
        servicio.registrar_respuesta(db_session, cotizacion_id, respuesta)

    assert _codigo(error) == (409, "accion_resuelta")


def test_responder_con_metodo_no_permitido_da_422(db_session, cotizacion_id):
    _primera_foto(db_session, cotizacion_id)
    solo_descripcion = {**PREGUNTA_CAJAS, "objeto_id": None, "metodos_permitidos": ["descripcion"]}
    servicio.guardar_estado(
        db_session,
        cotizacion_id,
        "awaiting_information",
        acciones=[AccionRequerida(**solo_descripcion)],
        grupo_id="sala-01",
    )
    accion_id = servicio.recuperar_estado(db_session, cotizacion_id).acciones_pendientes[0].id

    with pytest.raises(AppError) as error:
        servicio.registrar_respuesta(
            db_session, cotizacion_id, RespuestaAccion(accion_id=accion_id, metodo="desconocido")
        )

    assert _codigo(error) == (422, "metodo_no_permitido")


def test_responder_accion_inexistente_da_404(db_session, cotizacion_id):
    with pytest.raises(AppError) as error:
        servicio.registrar_respuesta(
            db_session, cotizacion_id, RespuestaAccion(accion_id="act-999", metodo="desconocido")
        )

    assert _codigo(error) == (404, "accion_no_encontrada")


@pytest.mark.parametrize(
    "datos",
    [
        {"accion_id": "act-001", "metodo": "fotografia"},
        {"accion_id": "act-001", "metodo": "descripcion"},
        {"accion_id": "act-001", "metodo": "peso_manual"},
    ],
)
def test_respuesta_incompleta_no_valida(datos):
    with pytest.raises(ValidationError):
        RespuestaAccion.model_validate(datos)


# --- CT-004: confirmar ------------------------------------------------------------


def test_confirmar_con_preguntas_pendientes_pasa_a_revision_manual(db_session, cotizacion_id):
    primera = _primera_foto(db_session, cotizacion_id)

    estado = servicio.confirmar_inventario(db_session, cotizacion_id, primera.objetos)

    assert estado.estado == "manual_review"
    assert "¿Qué contienen las cinco cajas?" in estado.motivo
    assert estado.confirmada is True


def test_confirmar_con_el_inventario_corregido_queda_cotizada(db_session, cotizacion_id):
    sofa, cajas = _primera_foto(db_session, cotizacion_id).objetos
    cajas_corregidas = ObjetoInventario.model_validate(
        {
            **cajas.model_dump(),
            "cantidad": 3,
            "contenido": "ropa",
            "peso_unitario_kg": {"estimado": 9},
            "origen_peso": "usuario",
            "requiere_revision": False,
        }
    )
    lampara = ObjetoInventario(
        nombre="Lámpara de pie",
        medidas_cm=(40, 40, 160),
        origen_medidas="usuario",
        peso_unitario_kg={"estimado": 8},
        origen_peso="usuario",
    )

    estado = servicio.confirmar_inventario(db_session, cotizacion_id, [sofa, cajas_corregidas, lampara])

    assert estado.estado == "completed"
    assert estado.confirmada is True
    assert estado.acciones_pendientes == []
    assert [o.id for o in estado.inventario] == [sofa.id, cajas.id, "obj-003"]
    assert estado.inventario[1].cantidad == 3
    assert estado.version == 3  # crear = 1, primera foto = 2, confirmar con cambios = 3


def test_borrar_una_linea_resuelve_su_pregunta(db_session, cotizacion_id):
    sofa = _primera_foto(db_session, cotizacion_id).objetos[0]

    estado = servicio.confirmar_inventario(db_session, cotizacion_id, [sofa])

    assert estado.estado == "completed"
    assert [o.id for o in estado.inventario] == [sofa.id]


def _foto_con_duda_de_cantidad(db, cotizacion_id) -> ResultadoAnalisis:
    """Segunda vista de la sala: ¿el sofá es otro o el mismo de antes?"""
    sofas = {**SOFA, "cantidad": 2, "requiere_revision": True}
    duda = {
        "id": "act-001",
        "objeto_id": "obj-001",
        "grupo_id": "sala-01",
        "tipo": "confirmar_cantidad",
        "pregunta": "¿Son dos sofás o es el mismo visto de otro ángulo?",
        "metodos_permitidos": ["descripcion", "desconocido"],
    }
    servicio.registrar_intento(db, cotizacion_id, "sala-01")
    return servicio.guardar_analisis(db, _analisis(cotizacion_id, [sofas], [duda]))


def test_confirmar_cantidad_se_resuelve_al_corregir_la_linea(db_session, cotizacion_id):
    sofas = _foto_con_duda_de_cantidad(db_session, cotizacion_id).objetos[0]
    corregido = sofas.model_copy(update={"cantidad": 1, "requiere_revision": False})

    estado = servicio.confirmar_inventario(db_session, cotizacion_id, [corregido])

    assert estado.acciones_pendientes == []
    assert estado.estado == "completed"
    assert estado.inventario[0].cantidad == 1


def test_confirmar_cantidad_sin_revisar_queda_en_revision_manual(db_session, cotizacion_id):
    sofas = _foto_con_duda_de_cantidad(db_session, cotizacion_id).objetos[0]

    estado = servicio.confirmar_inventario(db_session, cotizacion_id, [sofas])

    assert estado.estado == "manual_review"
    assert "¿Son dos sofás" in estado.motivo


def test_cambiar_el_traslado_invalida_la_confirmacion(db_session, cotizacion_id):
    primera = _primera_foto(db_session, cotizacion_id)
    confirmado = servicio.confirmar_inventario(db_session, cotizacion_id, primera.objetos)

    cambiado = servicio.actualizar_traslado(
        db_session, cotizacion_id, Traslado(**{**TRASLADO, "distancia_km": 35})
    )

    assert confirmado.confirmada is True
    assert cambiado.confirmada is False
    assert cambiado.version == confirmado.version + 1
    assert cambiado.traslado.distancia_km == 35


def test_mismo_traslado_no_sube_la_version(db_session, cotizacion_id):
    estado = servicio.actualizar_traslado(db_session, cotizacion_id, Traslado(**TRASLADO))

    assert estado.version == 1


def test_cotizacion_completada_no_acepta_cambios(db_session, cotizacion_id):
    sofa = _primera_foto(db_session, cotizacion_id).objetos[0]
    servicio.confirmar_inventario(db_session, cotizacion_id, [sofa])

    with pytest.raises(AppError) as error:
        servicio.registrar_intento(db_session, cotizacion_id, "cocina-01")

    assert _codigo(error) == (409, "estado_incompatible")


# --- HTTP -------------------------------------------------------------------------


def test_crear_por_http(client):
    respuesta = client.post("/api/cotizaciones", json={"tipo_servicio": "mudanza", "traslado": TRASLADO})

    assert respuesta.status_code == 201
    assert respuesta.json()["estado"] == "awaiting_images"


def test_crear_por_http_no_acepta_empresa_del_cliente(client):
    respuesta = client.post("/api/cotizaciones", json={"traslado": TRASLADO, "empresa_id": "otra"})

    assert respuesta.status_code == 422
    assert respuesta.json()["error"]["codigo"] == "validacion"


@pytest.fixture
def panel_token(client) -> str:
    """Configura un PANEL_TOKEN de prueba (client limpia los overrides al terminar)."""
    token = "token-de-prueba"
    app.dependency_overrides[get_settings] = lambda: Settings(panel_token=token)
    return token


def test_estado_resultado_y_listado_por_http(client, db_session, cotizacion_id, panel_token):
    _primera_foto(db_session, cotizacion_id)

    estado = client.get(f"/api/cotizaciones/{cotizacion_id}/estado").json()
    resultado = client.get(f"/api/cotizaciones/{cotizacion_id}").json()
    listado = client.get(
        "/api/cotizaciones",
        params={"estado": "awaiting_information"},
        headers={"X-Panel-Token": panel_token},
    ).json()

    assert estado["acciones_pendientes"][0]["id"] == "act-001"
    assert resultado["estado"] == "awaiting_information"
    assert resultado["precio"] is None
    assert len(resultado["inventario"]) == 2
    fila = next(f for f in listado if f["cotizacion_id"] == cotizacion_id)
    assert fila["objetos"] == 2
    assert fila["acciones_pendientes"] == 1


@pytest.mark.parametrize("encabezados", [{}, {"X-Panel-Token": "otro"}, {"X-Panel-Token": ""}])
def test_panel_sin_token_valido_da_401(client, panel_token, encabezados):
    respuesta = client.get("/api/cotizaciones", headers=encabezados)

    assert respuesta.status_code == 401
    assert respuesta.json()["error"]["codigo"] == "no_autorizado"


def test_panel_sin_configurar_queda_cerrado(client):
    app.dependency_overrides[get_settings] = lambda: Settings(panel_token="")

    respuesta = client.get("/api/cotizaciones", headers={"X-Panel-Token": ""})

    assert respuesta.status_code == 503
    assert respuesta.json()["error"]["codigo"] == "panel_no_configurado"


def test_actualizar_traslado_por_http(client, cotizacion_id):
    respuesta = client.put(
        f"/api/cotizaciones/{cotizacion_id}/traslado", json={**TRASLADO, "distancia_km": None}
    )

    assert respuesta.status_code == 200
    assert respuesta.json()["traslado"]["distancia_km"] is None
    assert respuesta.json()["version"] == 2


def test_cotizacion_inexistente_da_404(client):
    respuesta = client.get("/api/cotizaciones/COT-999999/estado")

    assert respuesta.status_code == 404
    assert respuesta.json()["error"]["codigo"] == "cotizacion_no_encontrada"


# --- Estado por grupo (auditoría) -------------------------------------------------


COCINA = {**SOFA, "id": None, "grupo_id": "cocina-01", "catalogo_id": None, "nombre": "Mesa", "categoria": "cocina"}


def _cotizada(db, cotizacion_id) -> None:
    servicio.registrar_intento(db, cotizacion_id, "sala-01")
    servicio.guardar_analisis(db, _analisis(cotizacion_id, [SOFA]))
    estado = servicio.recuperar_estado(db, cotizacion_id)
    assert servicio.confirmar_inventario(db, cotizacion_id, estado.inventario).estado == "completed"


def test_un_fallo_tecnico_no_reabre_una_cotizacion_completada(db_session, cotizacion_id):
    _cotizada(db_session, cotizacion_id)

    with pytest.raises(AppError) as error:
        servicio.anular_intento_por_fallo(db_session, cotizacion_id, "sala-01")

    assert _codigo(error) == (409, "estado_incompatible")
    assert servicio.recuperar_estado(db_session, cotizacion_id).estado == "completed"


def test_anular_sin_analisis_en_curso_da_409(db_session, cotizacion_id):
    servicio.registrar_intento(db_session, cotizacion_id, "sala-01")
    servicio.anular_intento_por_fallo(db_session, cotizacion_id, "sala-01")

    with pytest.raises(AppError) as error:  # el mismo fallo reportado dos veces no cuenta doble
        servicio.anular_intento_por_fallo(db_session, cotizacion_id, "sala-01")

    assert _codigo(error) == (409, "estado_incompatible")
    assert servicio.recuperar_estado(db_session, cotizacion_id).grupos[0].reintentos_tecnicos == 1


def test_no_se_confirma_con_otra_foto_en_analisis(db_session, cotizacion_id):
    servicio.registrar_intento(db_session, cotizacion_id, "sala-01")
    servicio.registrar_intento(db_session, cotizacion_id, "cocina-01")
    servicio.guardar_analisis(db_session, _analisis(cotizacion_id, [SOFA]))

    estado = servicio.recuperar_estado(db_session, cotizacion_id)
    with pytest.raises(AppError) as error:
        servicio.confirmar_inventario(db_session, cotizacion_id, estado.inventario)

    assert estado.estado == "analyzing"  # cocina sigue analizándose aunque sala ya terminó
    assert _codigo(error) == (409, "estado_incompatible")


def test_no_se_confirma_con_un_analisis_fallido(db_session, cotizacion_id):
    servicio.registrar_intento(db_session, cotizacion_id, "sala-01")
    servicio.guardar_analisis(db_session, _analisis(cotizacion_id, [SOFA]))
    servicio.registrar_intento(db_session, cotizacion_id, "cocina-01")
    servicio.anular_intento_por_fallo(db_session, cotizacion_id, "cocina-01")

    estado = servicio.recuperar_estado(db_session, cotizacion_id)
    with pytest.raises(AppError) as error:
        servicio.confirmar_inventario(db_session, cotizacion_id, estado.inventario)

    assert estado.estado == "failed"
    assert _codigo(error) == (409, "estado_incompatible")
    assert error.value.detalles == {"grupos": ["cocina-01"]}


def test_la_revision_manual_de_un_grupo_no_la_tapa_otro_grupo(db_session, cotizacion_id):
    _primera_foto(db_session, cotizacion_id)
    servicio.registrar_intento(db_session, cotizacion_id, "sala-01")
    servicio.guardar_analisis(
        db_session, _analisis(cotizacion_id, [SOFA], intento=2, calidad="repetir", motivo="Sigue borrosa")
    )
    servicio.registrar_intento(db_session, cotizacion_id, "cocina-01")
    servicio.guardar_analisis(db_session, _analisis(cotizacion_id, [COCINA], grupo="cocina-01"))

    estado = servicio.recuperar_estado(db_session, cotizacion_id)
    grupos = {g.grupo_id: g for g in estado.grupos}

    assert estado.estado == "manual_review"
    assert estado.motivo == "Grupo 'sala-01': Sigue borrosa"
    assert grupos["sala-01"].estado == "manual_review"
    assert grupos["cocina-01"].estado == "awaiting_confirmation"


def test_confirmar_con_un_grupo_en_revision_manual_no_cotiza(db_session, cotizacion_id):
    _primera_foto(db_session, cotizacion_id)
    servicio.registrar_intento(db_session, cotizacion_id, "sala-01")
    servicio.guardar_analisis(
        db_session, _analisis(cotizacion_id, [SOFA], intento=2, calidad="repetir", motivo="Sigue borrosa")
    )
    sofa = servicio.recuperar_estado(db_session, cotizacion_id).inventario

    estado = servicio.confirmar_inventario(db_session, cotizacion_id, sofa)

    assert estado.estado == "manual_review"
    assert "Sigue borrosa" in estado.motivo
    assert servicio.obtener_resultado(db_session, cotizacion_id).caso_id is None
    with pytest.raises(AppError) as error:
        servicio.calcular_cotizacion(db_session, cotizacion_id)
    assert _codigo(error) == (409, "estado_incompatible")


def test_responder_la_ultima_pregunta_del_grupo_lo_deja_listo(db_session, cotizacion_id):
    _primera_foto(db_session, cotizacion_id)
    servicio.registrar_intento(db_session, cotizacion_id, "cocina-01")
    servicio.guardar_analisis(db_session, _analisis(cotizacion_id, [COCINA], grupo="cocina-01"))
    assert servicio.recuperar_estado(db_session, cotizacion_id).estado == "awaiting_information"

    servicio.registrar_respuesta(
        db_session, cotizacion_id, RespuestaAccion(accion_id="act-001", metodo="peso_manual", peso_unitario_kg=9)
    )

    estado = servicio.recuperar_estado(db_session, cotizacion_id)
    assert estado.estado == "awaiting_confirmation"
    assert {g.grupo_id: g.estado for g in estado.grupos}["sala-01"] == "awaiting_confirmation"


def test_tras_tres_fallos_el_grupo_pasa_a_revision_manual(db_session, cotizacion_id):
    for _ in range(servicio.MAX_REINTENTOS_TECNICOS):
        servicio.registrar_intento(db_session, cotizacion_id, "sala-01")
        servicio.anular_intento_por_fallo(db_session, cotizacion_id, "sala-01")

    estado = servicio.recuperar_estado(db_session, cotizacion_id)

    assert estado.estado == "manual_review"
    assert estado.grupos[0].estado == "manual_review"
    assert "falló 3 veces" in estado.motivo


def test_grupo_id_demasiado_largo_da_422(db_session, cotizacion_id):
    with pytest.raises(AppError) as error:
        servicio.registrar_intento(db_session, cotizacion_id, "g" * 61)

    assert _codigo(error) == (422, "grupo_invalido")


def test_segunda_foto_fallida_pasa_a_revision_manual_y_no_queda_trabada(db_session, cotizacion_id):
    _primera_foto(db_session, cotizacion_id)
    servicio.registrar_intento(db_session, cotizacion_id, "sala-01")
    fallida = ResultadoAnalisis.model_validate({**_analisis(cotizacion_id, [SOFA], intento=2).model_dump(), "estado": "failed"})

    guardado = servicio.guardar_analisis(db_session, fallida)
    estado = servicio.recuperar_estado(db_session, cotizacion_id)
    confirmado = servicio.confirmar_inventario(db_session, cotizacion_id, estado.inventario)

    assert guardado.estado == "manual_review"
    assert estado.grupos[0].estado == "manual_review"
    assert confirmado.estado == "manual_review"  # no 409: la cotización sigue su camino


def test_un_grupo_sin_preguntas_pendientes_no_tapa_el_estado(db_session, cotizacion_id):
    _primera_foto(db_session, cotizacion_id)  # sala queda esperando información (act-001)

    estado = servicio.guardar_estado(db_session, cotizacion_id, "awaiting_confirmation", acciones=[])

    assert estado.acciones_pendientes == []
    assert estado.estado == "awaiting_confirmation"
    assert estado.grupos[0].estado == "awaiting_confirmation"


def test_el_grupo_guardado_conserva_el_estado_que_pidio_el_agente(db_session, cotizacion_id):
    servicio.registrar_intento(db_session, cotizacion_id, "sala-01")

    estado = servicio.guardar_estado(
        db_session,
        cotizacion_id,
        "awaiting_information",
        [ObjetoInventario.model_validate(SOFA)],
        [],
        grupo_id="sala-01",
        motivo="Falta la distancia",
    )

    assert estado.estado == "awaiting_information"
    assert (estado.grupos[0].estado, estado.grupos[0].motivo) == ("awaiting_information", "Falta la distancia")
