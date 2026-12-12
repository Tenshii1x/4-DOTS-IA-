"""AI-009.A (suite AISLADA, sin SQLAlchemy ni PostgreSQL): identidad de la operación, proveedor elegido por el servidor, evento CT-006, ids del
servidor y la orquestación de `servicio.analizar` contra un repositorio en memoria. La persistencia real se prueba en `tests_postgres/`."""

import asyncio
import hashlib
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from app.ai_agents import evidencia as evid
from app.ai_agents import operacion as op
from app.ai_agents import servicio
from app.ai_agents.config import ConfigIA
from app.ai_agents.providers import ErrorProveedor
from app.ai_agents.schemas.analisis import ConsumoProveedor
from app.ai_agents.schemas.contrato import AccionRequerida, MetodoRespuesta, ObjetoInventario, TipoAccion
from app.ai_agents.tools import FakeBackendTools

FECHA = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def entorno(monkeypatch):
    for v in ("AI_PROVIDER", "AI_LAB_REAL_ENABLED", "OPENROUTER_API_KEY", "AI_MOCK_SCENARIO", "AI_MAX_RETRIES", "AI_MAX_CALLS_PER_QUOTE", "AI_PRIMARY_MODEL", "AI_ALLOWED_MODELS"):
        monkeypatch.delenv(v, raising=False)


# --- clave de idempotencia y huella --------------------------------------------------------------------------------------------------------


def test_clave_desde_cualquiera_de_las_dos_cabeceras_o_ninguna():
    assert op.resolver_clave("clave-0001-abc", None) == "clave-0001-abc" == op.resolver_clave(None, "clave-0001-abc") == op.resolver_clave(" clave-0001-abc ", "clave-0001-abc")
    assert op.resolver_clave(None, None) is None == op.resolver_clave("", "  ")


@pytest.mark.parametrize("a,b,codigo", [("clave-0001-aaa", "clave-0002-bbb", "clave_inconsistente"), ("corta", None, "clave_invalida"),
                                        ("con espacios dentro", None, "clave_invalida"), ("x" * 129, None, "clave_invalida"), ("clave\n0001-abc", None, "clave_invalida")])
def test_claves_inconsistentes_o_invalidas_son_422(a, b, codigo):
    with pytest.raises(op.ErrorOperacion) as exc:
        op.resolver_clave(a, b)
    assert exc.value.status == 422 and exc.value.codigo == codigo


def test_la_huella_cambia_con_cualquier_parte_del_contenido_y_no_con_el_tiempo():
    base = op.huella("COT-1", "sala", None, "a" * 64)
    assert base == op.huella("COT-1", "sala", None, "a" * 64) and len(base) == 64
    assert len({base, op.huella("COT-2", "sala", None, "a" * 64), op.huella("COT-1", "otro", None, "a" * 64), op.huella("COT-1", "sala", "act-001", "a" * 64),
                op.huella("COT-1", "sala", None, "b" * 64)}) == 5
    assert op.huella("COT-1", "a|b", None, "x") != op.huella("COT-1", "a", "b", "x")  # sin ambigüedad por separadores


@pytest.mark.parametrize("grupo,accion", [("", None), ("x" * 61, None), (" sala", None), ("sala\n", None), ("sala", "x" * 21), ("sala", "")])
def test_ids_invalidos_se_rechazan_antes_de_todo(grupo, accion):
    with pytest.raises(op.ErrorOperacion) as exc:
        op.validar_ids("COT-1", grupo, accion)
    assert exc.value.status == 422


# --- el proveedor lo decide el servidor ----------------------------------------------------------------------------------------------------


def test_por_defecto_es_mock_y_simulado():
    p = op.elegir_proveedor(ConfigIA.desde_entorno())
    assert (p.nombre, p.modelo, p.simulado) == ("mock", "mock-v1", True) and op.llamadas_a_reservar(p, ConfigIA.desde_entorno()) == 0


