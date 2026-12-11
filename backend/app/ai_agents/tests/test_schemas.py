import pytest
from pydantic import ValidationError

from app.ai_agents.schemas.analisis import ConsumoProveedor, Deteccion, SolicitudAnalisis
from app.ai_agents.schemas.contrato import (
    Calidad,
    Estado,
    ObjetoInventario,
    OrigenDato,
    PesoRango,
    ResultadoAnalisis,
)


def test_objeto_valido_con_datos_desconocidos_como_null():
    o = ObjetoInventario(nombre="Caja", cantidad=5)
    assert o.medidas_cm is None and o.peso_unitario_kg is None
    assert o.origen_medidas is OrigenDato.DESCONOCIDO and o.origen_peso is OrigenDato.DESCONOCIDO


@pytest.mark.parametrize("cantidad", [0, -1, 501])
def test_cantidad_invalida(cantidad):
    with pytest.raises(ValidationError):
        ObjetoInventario(nombre="Caja", cantidad=cantidad)


def test_peso_desconocido_no_puede_ser_cero_ni_origen_incoherente():
    with pytest.raises(ValidationError):
        PesoRango(estimado=0)
    with pytest.raises(ValidationError):  # peso presente pero origen desconocido
        ObjetoInventario(nombre="x", peso_unitario_kg=PesoRango(estimado=5))
    with pytest.raises(ValidationError):  # origen conocido pero peso null
        ObjetoInventario(nombre="x", origen_peso=OrigenDato.CATALOGO)


def test_peso_rango_opcional_y_coherente():
    assert PesoRango(estimado=10).min is None
    assert PesoRango(min=5, estimado=10, max=15).max == 15
    with pytest.raises(ValidationError):
        PesoRango(min=11, estimado=10)
    with pytest.raises(ValidationError):
        PesoRango(estimado=10, max=9)


def test_repetir_exige_motivo():
    base = dict(cotizacion_id="COT-1", grupo_id="g", intento=1, estado=Estado.AWAITING_IMAGES)
    with pytest.raises(ValidationError):
        ResultadoAnalisis(**base, calidad=Calidad.REPETIR)
    assert ResultadoAnalisis(**base, calidad=Calidad.REPETIR, motivo="borrosa").motivo == "borrosa"


def test_solicitud_limites_y_campos_extra():
    assert SolicitudAnalisis(cotizacion_id="COT-1", grupo_id="g").intento == 1
    with pytest.raises(ValidationError):
        SolicitudAnalisis(cotizacion_id="COT-1", grupo_id="g", intento=3)
    with pytest.raises(ValidationError):
        SolicitudAnalisis(cotizacion_id="COT-1", grupo_id="g", intentos=1)


def test_deteccion_cantidad_positiva():
    with pytest.raises(ValidationError):
        Deteccion(nombre="x", cantidad=0)


def test_consumo_simulado_exige_cero_real():
    kw = dict(request_id="r", proveedor="mock", modelo="m", simulado=True)
    assert ConsumoProveedor(**kw, tokens_entrada=0, imagenes=0).simulado
    with pytest.raises(ValidationError):
        ConsumoProveedor(**kw, tokens_entrada=10)
    with pytest.raises(ValidationError):
        ConsumoProveedor(**kw, costo_estimado_usd=0.5)
    # un consumo real (no simulado) sí puede tener valores
    assert ConsumoProveedor(request_id="r", proveedor="x", modelo="m", simulado=False, tokens_entrada=10)
