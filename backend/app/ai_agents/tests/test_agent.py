import pytest

from app.ai_agents.agents import AgenteAnalisis
from app.ai_agents.providers import ErrorProveedor, MockProvider
from app.ai_agents.schemas.analisis import RespuestaAgente, SolicitudAnalisis
from app.ai_agents.schemas.contrato import (
    Calidad,
    Estado,
    MetodoRespuesta,
    OrigenDato,
    ResultadoAnalisis,
    TipoAccion,
)
from app.ai_agents.tools import FakeBackendTools


def agente():
    return AgenteAnalisis(MockProvider(), FakeBackendTools())


def solicitud(**kw):
    return SolicitudAnalisis(cotizacion_id="COT-001", grupo_id="sala-01", **kw)


def test_inventario_sala_cajas():
    r = agente().analizar(solicitud())
    res = r.resultado
    assert [(o.nombre, o.cantidad) for o in res.objetos] == [
        ("Sofá de tres plazas", 1),
        ("Mesa de comedor", 1),
        ("Televisor", 1),
        ("Caja cerrada", 5),
    ]
    assert sum(o.cantidad for o in res.objetos) == 8
    assert [o.id for o in res.objetos] == ["obj-001", "obj-002", "obj-003", "obj-004"]
    assert all(o.grupo_id == "sala-01" for o in res.objetos)


def test_respuesta_cumple_el_contrato_publico():
    r = agente().analizar(solicitud())
    assert isinstance(r, RespuestaAgente)
    ResultadoAnalisis.model_validate(r.resultado.model_dump())  # revalida desde cero
    assert r.resultado.calidad is Calidad.OK


def test_caja_cerrada_deja_informacion_pendiente_sin_inventar():
    res = agente().analizar(solicitud()).resultado
    cajas = res.objetos[-1]
    assert cajas.contenido is None
    assert cajas.peso_unitario_kg is None and cajas.origen_peso is OrigenDato.DESCONOCIDO
    assert cajas.requiere_revision is True
    assert res.estado is Estado.AWAITING_INFORMATION
    (accion,) = res.acciones_requeridas
    assert accion.tipo is TipoAccion.CONFIRMAR_CONTENIDO and accion.objeto_id == cajas.id
    assert accion.bloquea_cotizacion is True
    assert MetodoRespuesta.DESCONOCIDO in accion.metodos_permitidos


def test_objetos_conocidos_vienen_del_catalogo():
    sofa = agente().analizar(solicitud()).resultado.objetos[0]
    assert sofa.origen_medidas is OrigenDato.CATALOGO and sofa.origen_peso is OrigenDato.CATALOGO
    assert sofa.requiere_revision is False


def test_segunda_toma_no_ofrece_otra_fotografia():
    (accion,) = agente().analizar(solicitud(intento=2)).resultado.acciones_requeridas
    assert MetodoRespuesta.FOTOGRAFIA not in accion.metodos_permitidos


def test_resultado_simulado_y_consumo_cero():
    r = agente().analizar(solicitud())
    assert r.meta.simulado is True and r.consumo.simulado is True
    assert r.consumo.tokens_entrada == 0 and r.consumo.costo_estimado_usd == 0
    # el contrato público NO lleva `simulado` (pendiente D-06): vive en meta
    assert "simulado" not in r.resultado.model_dump()


def test_respuesta_es_determinista():
    assert agente().analizar(solicitud()) == agente().analizar(solicitud())


def test_error_simulado_se_propaga_con_consumo_cero():
    with pytest.raises(ErrorProveedor) as exc:
        agente().analizar(solicitud(escenario="error_cuota"))
    assert exc.value.tipo == "cuota" and exc.value.consumo.simulado