def test_openrouter_exige_interruptor_y_clave_y_nunca_cae_a_mock(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "openrouter")
    monkeypatch.setenv("OPENROUTER_API_KEY", "valor-ficticio")
    with pytest.raises(op.ErrorOperacion) as exc:  # AI_PROVIDER solo no basta: falta el interruptor de llamadas reales
        op.elegir_proveedor(ConfigIA.desde_entorno())
    assert exc.value.status == 503 and exc.value.codigo == "modo_real_deshabilitado"
    monkeypatch.delenv("OPENROUTER_API_KEY")
    monkeypatch.setenv("AI_LAB_REAL_ENABLED", "true")
    with pytest.raises(op.ErrorOperacion) as exc:
        op.elegir_proveedor(ConfigIA.desde_entorno())
    assert exc.value.status == 503 and exc.value.codigo == "credenciales_ausentes"
    monkeypatch.setenv("OPENROUTER_API_KEY", "valor-ficticio")
    cfg = ConfigIA.desde_entorno()
    p = op.elegir_proveedor(cfg)
    assert (p.nombre, p.simulado, p.modelo) == ("openrouter", False, cfg.modelo_primario) and op.llamadas_a_reservar(p, cfg) == 1


@pytest.mark.parametrize("reintentos", ["0", "1", "5", "99"])
def test_cor014_el_endpoint_nunca_reintenta_por_dentro_sea_cual_sea_ai_max_retries(monkeypatch, reintentos):
    monkeypatch.setenv("AI_PROVIDER", "openrouter")
    monkeypatch.setenv("AI_LAB_REAL_ENABLED", "true")
    monkeypatch.setenv("OPENROUTER_API_KEY", "valor-ficticio")
    monkeypatch.setenv("AI_MAX_RETRIES", reintentos)
    try:
        bruta = ConfigIA.desde_entorno()
    except Exception:  # valores fuera de rango: el entorno ya los rechaza; lo que importa es que no activen reintentos
        return
    cfg = op.config_efectiva(bruta)
    assert cfg.max_reintentos == 0 and cfg.max_llamadas_por_cotizacion == 6
    assert op.llamadas_a_reservar(op.elegir_proveedor(cfg), cfg) == 1 and op.lease_s(cfg) < cfg.timeout_solicitud_s + 31


def test_los_limites_del_producto():
    assert (op.MAX_FOTOS_GRUPO, op.MAX_FOTOS_COTIZACION, op.MAX_FALLOS_TECNICOS) == (2, 6, 3)


# --- CT-006 --------------------------------------------------------------------------------------------------------------------------------------


def _consumo(**k) -> ConsumoProveedor:
    base = dict(request_id="r-1", proveedor="openrouter", modelo="x/y", tokens_entrada=100, tokens_salida=20, tokens_razonamiento=None, imagenes=1,
                costo_reportado_usd=Decimal("0.00123456789"), tarifas_version="2026-12", estado="ok", simulado=False, latencia_ms=800,
                modelo_devuelto="x/y-2", generation_id="gen-1", evidencia_id="ev-abc", tokens_total=120)
    return ConsumoProveedor(**{**base, **k})


PROV_REAL = op.ProveedorElegido("openrouter", "x/y", False)
PROV_MOCK = op.ProveedorElegido("mock", "mock-v1", True)


def test_el_evento_de_resultado_no_inventa_datos_y_valida_con_el_esquema_de_p2():
    from app.ai_agents import ct006

    e = op.evento_resultado(_consumo(), request_id=op.request_id_consumo("ai-abc", 1), cotizacion_id="COT-" + "A" * 26, grupo_id="sala", proveedor=PROV_REAL, fecha=FECHA)
    assert e["request_id"] == "ai-abc-1" and e["proveedor"] == "openrouter" and e["modelo"] == "x/y" and e["simulado"] is False
    assert e["tokens_razonamiento"] is None and e["costo_estimado_usd"] is None  # lo que no se informó queda null, nunca 0
    assert e["costo_reportado_usd"] == Decimal("0.00123457") and e["estado"] == "ok" and e["version_tarifa"] == "2026-12"
    assert e["metadatos"]["generation_id"] == "gen-1" and e["metadatos"]["modelo_devuelto"] == "x/y-2" and "api_key" not in str(e).lower()
    assert ct006.validar_evento(e) == []  # el esquema de referencia de P2 lo aceptaría


