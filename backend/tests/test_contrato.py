import pytest
from pydantic import ValidationError

from app.schemas.contrato import Calidad, ResultadoVision

URL = "/api/v1/contrato/validar"

RESULTADO_OK = {
    "tipo_servicio": "mudanza",
    "calidad": "ok",
    "motivo": None,
    "objetos": [
        {
            "nombre": "sofá 3 plazas",
            "cantidad": 1,
            "medidas": {"largo_cm": 210, "ancho_cm": 90, "alto_cm": 85},
            "peso_kg": 45,
            "estimado": False,
        }
    ],
}


def test_resultado_ok_es_valido(client):
    respuesta = client.post(URL, json=RESULTADO_OK)

    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["valido"] is True
    assert cuerpo["resultado"]["objetos"][0]["nombre"] == "sofá 3 plazas"


def test_medidas_y_peso_son_opcionales():
    resultado = ResultadoVision.model_validate(
        {"calidad": "ok", "objetos": [{"nombre": "  televisión  "}]}
    )

    objeto = resultado.objetos[0]
    assert objeto.nombre == "televisión"
    assert objeto.cantidad == 1
    assert objeto.medidas is None
    assert resultado.tipo_servicio == "mudanza"


def test_repetir_con_motivo_es_valido():
    resultado = ResultadoVision.model_validate(
        {"calidad": "repetir", "motivo": "El clóset tapa la cama", "objetos": []}
    )

    assert resultado.calidad is Calidad.REPETIR


def test_repetir_sin_motivo_responde_422_con_formato_de_error(client):
    respuesta = client.post(URL, json={"calidad": "repetir", "objetos": []})

    assert respuesta.status_code == 422
    error = respuesta.json()["error"]
    assert error["codigo"] == "validacion"
    assert any("motivo" in detalle["mensaje"] for detalle in error["detalles"])


@pytest.mark.parametrize(
    ("datos", "campo"),
    [
        ({"calidad": "ok", "objetos": []}, "objetos"),
        ({"calidad": "talvez", "objetos": [{"nombre": "mesa"}]}, "calidad"),
        ({"calidad": "ok", "objetos": [{"nombre": "mesa", "cantidad": 0}]}, "cantidad"),
        ({"calidad": "ok", "objetos": [{"nombre": "mesa", "cantidd": 2}]}, "cantidd"),
        (
            {"calidad": "ok", "objetos": [{"nombre": "mesa", "medidas": {"largo_cm": -1, "ancho_cm": 1, "alto_cm": 1}}]},
            "largo_cm",
        ),
    ],
)
def test_datos_invalidos_fallan(datos, campo):
    with pytest.raises(ValidationError) as error:
        ResultadoVision.model_validate(datos)

    assert campo in str(error.value)
