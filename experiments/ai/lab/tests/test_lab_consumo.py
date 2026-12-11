"""AI-005: endpoints de consumo del laboratorio (autenticación, solo lectura, errores claros)."""

import json
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from asgi_client import ClienteASGI

import server
from server import app
from app.ai_agents.consumo import EventoUso, RegistroUso, ReservaUso

TOKEN = "token-de-prueba-0123456789"
H = {"X-Lab-Token": TOKEN}
client = ClienteASGI(app)
RUTAS = ["/consumo/estadisticas", "/consumo/estadisticas.csv",
         "/consumo/proyeccion?cotizaciones=1&fotos_por_cotizacion=1&modelo=m"]


@pytest.fixture(autouse=True)
def lab(monkeypatch):
    monkeypatch.setenv("AI_LAB_ENABLED", "true")
    monkeypatch.setenv("AI_LAB_TOKEN", TOKEN)
    server._fallos.clear()


def sembrar(n=6):
    reg = server.CONTROLES.registro
    with open(reg.ruta, "a", encoding="utf-8") as f:
        for k in range(n):
            r = ReservaUso(cotizacion_id="COT-LAB-1", request_id=f"r{k}", grupo_id="g", evidencia_id=f"e{k}",
                           modelo_solicitado="m1", rol="primario")
            e = EventoUso(intento_id=r.intento_id, estado_terminal="exitoso", request_id=r.request_id, cotizacion_id="COT-LAB-1",
                          grupo_id="g", evidencia_id=f"e{k}", fecha_utc=r.fecha_utc, rol="primario", modelo_solicitado="m1",
                          estado="ok", costo_reportado_usd=Decimal("0.001"), latencia_ms=100, tokens_entrada=1, tokens_salida=1)
            for o in (r, e):
                f.write(json.dumps(o.model_dump(mode="json")) + "\n")


@pytest.mark.parametrize("ruta", RUTAS)
@pytest.mark.parametrize("headers", [{}, {"X-Lab-Token": "incorrecto"}])
def test_los_endpoints_de_consumo_exigen_token(ruta, headers):
    assert client.get(ruta, headers=headers).status_code == 401


def test_estadisticas_vacias_y_con_datos():
    r = client.get("/consumo/estadisticas", headers=H)
    assert r.status_code == 200 and r.json()["resumen"]["intentos_reservados"] == 0
    sembrar()
    d = client.get("/consumo/estadisticas?periodo=mes", headers=H).json()
    assert d["resumen"]["analisis_exitosos"] == 6 and d["resumen"]["costo"]["conocido_usd"] == "0.006" and "m1" in d["por_modelo"]


def test_parametros_invalidos_dan_422_claro():
    for q in ("periodo=anio", "desde=ayer", "desde=2026-12-09&hasta=2026-12-01"):
        r = client.get("/consumo/estadisticas?" + q, headers=H)
        assert r.status_code == 422 and r.json()["error"]["codigo"] == "parametro_invalido"
    r = client.get("/consumo/proyeccion?cotizaciones=1&fotos_por_cotizacion=abc&modelo=m1", headers=H)
    assert r.status_code == 422


def test_proyeccion_endpoint():
    r = client.get("/consumo/proyeccion?cotizaciones=10&fotos_por_cotizacion=2&modelo=m1", headers=H).json()
    assert r["disponible"] is False and r["tipo"] == "proyeccion_hipotetica"
    sembrar()
    r = client.get("/consumo/proyeccion?cotizaciones=10&fotos_por_cotizacion=2&modelo=m1", headers=H).json()
    assert r["disponible"] and r["proyeccion"]["costo_total_usd"] == "0.020000000000" and r["avisos"]


def test_csv_endpoint_y_registro_inconsistente():
    sembrar()
    r = client.get("/consumo/estadisticas.csv?periodo=todo", headers=H)
    assert r.status_code == 200 and "text/csv" in r.headers["content-type"] and r.text.splitlines()[0].startswith("periodo,modelo")
    assert "attachment" in r.headers["content-disposition"] and "COT-LAB" not in r.text
    with open(server.CONTROLES.registro.ruta, "a") as f:
        f.write("basura\n")
    r = client.get("/consumo/estadisticas", headers=H)
    assert r.status_code == 503 and r.json()["error"]["codigo"] == "registro_inconsistente"
    assert server.CONTROLES.registro.confiable is True


def test_los_endpoints_no_modifican_el_registro():
    sembrar()
    antes = server.CONTROLES.registro.ruta.read_bytes()
    for ruta in RUTAS:
        client.get(ruta, headers=H)
    assert server.CONTROLES.registro.ruta.read_bytes() == antes


def test_la_interfaz_incluye_la_seccion_consumo_ia_sin_dependencias_externas():
    html = client.get("/").text
    assert 'id="consumo-ia"' in html and "http://" not in html and "https://" not in html


def test_cor_interfaz_dice_intentos_registrados_y_la_proyeccion_expone_el_detalle():
    js = client.get("/static/lab.js").text
    assert "Intentos registrados" in js and "Intentos reservados" not in js and "Reservas pendientes" in js
    sembrar()
    d = client.get("/consumo/proyeccion?cotizaciones=10&fotos_por_cotizacion=2&modelo=m1", headers=H).json()
    assert d["modelos"]["m1"]["cobertura_costos_pct"] == 100.0 and "supuesto" in d
    assert "costo_promedio_por_llamada_exitosa_usd" in d["proyeccion"]


def test_limites_de_cuerpo_con_variables_vacias_usan_el_valor_por_defecto(monkeypatch):
    monkeypatch.setenv("AI_MAX_IMAGE_MB", "")
    monkeypatch.setenv("AI_MAX_BODY_MB", "  ")
    assert server.max_imagen_bytes() == 10 * 1024 * 1024 and server.max_cuerpo_bytes() > server.max_imagen_bytes()