def test_peticion_http_confirmada_solo_si_la_peticion_salio():
    ok = op.evento_resultado(_consumo(), request_id="ai-x-1", cotizacion_id="COT-1", grupo_id="g", proveedor=PROV_REAL, fecha=FECHA)
    http_502 = op.evento_resultado(_consumo(estado="error_servidor", tokens_entrada=None, tokens_salida=None, costo_reportado_usd=None), request_id="ai-x-1",
                                   cotizacion_id="COT-1", grupo_id="g", proveedor=PROV_REAL, fecha=FECHA)
    antes_del_envio = ErrorProveedor("conexion", "x", _consumo(estado="error_conexion", imagenes=0, tokens_entrada=None, tokens_salida=None, costo_reportado_usd=None),
                                     simulado=False)
    previo = op.evento_desde_error(antes_del_envio, request_id="ai-x-1", cotizacion_id="COT-1", grupo_id="g", proveedor=PROV_REAL, fecha=FECHA)
    assert ok["metadatos"]["peticion_http_confirmada"] is True and http_502["metadatos"]["peticion_http_confirmada"] is True
    assert previo["metadatos"]["peticion_http_confirmada"] is False and previo["estado"] == "error_conexion"


def test_el_evento_mock_es_simulado_con_ceros_del_proveedor_y_valida():
    from app.ai_agents import ct006
    from app.ai_agents.providers import MockProvider
    from app.ai_agents.schemas.analisis import SolicitudAnalisis

    consumo = MockProvider().analizar(SolicitudAnalisis(cotizacion_id="COT-1", grupo_id="g")).consumo
    e = op.evento_resultado(consumo, request_id="ai-x-1", cotizacion_id="COT-" + "A" * 26, grupo_id="g", proveedor=PROV_MOCK, fecha=FECHA)
    assert e["simulado"] is True and e["proveedor"] == "mock" and e["metadatos"]["peticion_http_confirmada"] is False
    assert ct006.validar_evento(e) == []


def test_la_reserva_es_una_llamada_desconocida_con_costos_null_e_identidad_igual_a_la_del_resultado():
    r = op.evento_reserva(request_id="ai-x-1", cotizacion_id="COT-" + "A" * 26, grupo_id="g", proveedor=PROV_REAL, fecha=FECHA)
    f = op.evento_resultado(_consumo(), request_id="ai-x-1", cotizacion_id="COT-" + "A" * 26, grupo_id="g", proveedor=PROV_REAL, fecha=FECHA)
    assert r["estado"] == "resultado_desconocido" and all(r.get(c) is None for c in ("tokens_entrada", "costo_estimado_usd", "costo_reportado_usd"))
    assert all(r[c] == f[c] for c in ("cotizacion_id", "empresa_id", "grupo_id", "simulado", "proveedor", "modelo"))  # P2 exige misma identidad para completarla


def test_un_error_con_consumo_conserva_lo_informado_y_sin_consumo_queda_desconocido():
    con = ErrorProveedor("cuota", "x", _consumo(estado="error_cuota", tokens_entrada=None, tokens_salida=None, costo_reportado_usd=None, imagenes=0), simulado=False)
    e = op.evento_desde_error(con, request_id="ai-x-1", cotizacion_id="COT-1", grupo_id="g", proveedor=PROV_REAL, fecha=FECHA)
    assert e["estado"] == "error_cuota" and e["tokens_entrada"] is None and e["costo_reportado_usd"] is None
    sin = ErrorProveedor("timeout", "x", None, simulado=False)
    e = op.evento_desde_error(sin, request_id="ai-x-1", cotizacion_id="COT-1", grupo_id="g", proveedor=PROV_REAL, fecha=FECHA)
    assert e["estado"] == "error_timeout" and e.get("tokens_entrada") is None and e.get("costo_estimado_usd") is None and e["simulado"] is False
    assert op.evento_desde_error(ErrorProveedor("conexion", "x", None, simulado=True), request_id="r", cotizacion_id="C", grupo_id="g", proveedor=PROV_MOCK, fecha=FECHA) is None


