import json
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.schemas.contrato import (
    Calidad,
    EventoConsumoIA,
    ObjetoInventario,
    OrigenDato,
    PrecioRango,
    ResultadoAnalisis,
    SolicitudCotizacion,
)

URL = "/api/contrato/validar"

SOFA = {
    "id": "obj-001",
    "grupo_id": "sala-01",
    "catalogo_id": "sofa-3-plazas",
    "nombre": "Sofá de 3 plazas",
    "categoria": "sala",
    "cantidad": 1,
    "medidas_cm": [200, 90, 85],
    "origen_medidas": "catalogo",
    "contenido": None,
    "peso_unitario_kg": {"min": 45, "estimado": 65, "max": 85},
    "origen_peso": "catalogo",
    "requiere_revision": False,
}

CAJAS = {
    "id": "obj-002",
    "grupo_id": "sala-01",
    "catalogo_id": "caja-mediana",
    "nombre": "Caja mediana",
    "categoria": "cajas",
    "cantidad": 5,
    "medidas_cm": [60, 40, 40],
    "origen_medidas": "catalogo",
    "contenido": None,
    "peso_unitario_kg": None,
    "origen_peso": "desconocido",
    "requiere_revision": True,
}

RESULTADO_CT002 = {
    "cotizacion_id": "COT-001",
    "grupo_id": "sala-01",
    "intento": 1,
    "estado": "awaiting_information",
    "calidad": "ok",
    "motivo": "",
    "objetos": [SOFA, CAJAS],
    "acciones_requeridas": [
        {
            "id": "act-001",
            "objeto_id": "obj-002",
            "grupo_id": "sala-01",
            "tipo": "confirmar_contenido",
            "pregunta": "¿Qué contienen las cinco cajas?",
            "metodos_permitidos": ["descripcion", "fotografia", "peso_manual", "desconocido"],
            "bloquea_cotizacion": True,
        }
    ],
}


def test_ejemplo_ct002_es_valido(client):
    respuesta = client.post(URL, json=RESULTADO_CT002)

    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["valido"] is True
    assert cuerpo["resultado"]["objetos"][0]["medidas_cm"] == [200, 90, 85]
    assert cuerpo["resultado"]["acciones_requeridas"][0]["tipo"] == "confirmar_contenido"


def test_objeto_sin_medidas_ni_peso_queda_desconocido():
    objeto = ObjetoInventario.model_validate({"nombre": "  televisión  "})

    assert objeto.nombre == "televisión"
    assert objeto.cantidad == 1
    assert objeto.medidas_cm is None
    assert objeto.origen_medidas is OrigenDato.DESCONOCIDO
    assert objeto.peso_unitario_kg is None


def test_repetir_con_motivo_es_valido():
    resultado = ResultadoAnalisis.model_validate(
        {
            "cotizacion_id": "COT-001",
            "grupo_id": "recamara-01",
            "intento": 1,
            "estado": "awaiting_images",
            "calidad": "repetir",
            "motivo": "El clóset tapa la cama",
        }
    )

    assert resultado.calidad is Calidad.REPETIR


def test_repetir_sin_motivo_responde_422_con_formato_de_error(client):
    datos = {**RESULTADO_CT002, "calidad": "repetir", "motivo": ""}

    respuesta = client.post(URL, json=datos)

    assert respuesta.status_code == 422
    error = respuesta.json()["error"]
    assert error["codigo"] == "validacion"
    assert any("motivo" in detalle["mensaje"] for detalle in error["detalles"])


@pytest.mark.parametrize(
    ("objeto", "campo"),
    [
        ({**SOFA, "cantidad": 0}, "cantidad"),
        ({**SOFA, "cantidd": 2}, "cantidd"),
        ({**SOFA, "medidas_cm": [200, 0, 85]}, "medidas_cm"),
        ({**SOFA, "medidas_cm": [200, 90]}, "medidas_cm"),
        ({**SOFA, "medidas_cm": None}, "origen_medidas"),
        ({**SOFA, "origen_peso": "desconocido"}, "origen_peso"),
        ({**SOFA, "peso_unitario_kg": {"min": 90, "estimado": 65}}, "min"),
        ({**SOFA, "peso_unitario_kg": {"estimado": 65, "max": 10}}, "max"),
        ({**SOFA, "origen_medidas": "adivinado"}, "origen_medidas"),
        # Fuera de lo que cabe en la BD: 422 en vez de un error 500 al guardar o al releer.
        ({**SOFA, "categoria": "c" * 61}, "categoria"),
        ({**SOFA, "catalogo_id": "c" * 81}, "catalogo_id"),
        ({**SOFA, "grupo_id": "g" * 61}, "grupo_id"),
        ({**SOFA, "medidas_cm": [200, 0.04, 85]}, "medidas_cm"),
        ({**SOFA, "peso_unitario_kg": {"estimado": 0.001}}, "estimado"),
        ({**SOFA, "peso_unitario_kg": {"estimado": 2_000_000}}, "estimado"),
    ],
)
def test_objetos_invalidos_fallan(objeto, campo):
    with pytest.raises(ValidationError) as error:
        ObjetoInventario.model_validate(objeto)

    assert campo in str(error.value)


