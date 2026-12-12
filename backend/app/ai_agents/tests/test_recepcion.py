"""COR-014.1 (suite AISLADA): `recepcion.receive_limitado` y los límites de entorno, sin FastAPI ni PostgreSQL.
La recepción de extremo a extremo (ASGI directo contra la aplicación) está en `tests_postgres/test_cor014.py`."""

import asyncio

import pytest

from app.ai_agents import recepcion as rc
from app.ai_agents.operacion import ErrorOperacion


@pytest.fixture(autouse=True)
def entorno(monkeypatch):
    for v in ("AI_MAX_IMAGE_MB", "AI_MAX_BODY_MB", "AI_UPLOAD_TIMEOUT_S"):
        monkeypatch.delenv(v, raising=False)


def guion(*trozos, pausa=0.0, final="cuelga"):
    cola = list(trozos)
    leidos = []

    async def receive():
        leidos.append(1)
        if pausa:
            await asyncio.sleep(pausa)
        if not cola:
            if final == "cuelga":
                await asyncio.sleep(3600)
            return {"type": "http.disconnect"}
        t = cola.pop(0)
        return {"type": "http.request", "body": t, "more_body": bool(cola)}

    return receive, leidos


def leer_todo(receive, limite, plazo=5.0):
    async def main():
        envuelto = rc.receive_limitado(receive, limite, plazo)
        total = 0
        while True:
            m = await envuelto()
            if m["type"] != "http.request":
                return total
            total += len(m["body"])
            if not m["more_body"]:
                return total

    return asyncio.run(main())


def test_limites_por_defecto_y_coherentes(monkeypatch):
    assert rc.max_imagen_bytes() == 10 * 1024 * 1024 and rc.max_cuerpo_bytes() == 11 * 1024 * 1024 and rc.plazo_recepcion_s() == 60.0
    monkeypatch.setenv("AI_MAX_IMAGE_MB", "2")
    assert rc.max_cuerpo_bytes() == 3 * 1024 * 1024  # imagen + 1 MB
    monkeypatch.setenv("AI_MAX_BODY_MB", "5")
    assert rc.max_cuerpo_bytes() == 5 * 1024 * 1024 and rc.max_imagen_bytes() == 2 * 1024 * 1024  # independientes
    monkeypatch.setenv("AI_MAX_BODY_MB", "1")  # menor que la imagen: la foto no cabría → se corrige
    assert rc.max_cuerpo_bytes() == 3 * 1024 * 1024


@pytest.mark.parametrize("valor", ["", "abc", "-3", "0", "nan"])
def test_valores_invalidos_de_entorno_vuelven_al_defecto(monkeypatch, valor):
    monkeypatch.setenv("AI_MAX_IMAGE_MB", valor)
    monkeypatch.setenv("AI_MAX_BODY_MB", valor)
    monkeypatch.setenv("AI_UPLOAD_TIMEOUT_S", valor)
    assert rc.max_imagen_bytes() > 0 and rc.max_cuerpo_bytes() > rc.max_imagen_bytes() and 5 <= rc.plazo_recepcion_s() <= 300


def test_el_plazo_se_acota_a_un_rango_razonable(monkeypatch):
    monkeypatch.setenv("AI_UPLOAD_TIMEOUT_S", "1")
    assert rc.plazo_recepcion_s() == 5.0
    monkeypatch.setenv("AI_UPLOAD_TIMEOUT_S", "9999")
    assert rc.plazo_recepcion_s() == 300.0


@pytest.mark.parametrize("cabecera,rechaza", [({"content-length": "101"}, True), ({"content-length": "100"}, False), ({}, False),
                                              ({"content-length": "abc"}, False), ({"content-length": "-1"}, False), ({"content-length": ""}, False)])
def test_solo_un_content_length_valido_y_excesivo_rechaza_de_entrada(cabecera, rechaza):
    if rechaza:
        with pytest.raises(ErrorOperacion) as exc:
            rc.rechazar_si_declarado_excede(cabecera, 100)
        assert exc.value.status == 413 and exc.value.codigo == "cuerpo_demasiado_grande"
    else:
        rc.rechazar_si_declarado_excede(cabecera, 100)  # ausente/inválido NO exime: se contarán los bytes reales


def test_un_cuerpo_dentro_del_limite_pasa_integro():
    receive, _ = guion(b"a" * 40, b"b" * 40, b"c" * 20)
    assert leer_todo(receive, 100) == 100  # justo en el límite


def test_se_corta_al_superar_el_limite_acumulado_sin_leer_el_resto():
    receive, leidos = guion(*[b"x" * 30] * 100)
    with pytest.raises(ErrorOperacion) as exc:
        leer_todo(receive, 100)
    assert exc.value.status == 413 and len(leidos) == 4  # 30+30+30+30 > 100: no se pidieron más mensajes


def test_el_conteo_es_de_bytes_reales_aunque_cada_fragmento_sea_diminuto():
    receive, leidos = guion(*[b"z"] * 1000)
    with pytest.raises(ErrorOperacion) as exc:
        leer_todo(receive, 100)
    assert exc.value.status == 413 and len(leidos) == 101


def test_la_recepcion_lenta_agota_el_plazo_total_aunque_cada_trozo_llegue_a_tiempo():
    receive, _ = guion(*[b"x"] * 50, pausa=0.05)
    with pytest.raises(ErrorOperacion) as exc:
        leer_todo(receive, 10_000, plazo=0.2)
    assert exc.value.status == 408 and exc.value.codigo == "tiempo_de_recepcion_agotado"


def test_un_cliente_que_se_calla_agota_el_plazo():
    estado = {"n": 0}

    async def receive():  # manda un trozo, promete más y se calla
        estado["n"] += 1
        if estado["n"] == 1:
            return {"type": "http.request", "body": b"x" * 10, "more_body": True}
        await asyncio.sleep(3600)

    async def main():
        envuelto = rc.receive_limitado(receive, 10_000, 0.2)
        await envuelto()
        await envuelto()
    with pytest.raises(ErrorOperacion) as exc:
        asyncio.run(main())
    assert exc.value.status == 408


def test_la_desconexion_se_propaga_tal_cual_a_starlette():
    receive, _ = guion(b"x" * 10, final="desconecta")
    async def main():
        envuelto = rc.receive_limitado(receive, 10_000, 5.0)
        await envuelto()
        return await envuelto()
    assert asyncio.run(main())["type"] == "http.disconnect"