def test_el_request_id_es_estable_y_cabe_en_p2():
    base = op.nuevo_request_id()
    assert op.request_id_consumo(base, 2) == f"{base}-2" and len(op.request_id_consumo(base)) < 100 and base != op.nuevo_request_id() and base.startswith("ai-")


# --- ids del servidor ----------------------------------------------------------------------------------------------------------------------


def _estado(objs, acciones=()):
    e = evid.nuevo_estado("COT-1", "g")
    return e.model_copy(update={"inventario": [ObjetoInventario(id=i, nombre=f"Objeto {i}", grupo_id="g") for i in objs],
                                "acciones": [AccionRequerida(id=a, objeto_id=objs[0] if objs else None, grupo_id="g", tipo=TipoAccion.CONFIRMAR_PESO, pregunta="¿Peso?",
                                                             metodos_permitidos=[MetodoRespuesta.DESCRIPCION]) for a in acciones]})


def test_los_ids_nuevos_se_emparejan_por_orden_con_los_que_asigno_p2():
    mapa = op.mapa_de_ids_nuevos(["obj-001", "obj-002", "obj-003"], {"obj-001"}, ["obj-001", "obj-009", "obj-010"])
    assert mapa == {"obj-002": "obj-009", "obj-003": "obj-010"}
    assert op.mapa_de_ids_nuevos(["obj-100", "obj-101"], set(), ["obj-103", "obj-102"]) == {"obj-100": "obj-102", "obj-101": "obj-103"}  # por número, no por texto
    with pytest.raises(op.ErrorOperacion):
        op.mapa_de_ids_nuevos(["obj-001", "obj-002"], set(), ["obj-005"])


def test_remapear_reescribe_todos_los_ids_en_una_sola_pasada_sin_cadenas():
    e = _estado(["obj-001", "obj-002"], ["act-001"])
    e = e.model_copy(update={"datos_usuario": {"obj-001": ["peso"]}, "notas": ["Ver obj-002 y act-001; objeto obj-0019 no cambia"]})
    nuevo = op.remapear_ids(e, {"obj-001": "obj-002", "obj-002": "obj-003", "act-001": "act-007"})  # intercambio: una cadena sería incorrecta
    assert [o.id for o in nuevo.inventario] == ["obj-002", "obj-003"] and nuevo.acciones[0].id == "act-007" and nuevo.acciones[0].objeto_id == "obj-002"
    assert list(nuevo.datos_usuario) == ["obj-002"] and nuevo.notas == ["Ver obj-003 y act-007; objeto obj-0019 no cambia"]
    assert op.remapear_ids(e, {}) is e and op.remapear_ids(e, {"obj-001": "obj-001"}) is e


# --- orquestación con un repositorio en memoria ---------------------------------------------------------------------------------------------


def _jpeg() -> bytes:
    import io

    from PIL import Image

    b = io.BytesIO()
    Image.new("RGB", (32, 24), (10, 20, 30)).save(b, "JPEG")
    return b.getvalue()


@dataclass
class _Reserva:
    operacion_id: int
    request_id: str
    intento: int
    estado: evid.EstadoGrupo
    tipo_servicio: str
    llamadas_reservadas: int
    proveedor: op.ProveedorElegido
    sha256: str
    accion_id: str | None
    clave: str