def test_tercer_intento_no_se_permite():
    with pytest.raises(ValidationError):
        ResultadoAnalisis.model_validate({**RESULTADO_CT002, "intento": 3})


def test_solicitud_ct001_con_distancia_pendiente():
    solicitud = SolicitudCotizacion.model_validate(
        {"traslado": {"origen": "A", "destino": "B", "piso_origen": 2}}
    )

    assert solicitud.tipo_servicio == "mudanza"
    assert solicitud.traslado.distancia_km is None
    assert solicitud.traslado.acceso == "normal"


def test_precio_es_decimal_y_sale_como_numero_en_json():
    precio = PrecioRango(min=Decimal("1800.50"), max=Decimal("2300"), moneda="USD")

    assert isinstance(precio.min, Decimal)
    assert json.loads(precio.model_dump_json()) == {"min": 1800.5, "max": 2300.0, "moneda": "USD"}


def test_evento_consumo_ia_distingue_costo_desconocido_de_cero():
    base = {
        "request_id": "req-001",
        "proveedor": "gemini",
        "modelo": "modelo-configurado",
        "fecha": datetime(2026, 12, 10, 22, 0, tzinfo=UTC),
    }

    desconocido = EventoConsumoIA.model_validate(base)
    cero = EventoConsumoIA.model_validate({**base, "costo_estimado_usd": 0})

    assert desconocido.costo_estimado_usd is None
    assert cero.costo_estimado_usd == 0
    assert desconocido.empresa_id == "demo"


@pytest.mark.parametrize(
    "cambio",
    [
        {"proveedor": "p" * 61},
        {"modelo": ""},
        {"tokens_entrada": 2**31},
        {"costo_estimado_usd": 10**6},
        {"costo_reportado_usd": -0.01},
        {"costo_reportado_usd": 10**6},
        {"grupo_id": "g" * 61},
        {"grupo_id": ""},
        # Metadatos: máximo 30 claves, claves [a-z0-9_]{1,60}, solo escalares, textos de 300.
        {"metadatos": {f"clave_{i}": i for i in range(31)}},
        {"metadatos": {"Modelo": "x"}},
        {"metadatos": {"http-status": 200}},
        {"metadatos": {"": 1}},
        {"metadatos": {"c" * 61: 1}},
        {"metadatos": {"lista": [1, 2]}},
        {"metadatos": {"anidado": {"a": 1}}},
        {"metadatos": {"texto": "x" * 301}},
        {"metadatos": {"numero": float("nan")}},
        {"metadatos": {"numero": float("inf")}},
        {"metadatos": {"numero": 10**15 + 1}},
        {"metadatos": {"numero": 1.5e300}},
    ],
)
def test_evento_consumo_ia_fuera_de_rango_falla(cambio):
    datos = {"request_id": "r", "proveedor": "gemini", "modelo": "m", "fecha": datetime.now(UTC)}

    with pytest.raises(ValidationError) as error:
        EventoConsumoIA(**{**datos, **cambio})

    # Falla por el límite del campo, no porque el campo no exista (extra="forbid").
    assert all(e["type"] != "extra_forbidden" for e in error.value.errors())


def test_evento_consumo_ia_campos_nuevos_son_opcionales_y_conservan_el_tipo():
    datos = {"request_id": "r", "proveedor": "gemini", "modelo": "m", "fecha": datetime.now(UTC)}
    metadatos = {"reintento_tecnico": True, "http_status": 200, "fraccion": 0.5, "rol": "x" * 300, "nulo": None}

    sin_nuevos = EventoConsumoIA(**datos)
    con_nuevos = EventoConsumoIA(**datos, costo_reportado_usd="0.0012", grupo_id="sala-01", metadatos=metadatos)
    al_limite = EventoConsumoIA(**datos, metadatos={f"clave_{i}": i for i in range(30)})

    assert (sin_nuevos.costo_reportado_usd, sin_nuevos.grupo_id, sin_nuevos.metadatos) == (None, None, None)
    assert con_nuevos.costo_reportado_usd == Decimal("0.0012")
    assert {k: type(v) for k, v in con_nuevos.metadatos.items()} == {
        "reintento_tecnico": bool,
        "http_status": int,
        "fraccion": float,
        "rol": str,
        "nulo": type(None),
    }
    assert len(al_limite.metadatos) == 30