class RepoMemoria:
    """Cumple el protocolo del repositorio sin base de datos: guarda lo que el servicio le entrega para verificar el orden y los datos."""

    def __init__(self, reproduccion=None, falla_reserva: op.ErrorOperacion | None = None):
        self.eventos: list[str] = []
        self.reproduccion, self.falla_reserva = reproduccion, falla_reserva
        self.reserva_args: dict = {}
        self.final: dict = {}

    def verificar_cotizacion(self, cotizacion_id):
        self.eventos.append("verificar")

    def reservar(self, **kw):
        self.eventos.append("reservar")
        self.reserva_args = kw
        if self.falla_reserva:
            raise self.falla_reserva
        if self.reproduccion:
            return self.reproduccion
        return _Reserva(1, "ai-1", 1, evid.nuevo_estado(kw["cotizacion_id"], kw["grupo_id"]), "mudanza", kw["llamadas"], kw["proveedor"], kw["sha256"], kw["accion_id"], kw["clave"])

    def marcar_en_curso(self, reserva, cot, grupo):
        self.eventos.append("en_curso")

    def finalizar_exito(self, reserva, cot, grupo, resultado, consumo, intento_llamada):
        self.eventos.append("exito")
        self.final = {"resultado": resultado, "consumo": consumo, "intento_llamada": intento_llamada}
        return "FINAL"

    def finalizar_fallo(self, reserva, cot, grupo, **kw):
        self.eventos.append("fallo")
        self.final = kw
        return "FALLO"


def correr(repo, **kw):
    p = servicio.Peticion(cotizacion_id=kw.get("cot", "COT-" + "A" * 26), grupo_id=kw.get("grupo", "sala"), accion_id=kw.get("accion"), clave=kw.get("clave", "clave-0001-abc"),
                          datos=kw.get("datos", _jpeg()))
    return asyncio.run(servicio.analizar(repo, None, p, herramientas_fabrica=lambda: FakeBackendTools()))


def test_el_orden_es_validar_reservar_marcar_proveedor_y_finalizar():
    repo = RepoMemoria()
    assert correr(repo) == "FINAL" and repo.eventos == ["verificar", "reservar", "en_curso", "exito"]
    k = repo.reserva_args
    assert k["llamadas"] == 0 and k["tope_llamadas"] == 6 and k["proveedor"].simulado and k["sha256"] == hashlib.sha256(_jpeg()).hexdigest()
    assert k["huella"] == op.huella("COT-" + "A" * 26, "sala", None, k["sha256"]) and k["clave"] == "clave-0001-abc"
    assert repo.final["resultado"].resultado.intento == 1 and repo.final["consumo"].simulado is True


def test_una_reproduccion_no_ejecuta_ni_marca_nada():
    sentinela = object()
    repo = RepoMemoria(reproduccion=sentinela)
    assert correr(repo) is sentinela and repo.eventos == ["verificar", "reservar"]


def test_si_reservar_falla_no_se_contacta_al_proveedor(monkeypatch):
    llamadas = []
    from app.ai_agents.providers import MockProvider

    original = MockProvider.analizar
    monkeypatch.setattr(MockProvider, "analizar", lambda self, s: llamadas.append(1) or original(self, s))
    repo = RepoMemoria(falla_reserva=op.ErrorOperacion(409, "limite_de_fotos", "tercera"))
    with pytest.raises(op.ErrorOperacion) as exc:
        correr(repo)
    assert exc.value.codigo == "limite_de_fotos" and llamadas == [] and repo.eventos == ["verificar", "reservar"]


@pytest.mark.parametrize("datos,codigo,status", [(b"", "imagen_vacia", 422), (b"texto", "imagen_formato_no_admitido", 422), (_jpeg()[:60] + b"\x00" * 10, "imagen_corrupta", 422)])
def test_una_imagen_invalida_se_rechaza_sin_reservar_nada(datos, codigo, status):
    repo = RepoMemoria()
    with pytest.raises(op.ErrorOperacion) as exc:
        correr(repo, datos=datos)
    assert (exc.value.codigo, exc.value.status) == (codigo, status) and "reservar" not in repo.eventos


def test_sin_clave_se_genera_una_distinta_en_cada_peticion():
    a, b = RepoMemoria(), RepoMemoria()
    p = lambda: servicio.Peticion("COT-1", "g", None, None, _jpeg())  # noqa: E731
    for repo in (a, b):
        asyncio.run(servicio.analizar(repo, None, p(), herramientas_fabrica=lambda: FakeBackendTools()))
    assert a.reserva_args["clave"].startswith("auto-") and a.reserva_args["clave"] != b.reserva_args["clave"]


def test_un_error_del_proveedor_mock_es_un_fallo_tecnico_con_su_http(monkeypatch):
    monkeypatch.setenv("AI_MOCK_SCENARIO", "error_conexion")
    repo = RepoMemoria()
    assert correr(repo) == "FALLO" and repo.eventos[-2:] == ["en_curso", "fallo"]
    f = repo.final
    assert f["codigo"] == "proveedor_conexion" and f["http_status"] == 503 and f["desconocido"] is False and f["llamadas_realizadas"] == 0
    assert f["evento"]["simulado"] is True and f["evento"]["estado"] == "error_conexion"


def test_escenario_mock_invalido_es_error_de_configuracion(monkeypatch):
    monkeypatch.setenv("AI_MOCK_SCENARIO", "no_existe")
    with pytest.raises(op.ErrorOperacion) as exc:
        correr(RepoMemoria())
    assert exc.value.status == 503 and exc.value.codigo == "configuracion_invalida"


def test_un_error_inesperado_tras_el_proveedor_se_registra_como_fallo_sin_filtrar_detalles(monkeypatch):
    monkeypatch.setattr(evid, "incorporar_toma", lambda *a, **k: (_ for _ in ()).throw(ValueError("secreto interno")))
    repo = RepoMemoria()
    assert correr(repo) == "FALLO"
    assert repo.final["codigo"] == "error_interno" and "secreto" not in repo.final["mensaje"] and repo.final["evento"] is not None  # su consumo no se pierde


def test_proveedor_real_sin_clave_falla_antes_de_validar_la_cotizacion(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "openrouter")
    monkeypatch.setenv("AI_LAB_REAL_ENABLED", "true")
    repo = RepoMemoria()
    with pytest.raises(op.ErrorOperacion) as exc:
        correr(repo)
    assert exc.value.codigo == "credenciales_ausentes" and repo.eventos == []  # nada se tocó: tampoco hay respaldo a Mock


def test_proveedor_real_reserva_llamadas_y_los_limites_de_tasa_y_concurrencia_se_aplican(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "openrouter")
    monkeypatch.setenv("OPENROUTER_API_KEY", "valor-ficticio")
    monkeypatch.setenv("AI_LAB_REAL_ENABLED", "true")
    monkeypatch.setenv("AI_MAX_CONCURRENT_REQUESTS", "1")
    servicio.CONTROLES.concurrencia.en_curso = 1  # ya hay un análisis real en curso
    try:
        repo = RepoMemoria()
        with pytest.raises(op.ErrorOperacion) as exc:
            correr(repo)
        assert exc.value.status == 429 and exc.value.codigo == "ocupado" and "reservar" not in repo.eventos
    finally:
        servicio.CONTROLES.concurrencia.en_curso = 0


def test_la_ruta_y_el_alias_estan_en_el_router_sin_importar_sqlalchemy():
    import ast
    from pathlib import Path

    fuente = (Path(servicio.__file__).parent / "router.py").read_text()
    assert '"/cotizaciones/{cotizacion_id}/analizar"' in fuente and '("imagen", "fotos")' in fuente
    arbol = ast.parse((Path(servicio.__file__).parent / "operacion.py").read_text())
    importados = {n.module for n in ast.walk(arbol) if isinstance(n, ast.ImportFrom) and n.module} | {a.name for n in ast.walk(arbol) if isinstance(n, ast.Import) for a in n.names}
    assert not any(m.startswith(("sqlalchemy", "fastapi")) for m in importados)
