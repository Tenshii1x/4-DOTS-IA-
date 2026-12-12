"""AI-009.A: `POST /api/ai/cotizaciones/{id}/analizar` contra PostgreSQL REAL (catálogo y tablas de P2), SIN llamadas externas.

NO forman parte de la suite aislada. Se ejecutan en el contenedor del backend:

    docker compose exec backend python -m pytest app/ai_agents/tests_postgres/test_endpoint_analizar.py -q -rs -p no:cacheprovider

Aislamiento: estas pruebas CONFIRMAN transacciones (el servicio hace commit, como en producción), así que cada prueba crea sus PROPIAS
cotizaciones y al terminar borra únicamente esas (y su consumo): nunca toca cotizaciones del equipo. El proveedor real se sustituye por un
doble (`DobleOpenRouter`): jamás hay red ni claves reales. Si la base no responde o no tiene el catálogo, se omiten con el motivo.
"""

import io
import threading
import time
from decimal import Decimal

import pytest

pytest.importorskip("sqlalchemy", reason="SQLAlchemy no está instalado: ejecuta estas pruebas en el contenedor del backend")

from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402
from sqlalchemy import delete, func, select, text, update  # noqa: E402

from app.ai_agents import evidencia as evid  # noqa: E402
from app.ai_agents import operacion as op  # noqa: E402
from app.ai_agents import servicio  # noqa: E402
from app.ai_agents.enriquecimiento import AdaptadorCatalogoP2, CatalogoNoDisponible  # noqa: E402
from app.ai_agents.persistencia.modelos import AIEstadoGrupo, AIOperacion  # noqa: E402
from app.ai_agents.persistencia.repositorio import Repositorio  # noqa: E402
from app.ai_agents.providers import ErrorProveedor, MockProvider  # noqa: E402
from app.ai_agents.schemas.analisis import ConsumoProveedor, Deteccion, MetaEjecucion, RespuestaProvider  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import ConsumoIA, Cotizacion, Grupo, InventarioItem  # noqa: E402
from app.schemas.contrato import ObjetoInventario, OrigenDato, ResultadoAnalisis  # noqa: E402

TRASLADO = {"origen": "Origen 1", "destino": "Destino 2", "piso_origen": 0, "piso_destino": 1, "elevador_origen": False, "elevador_destino": False, "acceso": "normal"}


META = {"request_id", "simulado", "proveedor", "modelo"}


def analisis_foto(cuerpo: dict):
    """Contrato unificado (INT-002): el `ResultadoAnalisis` original sin campos de más ni de menos MÁS `request_id`, `simulado`, `proveedor` y `modelo`."""
    from app.schemas.cotizacion import AnalisisFoto

    assert META <= set(cuerpo)
    original = ResultadoAnalisis.model_validate({k: v for k, v in cuerpo.items() if k not in META})
    unificado = AnalisisFoto.model_validate(cuerpo)
    assert unificado.model_dump(exclude=META) == original.model_dump()
    return unificado


def jpeg(n: int, ruido: bool = False) -> bytes:
    """Una fotografía válida y DISTINTA para cada `n` (otro contenido ⇒ otro sha256). `ruido`: imagen que no se comprime (para truncarla de verdad)."""
    img = Image.effect_noise((160, 120), 60).convert("RGB") if ruido else Image.new("RGB", (64, 48), (n % 256, (n * 7) % 256, (n * 13) % 256))
    img.putpixel((n % 64, (n // 64) % 48), (255, 255, 255))
    salida = io.BytesIO()
    img.save(salida, "JPEG")
    return salida.getvalue()


@pytest.fixture(autouse=True)
def entorno(monkeypatch):
    """Nada del entorno real: proveedor Mock, sin clave y sin escenario forzado (cada prueba lo cambia si lo necesita)."""
    for variable in ("AI_PROVIDER", "AI_LAB_REAL_ENABLED", "OPENROUTER_API_KEY", "AI_MOCK_SCENARIO", "AI_MAX_CALLS_PER_QUOTE", "AI_MAX_RETRIES", "AI_MAX_CONCURRENT_REQUESTS"):
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setenv("AI_PROVIDER", "mock")
    servicio.CONTROLES.reiniciar() if hasattr(servicio.CONTROLES, "reiniciar") else None


@pytest.fixture
def cliente():
    try:
        with SessionLocal() as db:
            if db.scalar(text("select count(*) from catalogo_items where activo")) == 0:
                pytest.skip("El catálogo está vacío: carga las seeds (P2) antes de probar")
            db.scalar(text("select 1 from ai_operaciones limit 1"))
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"PostgreSQL no disponible o sin migrar (alembic upgrade head): {type(exc).__name__}")
    with TestClient(app) as c:
        yield c


@pytest.fixture
def cotizaciones_propias(cliente):
    """`crear()` devuelve un código nuevo; al terminar se borran SOLO las cotizaciones creadas aquí (y su consumo)."""
    creadas: list[str] = []

    def crear() -> str:
        r = cliente.post("/api/cotizaciones", json={"tipo_servicio": "mudanza", "traslado": TRASLADO})
        assert r.status_code == 201, r.text
        creadas.append(r.json()["cotizacion_id"])
        return creadas[-1]

    yield crear
    with SessionLocal() as db:
        ids = list(db.scalars(select(Cotizacion.id).where(Cotizacion.codigo.in_(creadas))))
        db.execute(delete(ConsumoIA).where(ConsumoIA.cotizacion_id.in_(ids)))
        db.execute(delete(Cotizacion).where(Cotizacion.id.in_(ids)))  # ON DELETE CASCADE: grupos, inventario, acciones y tablas ai_*
        db.commit()


@pytest.fixture
def contador_proveedor(monkeypatch):
    """Cuenta cuántas veces se llega al proveedor Mock (la prueba de «no se vuelve a llamar»)."""
    llamadas: list[str] = []
    original = MockProvider.analizar

    def contado(self, solicitud):
        llamadas.append(solicitud.escenario or "defecto")
        return original(self, solicitud)

    monkeypatch.setattr(MockProvider, "analizar", contado)
    return llamadas


def enviar(c, cot, grupo, imagen, *, clave=None, accion=None, extra=None, cabeceras=None, campo="imagen"):
    datos = {"grupo_id": grupo, **({"accion_id": accion} if accion else {}), **(extra or {})}
    h = dict(cabeceras or {})
    if clave:
        h["Idempotency-Key"] = h["X-Client-Action-ID"] = clave
    return c.post(f"/api/ai/cotizaciones/{cot}/analizar", data=datos, files={campo: ("foto.jpg", imagen, "image/jpeg")}, headers=h)


def estado_p2(c, cot):
    return c.get(f"/api/cotizaciones/{cot}/estado").json()


def contar(modelo, **filtros):
    with SessionLocal() as db:
        consulta = select(func.count()).select_from(modelo)
        for k, v in filtros.items():
            consulta = consulta.where(getattr(modelo, k) == v)
        return db.scalar(consulta)


def id_interno(cot_codigo):
    with SessionLocal() as db:
        return db.scalar(select(Cotizacion.id).where(Cotizacion.codigo == cot_codigo))


def eventos(cot_codigo):
    with SessionLocal() as db:
        return list(db.scalars(select(ConsumoIA).where(ConsumoIA.cotizacion_id == id_interno(cot_codigo)).order_by(ConsumoIA.id)))


# --- primera fotografía ------------------------------------------------------------------------------------------------------------------


def test_primera_fotografia_devuelve_el_contrato_y_persiste_en_postgresql(cliente, cotizaciones_propias, contador_proveedor):
    cot = cotizaciones_propias()
    r = enviar(cliente, cot, "sala-01", jpeg(1), clave="clave-0001-aaaa")
    assert r.status_code == 200, r.text
    resultado = analisis_foto(r.json())  # el contrato de P2, sin campos de más ni de menos
    assert (resultado.cotizacion_id, resultado.grupo_id, resultado.intento, resultado.calidad.value) == (cot, "sala-01", 1, "ok")
    assert r.headers["x-simulado"] == "true" and r.headers["x-fotos-usadas"] == "1" and r.headers["x-fotos-restantes"] == "1"
    assert contador_proveedor == ["defecto"]
    # Catálogo REAL de P2 aunque el proveedor sea Mock
    por_nombre = {o.nombre: o for o in resultado.objetos}
    sofa = por_nombre["Sofá de tres plazas"]
    assert sofa.catalogo_id == "sofa-3-plazas" and sofa.origen_medidas is OrigenDato.CATALOGO and sofa.origen_peso is OrigenDato.CATALOGO
    assert all(o.id and o.id.startswith("obj-") for o in resultado.objetos) and all(a.id.startswith("act-") for a in resultado.acciones_requeridas)
    # Lo que devolvió es lo que quedó guardado (fuente de verdad: PostgreSQL)
    guardado = estado_p2(cliente, cot)
    assert [o["id"] for o in guardado["inventario"]] == [o.id for o in resultado.objetos]
    assert {a["id"] for a in guardado["acciones_pendientes"]} == {a.id for a in resultado.acciones_requeridas}
    assert guardado["grupos"][0]["intentos_usuario"] == 1 and guardado["estado"] == resultado.estado.value


def test_cuatro_cajas_cerradas_quedan_con_peso_desconocido_y_piden_contenido(cliente, cotizaciones_propias):
    cot = cotizaciones_propias()
    r = analisis_foto(enviar(cliente, cot, "g1", jpeg(2)).json())
    cajas = next(o for o in r.objetos if o.nombre == "Caja cerrada")
    assert cajas.cantidad == 5 and cajas.peso_unitario_kg is None and cajas.origen_peso is OrigenDato.DESCONOCIDO and cajas.requiere_revision
    pregunta = next(a for a in r.acciones_requeridas if a.objeto_id == cajas.id)
    assert pregunta.tipo.value == "confirmar_contenido" and pregunta.bloquea_cotizacion


def test_el_cliente_no_puede_elegir_proveedor_modelo_escenario_ni_intento(cliente, cotizaciones_propias, contador_proveedor):
    cot = cotizaciones_propias()
    extra = {"proveedor": "openrouter", "modelo": "openai/gpt-5", "escenario": "error_conexion", "intento": "2", "estado": "completed", "confirmar_real": "true"}
    r = enviar(cliente, cot, "g1", jpeg(3), extra=extra)
    assert r.status_code == 200 and r.json()["intento"] == 1 and r.headers["x-simulado"] == "true"
    assert contador_proveedor == ["defecto"]  # el escenario lo decide el servidor, no el formulario


def test_el_alias_fotos_del_frontend_actual_se_acepta(cliente, cotizaciones_propias):
    cot = cotizaciones_propias()
    r = enviar(cliente, cot, "g1", jpeg(4), campo="fotos", clave="clave-fotos-01")
    assert r.status_code == 200 and r.json()["intento"] == 1


# --- validaciones previas ---------------------------------------------------------------------------------------------------------------


def test_cotizacion_inexistente_es_404_y_no_se_crea_nada(cliente, contador_proveedor):
    r = enviar(cliente, "COT-NOEXISTE00000000000000000", "g1", jpeg(5))
    assert r.status_code == 404 and r.json()["error"]["codigo"] == "cotizacion_no_encontrada" and contador_proveedor == []


@pytest.mark.parametrize("estado", ["completed", "calculating"])
def test_cotizacion_cerrada_es_409_antes_de_llamar_al_proveedor(cliente, cotizaciones_propias, contador_proveedor, estado):
    cot = cotizaciones_propias()
    with SessionLocal() as db:
        db.execute(update(Cotizacion).where(Cotizacion.codigo == cot).values(estado=estado))
        db.commit()
    r = enviar(cliente, cot, "g1", jpeg(6))
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "estado_incompatible" and contador_proveedor == []
    assert contar(AIOperacion, cotizacion_id=id_interno(cot)) == 0


@pytest.mark.parametrize("datos,codigo", [(b"", "imagen_vacia"), (b"esto no es una imagen", "imagen_formato_no_admitido"), (jpeg(7, ruido=True)[:3000], "imagen_corrupta")],
                         ids=["vacia", "no_es_imagen", "truncada"])
def test_imagen_vacia_invalida_o_corrupta_es_422_y_no_cuenta_como_fotografia(cliente, cotizaciones_propias, contador_proveedor, datos, codigo):
    cot = cotizaciones_propias()
    r = enviar(cliente, cot, "g1", datos)
    assert r.status_code == 422 and r.json()["error"]["codigo"] == codigo and contador_proveedor == []
    assert contar(AIOperacion, cotizacion_id=id_interno(cot)) == 0 and contar(Grupo, cotizacion_id=id_interno(cot)) == 0


def test_faltan_campos_y_archivos_de_mas(cliente, cotizaciones_propias):
    cot = cotizaciones_propias()
    assert cliente.post(f"/api/ai/cotizaciones/{cot}/analizar", data={"grupo_id": "g"}).status_code == 422
    assert cliente.post(f"/api/ai/cotizaciones/{cot}/analizar", files={"imagen": ("f.jpg", jpeg(8), "image/jpeg")}).status_code == 422
    dos = [("imagen", ("a.jpg", jpeg(9), "image/jpeg")), ("imagen", ("b.jpg", jpeg(10), "image/jpeg"))]
    r = cliente.post(f"/api/ai/cotizaciones/{cot}/analizar", data={"grupo_id": "g"}, files=dos)
    assert r.status_code == 422 and r.json()["error"]["codigo"] == "imagen_requerida"


def test_accion_id_debe_ser_de_esa_cotizacion_y_grupo_y_admitir_fotografia(cliente, cotizaciones_propias, contador_proveedor):
    cot, otra = cotizaciones_propias(), cotizaciones_propias()
    r1 = analisis_foto(enviar(cliente, cot, "sala", jpeg(11)).json())
    ajena = r1.acciones_requeridas[0].id
    for c, g, a in [(cot, "sala", "act-999"), (otra, "sala", ajena), (cot, "otro-grupo", ajena)]:
        r = enviar(cliente, c, g, jpeg(12), accion=a)
        assert r.status_code == 422 and r.json()["error"]["codigo"] == "accion_invalida", (c, g, a, r.text)
    assert len(contador_proveedor) == 1  # ninguna de las inválidas llegó al proveedor
    assert estado_p2(cliente, cot)["grupos"][0]["intentos_usuario"] == 1


# --- segunda fotografía, límites ------------------------------------------------------------------------------------------------------


def test_segunda_fotografia_consolida_el_inventario_del_grupo(cliente, cotizaciones_propias, monkeypatch):
    cot = cotizaciones_propias()
    r1 = analisis_foto(enviar(cliente, cot, "sala-01", jpeg(20), clave="clave-foto-001").json())
    monkeypatch.setenv("AI_MOCK_SCENARIO", "sala_cajas_toma2_contenido")
    r2 = enviar(cliente, cot, "sala-01", jpeg(21), clave="clave-foto-002")
    assert r2.status_code == 200, r2.text
    r2 = analisis_foto(r2.json())
    assert r2.intento == 2 and r2.cotizacion_id == cot and r2.grupo_id == "sala-01"
    assert r2.estado.value in ("awaiting_information", "awaiting_confirmation")
    assert sum(o.cantidad for o in r2.objetos) == 8  # el escenario de referencia del contrato (§4.3): 3 + 2 + 2 + 1, no 13
    assert next(o for o in r2.objetos if o.nombre.startswith("Sofá")).id == next(o for o in r1.objetos if o.nombre.startswith("Sofá")).id  # conserva ids
    cajas = next(o for o in r2.objetos if o.nombre == "Caja cerrada")  # AI-007: el contenido de las cajas NO se reparte solo: se pregunta
    assert cajas.cantidad == 5 and cajas.contenido is None and cajas.peso_unitario_kg is None
    pregunta = next(a for a in r2.acciones_requeridas if a.tipo.value == "confirmar_contenido")
    assert "ropa ×2" in pregunta.pregunta and "libros ×2" in pregunta.pregunta
    assert contar(InventarioItem, cotizacion_id=id_interno(cot)) == len(r2.objetos)  # sin duplicar inventario
    g = estado_p2(cliente, cot)["grupos"][0]
    assert g["intentos_usuario"] == 2 and g["intentos_restantes"] == 0


def test_la_tercera_fotografia_del_grupo_se_rechaza_antes_del_proveedor(cliente, cotizaciones_propias, contador_proveedor):
    cot = cotizaciones_propias()
    for n in (30, 31):
        assert enviar(cliente, cot, "sala", jpeg(n)).status_code == 200
    antes = len(contador_proveedor)
    r = enviar(cliente, cot, "sala", jpeg(32))
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "limite_de_fotos" and len(contador_proveedor) == antes
    assert estado_p2(cliente, cot)["grupos"][0]["intentos_usuario"] == 2


def test_seis_fotografias_en_tres_grupos_y_la_septima_se_rechaza_aunque_cambie_el_grupo(cliente, cotizaciones_propias, contador_proveedor):
    cot = cotizaciones_propias()
    n = 40
    for grupo in ("a", "b", "c"):
        for _ in range(2):
            n += 1
            assert enviar(cliente, cot, grupo, jpeg(n)).status_code == 200
    antes = len(contador_proveedor)
    for grupo in ("a", "d", "nuevo-grupo-sin-usar"):  # cambiar de grupo NO reinicia el límite de la cotización
        r = enviar(cliente, cot, grupo, jpeg(n := n + 1))
        assert r.status_code == 409 and r.json()["error"]["codigo"] in ("limite_fotos_cotizacion", "limite_de_fotos"), r.text
    assert len(contador_proveedor) == antes
    assert sum(g["intentos_usuario"] for g in estado_p2(cliente, cot)["grupos"]) == 6
    assert contar(Grupo, cotizacion_id=id_interno(cot)) == 3  # el grupo rechazado no quedó creado


def test_la_misma_fotografia_en_el_grupo_no_cuenta_dos_veces(cliente, cotizaciones_propias, contador_proveedor):
    cot = cotizaciones_propias()
    assert enviar(cliente, cot, "g", jpeg(50)).status_code == 200
    r = enviar(cliente, cot, "g", jpeg(50))  # misma imagen, sin clave
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "foto_ya_analizada" and len(contador_proveedor) == 1
    assert estado_p2(cliente, cot)["grupos"][0]["intentos_usuario"] == 1


# --- idempotencia -------------------------------------------------------------------------------------------------------------------------


def test_repetir_la_peticion_con_la_misma_clave_devuelve_lo_guardado_sin_efectos(cliente, cotizaciones_propias, contador_proveedor):
    cot = cotizaciones_propias()
    r1 = enviar(cliente, cot, "g", jpeg(60), clave="clave-idem-0001")
    r2 = enviar(cliente, cot, "g", jpeg(60), clave="clave-idem-0001")
    r3 = enviar(cliente, cot, "g", jpeg(60), clave="clave-idem-0001")
    assert r1.status_code == r2.status_code == r3.status_code == 200 and r1.json() == r2.json() == r3.json()
    assert "idempotent-replayed" not in r1.headers and r2.headers["idempotent-replayed"] == "true"
    assert len(contador_proveedor) == 1  # ni otra llamada al proveedor
    assert len(eventos(cot)) == 1  # ni otro consumo
    assert estado_p2(cliente, cot)["grupos"][0]["intentos_usuario"] == 1  # ni otra fotografía
    assert contar(InventarioItem, cotizacion_id=id_interno(cot)) == len(r1.json()["objetos"])  # ni objetos duplicados


def test_la_reproduccion_no_pisa_resultados_posteriores(cliente, cotizaciones_propias, monkeypatch):
    cot = cotizaciones_propias()
    r1 = enviar(cliente, cot, "g", jpeg(70), clave="clave-idem-0002")
    monkeypatch.setenv("AI_MOCK_SCENARIO", "sala_cajas_toma2_contenido")
    assert enviar(cliente, cot, "g", jpeg(71), clave="clave-idem-0003").status_code == 200
    inventario = estado_p2(cliente, cot)["inventario"]
    r1b = enviar(cliente, cot, "g", jpeg(70), clave="clave-idem-0002")
    assert r1b.json() == r1.json() and estado_p2(cliente, cot)["inventario"] == inventario  # devuelve LO GUARDADO de entonces; no toca el inventario actual


def test_la_misma_clave_con_otro_contenido_es_409(cliente, cotizaciones_propias, contador_proveedor):
    cot, otra = cotizaciones_propias(), cotizaciones_propias()
    assert enviar(cliente, cot, "g", jpeg(80), clave="clave-idem-0004").status_code == 200
    for r in (enviar(cliente, cot, "g", jpeg(81), clave="clave-idem-0004"),            # otra imagen
              enviar(cliente, cot, "otro", jpeg(80), clave="clave-idem-0004")):        # otro grupo
        assert r.status_code == 409 and r.json()["error"]["codigo"] == "clave_reutilizada"
    assert len(contador_proveedor) == 1
    assert enviar(cliente, otra, "g", jpeg(80), clave="clave-idem-0004").status_code == 200  # la clave vale por cotización


def test_cabeceras_de_idempotencia_inconsistentes_o_invalidas(cliente, cotizaciones_propias):
    cot = cotizaciones_propias()
    r = enviar(cliente, cot, "g", jpeg(82), cabeceras={"Idempotency-Key": "clave-aaaa-0001", "X-Client-Action-ID": "clave-bbbb-0002"})
    assert r.status_code == 422 and r.json()["error"]["codigo"] == "clave_inconsistente"
    assert enviar(cliente, cot, "g", jpeg(82), clave="corta").json()["error"]["codigo"] == "clave_invalida"


def test_solo_con_x_client_action_id_tambien_hay_idempotencia(cliente, cotizaciones_propias, contador_proveedor):
    cot = cotizaciones_propias()
    h = {"X-Client-Action-ID": "accion-cliente-01"}
    a, b = enviar(cliente, cot, "g", jpeg(83), cabeceras=h), enviar(cliente, cot, "g", jpeg(83), cabeceras=h)
    assert a.json() == b.json() and len(contador_proveedor) == 1


# --- concurrencia -----------------------------------------------------------------------------------------------------------------------


def _en_paralelo(tareas):
    resultados, barrera = [None] * len(tareas), threading.Barrier(len(tareas))

    def correr(i, tarea):
        barrera.wait()
        resultados[i] = tarea()

    hilos = [threading.Thread(target=correr, args=(i, t)) for i, t in enumerate(tareas)]
    [h.start() for h in hilos]
    [h.join() for h in hilos]
    return resultados


def test_veinte_peticiones_simultaneas_con_la_misma_clave_ejecutan_una_sola_vez(cliente, cotizaciones_propias, monkeypatch):
    cot = cotizaciones_propias()
    llamadas = []
    original = MockProvider.analizar

    def lento(self, s):
        llamadas.append(1)
        time.sleep(0.3)  # mantiene la operación «en curso» mientras llegan las demás
        return original(self, s)

    monkeypatch.setattr(MockProvider, "analizar", lento)
    resultados = _en_paralelo([lambda: enviar(cliente, cot, "g", jpeg(90), clave="clave-concu-0001") for _ in range(20)])
    codigos = sorted(r.status_code for r in resultados)
    assert len(llamadas) == 1 and codigos.count(200) >= 1 and set(codigos) <= {200, 409}
    for r in resultados:
        if r.status_code == 409:
            assert r.json()["error"]["codigo"] == "operacion_en_curso"
    assert estado_p2(cliente, cot)["grupos"][0]["intentos_usuario"] == 1 and len(eventos(cot)) == 1
    assert enviar(cliente, cot, "g", jpeg(90), clave="clave-concu-0001").status_code == 200  # ya terminó: se reproduce


def test_claves_distintas_en_el_mismo_grupo_a_la_vez_no_se_pisan(cliente, cotizaciones_propias, monkeypatch):
    cot = cotizaciones_propias()
    original = MockProvider.analizar
    monkeypatch.setattr(MockProvider, "analizar", lambda self, s: (time.sleep(0.3), original(self, s))[1])
    resultados = _en_paralelo([lambda i=i: enviar(cliente, cot, "g", jpeg(100 + i), clave=f"clave-grupo-{i:04d}") for i in range(6)])
    codigos = [r.status_code for r in resultados]
    assert codigos.count(200) <= 2 and set(codigos) <= {200, 409}  # el grupo admite 2 fotografías y una operación a la vez
    assert estado_p2(cliente, cot)["grupos"][0]["intentos_usuario"] == codigos.count(200)
    assert contar(AIOperacion, cotizacion_id=id_interno(cot), estado="completada") == codigos.count(200)


def test_ocho_grupos_simultaneos_nunca_pasan_de_seis_fotografias(cliente, cotizaciones_propias):
    cot = cotizaciones_propias()
    resultados = _en_paralelo([lambda i=i: enviar(cliente, cot, f"grupo-{i}", jpeg(200 + i), clave=f"clave-tope-{i:04d}") for i in range(8)])
    codigos = sorted(r.status_code for r in resultados)
    assert codigos == [200] * 6 + [409] * 2, codigos
    assert sum(g["intentos_usuario"] for g in estado_p2(cliente, cot)["grupos"]) == 6


# --- persistencia tras reinicio -------------------------------------------------------------------------------------------------------------


def test_el_estado_sobrevive_a_un_reinicio_del_backend(cliente, cotizaciones_propias, monkeypatch):
    cot = cotizaciones_propias()
    r1 = enviar(cliente, cot, "sala", jpeg(300), clave="clave-reinicio-1")
    from app.db import engine

    engine.dispose()  # todas las conexiones del «proceso» anterior desaparecen
    with TestClient(app) as nuevo:  # otro cliente/aplicación: nada queda en memoria
        monkeypatch.setenv("AI_MOCK_SCENARIO", "sala_cajas_toma2_contenido")
        r2 = enviar(nuevo, cot, "sala", jpeg(301), clave="clave-reinicio-2")
        assert r2.status_code == 200 and r2.json()["intento"] == 2
        assert sum(o["cantidad"] for o in r2.json()["objetos"]) == 8
        assert enviar(nuevo, cot, "sala", jpeg(300), clave="clave-reinicio-1").json() == r1.json()  # y la idempotencia también
    estado, pendientes = Repositorio(SessionLocal).estado_grupo(cot, "sala")
    assert estado is not None and len(estado.tomas) == 2 and pendientes == []


def _envejecer(cot, estado, minutos=10):
    with SessionLocal() as db:
        db.execute(text("update ai_operaciones set estado=:e, actualizado_en = now() - make_interval(mins => :m) where cotizacion_id=:c"),
                   {"e": estado, "m": minutos, "c": id_interno(cot)})
        db.commit()


def _morir_en_curso(cot, grupo, imagen, clave):
    """Reproduce un proceso que murió con la petición en vuelo: reserva y marca «en curso» (todo confirmado) y nunca termina."""
    from app.ai_agents.config import ConfigIA

    repo, cfg, sha = Repositorio(SessionLocal), ConfigIA.desde_entorno(), __import__("hashlib").sha256(imagen).hexdigest()
    prov = op.elegir_proveedor(cfg)
    reserva = repo.reservar(cotizacion_id=cot, grupo_id=grupo, accion_id=None, clave=clave, huella=op.huella(cot, grupo, None, sha), sha256=sha, proveedor=prov,
                            llamadas=op.llamadas_a_reservar(prov, cfg), tope_llamadas=cfg.max_llamadas_por_cotizacion, lease_s=op.lease_s(cfg))
    repo.marcar_en_curso(reserva, cot, grupo)
    return reserva


def test_una_operacion_interrumpida_con_resultado_desconocido_no_se_reenvia_sola(cliente, cotizaciones_propias, contador_proveedor):
    cot = cotizaciones_propias()
    _morir_en_curso(cot, "g", jpeg(310), "clave-caida-0001")
    assert estado_p2(cliente, cot)["grupos"][0]["estado"] == "analyzing"
    _envejecer(cot, "proveedor_en_curso")
    r = enviar(cliente, cot, "g", jpeg(310), clave="clave-caida-0001")
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "resultado_desconocido" and contador_proveedor == []  # NO se reenvía sola
    with SessionLocal() as db:
        assert db.scalar(select(AIOperacion.estado).where(AIOperacion.cotizacion_id == id_interno(cot))) == "resultado_desconocido"
    # La fotografía interrumpida se devolvió (un fallo técnico no es una toma) y quedó contada como fallo técnico
    g = estado_p2(cliente, cot)["grupos"][0]
    assert g["intentos_usuario"] == 0 and g["reintentos_tecnicos"] == 1 and g["estado"] == "failed"
    assert enviar(cliente, cot, "g", jpeg(310), clave="clave-caida-0001").status_code == 409  # y sigue desconocida; no se ejecuta nada
    assert contador_proveedor == []
    assert enviar(cliente, cot, "g", jpeg(311), clave="clave-caida-0002").status_code == 200  # con una clave NUEVA el usuario decide reintentar


def test_una_operacion_interrumpida_se_libera_al_llegar_otra_clave_del_mismo_grupo(cliente, cotizaciones_propias):
    cot = cotizaciones_propias()
    _morir_en_curso(cot, "g", jpeg(312), "clave-caida-0003")
    antes = enviar(cliente, cot, "g", jpeg(313), clave="clave-caida-0004")  # vigente: el grupo está ocupado
    assert antes.status_code == 409 and antes.json()["error"]["codigo"] == "grupo_ocupado"
    _envejecer(cot, "proveedor_en_curso")
    despues = enviar(cliente, cot, "g", jpeg(313), clave="clave-caida-0004")  # vencida: se libera y se procesa
    assert despues.status_code == 200 and despues.json()["intento"] == 1
    assert estado_p2(cliente, cot)["grupos"][0]["reintentos_tecnicos"] == 1


def test_una_operacion_reservada_que_nunca_contacto_al_proveedor_no_cuenta_como_desconocida(cliente, cotizaciones_propias):
    from app.ai_agents.config import ConfigIA

    cot = cotizaciones_propias()
    repo, cfg, imagen = Repositorio(SessionLocal), ConfigIA.desde_entorno(), jpeg(314)
    sha, prov = __import__("hashlib").sha256(imagen).hexdigest(), op.elegir_proveedor(cfg)
    repo.reservar(cotizacion_id=cot, grupo_id="g", accion_id=None, clave="clave-sinenv-001", huella=op.huella(cot, "g", None, sha), sha256=sha, proveedor=prov,
                  llamadas=0, tope_llamadas=6, lease_s=1)  # reservada y se cayó antes de contactar
    _envejecer(cot, "reservada")
    assert enviar(cliente, cot, "g", jpeg(315), clave="clave-sinenv-002").status_code == 200
    with SessionLocal() as db:
        fila = db.scalars(select(AIOperacion).where(AIOperacion.cotizacion_id == id_interno(cot), AIOperacion.clave == "clave-sinenv-001")).one()
        assert fila.estado == "fallida" and fila.codigo_error == "no_enviada" and fila.llamadas_realizadas == 0


def test_una_operacion_en_curso_vigente_bloquea_el_grupo_sin_reenviar(cliente, cotizaciones_propias, contador_proveedor):
    cot = cotizaciones_propias()
    _morir_en_curso(cot, "g", jpeg(320), "clave-vigente-01")
    r = enviar(cliente, cot, "g", jpeg(321), clave="clave-vigente-02")
    assert r.status_code == 409 and r.json()["error"]["codigo"] == "grupo_ocupado" and r.headers["retry-after"] and contador_proveedor == []
    assert enviar(cliente, cot, "g", jpeg(320), clave="clave-vigente-01").json()["error"]["codigo"] == "operacion_en_curso"
    assert enviar(cliente, cot, "g2", jpeg(322), clave="clave-vigente-03").status_code == 200  # otro grupo no se bloquea


# --- fallos técnicos ---------------------------------------------------------------------------------------------------------------------


def test_un_fallo_tecnico_no_consume_fotografia_y_el_tercero_pasa_a_revision_manual(cliente, cotizaciones_propias, contador_proveedor, monkeypatch):
    cot = cotizaciones_propias()
    monkeypatch.setenv("AI_MOCK_SCENARIO", "error_conexion")
    for n in (1, 2):
        r = enviar(cliente, cot, "g", jpeg(330 + n), clave=f"clave-fallo-{n:04d}")
        assert r.status_code == 503 and r.json()["error"]["codigo"] == "proveedor_conexion", r.text
        d = r.json()["error"]["detalles"]
        assert d["reintentos_tecnicos"] == n and d["fotos_usadas"] == 0 and d["fotos_restantes"] == 2 and d["estado"] == "failed"
    g = estado_p2(cliente, cot)["grupos"][0]
    assert g["intentos_usuario"] == 0 and g["reintentos_tecnicos"] == 2
    r = enviar(cliente, cot, "g", jpeg(333), clave="clave-fallo-0003")  # el tercero
    assert r.status_code == 200 and r.json()["estado"] == "manual_review" and "3" in r.json()["motivo"]
    assert estado_p2(cliente, cot)["grupos"][0]["estado"] == "manual_review"
    antes = len(contador_proveedor)
    r = enviar(cliente, cot, "g", jpeg(334), clave="clave-fallo-0004")  # ya no se acepta ni se llama al proveedor
    assert r.status_code == 429 and r.json()["error"]["codigo"] == "reintentos_agotados" and len(contador_proveedor) == antes
    assert [e.estado for e in eventos(cot)] == ["error_conexion"] * 3 and all(e.simulado for e in eventos(cot))


def test_los_fallos_tecnicos_no_cuentan_para_el_limite_de_seis_fotografias(cliente, cotizaciones_propias, monkeypatch):
    cot = cotizaciones_propias()
    monkeypatch.setenv("AI_MOCK_SCENARIO", "error_cuota")
    assert enviar(cliente, cot, "a", jpeg(340)).status_code == 429  # error_cuota → 429 del proveedor
    monkeypatch.delenv("AI_MOCK_SCENARIO")
    n = 340
    for grupo in ("a", "b", "c"):
        for _ in range(2):
            n += 1
            assert enviar(cliente, cot, grupo, jpeg(n)).status_code == 200


def test_un_error_inesperado_tras_el_proveedor_es_fallo_tecnico_y_no_filtra_detalles(cliente, cotizaciones_propias, monkeypatch):
    cot = cotizaciones_propias()

    def roto(*a, **k):
        raise ZeroDivisionError("detalle interno secreto")

    monkeypatch.setattr(evid, "incorporar_toma", roto)
    r = enviar(cliente, cot, "g", jpeg(350))
    assert r.status_code == 500 and "secreto" not in r.text and r.json()["error"]["codigo"] == "error_interno"
    assert estado_p2(cliente, cot)["grupos"][0]["intentos_usuario"] == 0 and len(eventos(cot)) == 1  # la llamada ya se había hecho: su consumo queda


# --- CT-006 ---------------------------------------------------------------------------------------------------------------------------------


def test_el_consumo_mock_queda_registrado_como_simulado_con_identificador_estable(cliente, cotizaciones_propias):
    cot = cotizaciones_propias()
    enviar(cliente, cot, "sala", jpeg(360), clave="clave-ct006-0001")
    (e,) = eventos(cot)
    import re

    assert re.fullmatch(r"ai-[0-9a-f]{24}-1", e.request_id) and e.simulado and e.proveedor == "mock" and e.modelo == "mock-v1" and e.estado == "ok" and e.grupo_id == "sala"
    assert e.tokens_entrada == 0 and e.costo_estimado_usd == Decimal(0) and e.costo_reportado_usd is None
    enviar(cliente, cot, "sala", jpeg(360), clave="clave-ct006-0001")  # repetir no duplica
    assert len(eventos(cot)) == 1


# --- OpenRouter con doble (sin red, sin claves reales) -----------------------------------------------------------------------------------------


class DobleOpenRouter:
    """Sustituye a `OpenRouterProvider`: no hay red. Cuenta llamadas y devuelve (o lanza) lo que la prueba indique."""

    llamadas: list[str] = []
    modo = "ok"
    retraso = 0.0

    def __init__(self, modelo, config, controles, *, request_id, cliente=None):
        self.modelo, self.request_id = modelo, request_id

    async def analizar_async(self, solicitud, imagen):
        import asyncio

        type(self).llamadas.append(self.request_id)
        if type(self).retraso:
            await asyncio.sleep(type(self).retraso)
        consumo = ConsumoProveedor(request_id=self.request_id, proveedor="openrouter", modelo=self.modelo, tokens_entrada=1200, tokens_salida=300,
                                   tokens_razonamiento=None, imagenes=1, costo_reportado_usd=Decimal("0.0012"), tokens_total=1500, latencia_ms=900, estado="ok",
                                   simulado=False, modelo_devuelto=self.modelo, generation_id="gen-test-1", evidencia_id=solicitud.evidencia_id)
        if type(self).modo == "timeout":
            raise ErrorProveedor("timeout", "tiempo agotado", None, simulado=False)
        if type(self).modo == "cuota":
            raise ErrorProveedor("cuota", "sin cuota", consumo.model_copy(update={"estado": "error_cuota", "costo_reportado_usd": None, "tokens_entrada": None,
                                                                              "tokens_salida": None, "tokens_total": None, "imagenes": 0}), simulado=False)
        meta = MetaEjecucion(simulado=False, proveedor="openrouter", modelo=self.modelo, escenario=None, request_id=self.request_id)
        return RespuestaProvider(detecciones=[Deteccion(nombre="Sofá de tres plazas", cantidad=1), Deteccion(nombre="Televisor", cantidad=1)], consumo=consumo, meta=meta)


@pytest.fixture
def real(monkeypatch):
    import app.ai_agents.providers.openrouter as modulo

    DobleOpenRouter.llamadas, DobleOpenRouter.modo, DobleOpenRouter.retraso = [], "ok", 0.0
    monkeypatch.setattr(modulo, "OpenRouterProvider", DobleOpenRouter)
    monkeypatch.setenv("AI_PROVIDER", "openrouter")
    monkeypatch.setenv("AI_LAB_REAL_ENABLED", "true")
    monkeypatch.setenv("OPENROUTER_API_KEY", "clave-falsa-de-prueba")  # valor ficticio: el doble jamás sale a la red
    return DobleOpenRouter


def test_sin_clave_el_proveedor_real_falla_sin_respaldo_silencioso_a_mock(cliente, cotizaciones_propias, real, monkeypatch, contador_proveedor):
    monkeypatch.delenv("OPENROUTER_API_KEY")
    cot = cotizaciones_propias()
    r = enviar(cliente, cot, "g", jpeg(400))
    assert r.status_code == 503 and r.json()["error"]["codigo"] == "credenciales_ausentes"
    assert contador_proveedor == [] and real.llamadas == [] and contar(AIOperacion, cotizacion_id=id_interno(cot)) == 0


def test_sin_el_interruptor_de_llamadas_reales_tampoco_se_usa_openrouter_ni_mock(cliente, cotizaciones_propias, real, monkeypatch, contador_proveedor):
    monkeypatch.delenv("AI_LAB_REAL_ENABLED")
    cot = cotizaciones_propias()
    r = enviar(cliente, cot, "g", jpeg(401))
    assert r.status_code == 503 and r.json()["error"]["codigo"] == "modo_real_deshabilitado" and real.llamadas == [] and contador_proveedor == []


def test_con_proveedor_real_el_consumo_es_real_y_el_catalogo_es_el_de_postgresql(cliente, cotizaciones_propias, real):
    cot = cotizaciones_propias()
    r = enviar(cliente, cot, "g", jpeg(410), clave="clave-real-0001")
    assert r.status_code == 200 and r.headers["x-simulado"] == "false", r.text
    assert {o["catalogo_id"] for o in r.json()["objetos"]} == {"sofa-3-plazas", "television"}
    (e,) = eventos(cot)
    assert not e.simulado and e.proveedor == "openrouter" and e.tokens_entrada == 1200 and e.costo_reportado_usd == Decimal("0.0012") and e.estado == "ok"
    assert e.request_id == f"{base_request_id(cot)}-1" and e.metadatos["generation_id"] == "gen-test-1"
    assert enviar(cliente, cot, "g", jpeg(410), clave="clave-real-0001").json() == r.json() and len(real.llamadas) == 1 and len(eventos(cot)) == 1


def base_request_id(cot):
    with SessionLocal() as db:
        return db.scalar(select(AIOperacion.request_id).where(AIOperacion.cotizacion_id == id_interno(cot)))


def test_tope_de_llamadas_reales_por_cotizacion_incluye_los_reintentos_y_se_rechaza_antes_del_proveedor(cliente, cotizaciones_propias, real, monkeypatch):
    monkeypatch.setenv("AI_MAX_CALLS_PER_QUOTE", "2")
    monkeypatch.setenv("AI_MAX_RETRIES", "0")
    cot = cotizaciones_propias()
    assert enviar(cliente, cot, "a", jpeg(420)).status_code == 200
    assert enviar(cliente, cot, "b", jpeg(421)).status_code == 200
    r = enviar(cliente, cot, "c", jpeg(422))
    assert r.status_code == 429 and r.json()["error"]["codigo"] == "limite_llamadas_cotizacion" and len(real.llamadas) == 2
    assert [g["grupo_id"] for g in estado_p2(cliente, cot)["grupos"]] == ["a", "b"]  # el rechazado no consumió foto ni creó grupo


def test_cada_operacion_reserva_y_gasta_exactamente_una_llamada_aunque_ai_max_retries_sea_1(cliente, cotizaciones_propias, real, monkeypatch):
    monkeypatch.setenv("AI_MAX_CALLS_PER_QUOTE", "3")
    monkeypatch.setenv("AI_MAX_RETRIES", "1")
    cot = cotizaciones_propias()
    for i, g in enumerate("abc"):
        assert enviar(cliente, cot, g, jpeg(430 + i)).status_code == 200
    with SessionLocal() as db:
        filas = db.execute(select(AIOperacion.llamadas_reservadas, AIOperacion.llamadas_realizadas).where(AIOperacion.cotizacion_id == id_interno(cot))).all()
    assert filas == [(1, 1)] * 3  # una reserva por posible llamada: el tope se cumple exactamente
    assert enviar(cliente, cot, "d", jpeg(433)).status_code == 429 and len(real.llamadas) == 3


def test_el_tope_de_llamadas_es_atomico_con_peticiones_simultaneas(cliente, cotizaciones_propias, real, monkeypatch):
    monkeypatch.setenv("AI_MAX_CONCURRENT_REQUESTS", "10")  # el control de concurrencia de AI-004 (por defecto 2) no es lo que se prueba aquí
    monkeypatch.setenv("AI_MAX_CALLS_PER_QUOTE", "3")
    monkeypatch.setenv("AI_MAX_RETRIES", "0")
    real.retraso = 0.2
    cot = cotizaciones_propias()
    resultados = _en_paralelo([lambda i=i: enviar(cliente, cot, f"g{i}", jpeg(440 + i), clave=f"clave-atom-{i:04d}") for i in range(6)])
    assert sorted(r.status_code for r in resultados) == [200] * 3 + [429] * 3 and len(real.llamadas) == 3
    assert {r.json()["error"]["codigo"] for r in resultados if r.status_code == 429} == {"limite_llamadas_cotizacion"}


def test_el_control_de_concurrencia_de_ai004_sigue_activo_con_el_proveedor_real(cliente, cotizaciones_propias, real, monkeypatch):
    monkeypatch.setenv("AI_MAX_CONCURRENT_REQUESTS", "1")
    real.retraso = 0.3
    cot = cotizaciones_propias()
    resultados = _en_paralelo([lambda i=i: enviar(cliente, cot, f"g{i}", jpeg(450 + i), clave=f"clave-conc-{i:04d}") for i in range(3)])
    codigos = sorted(r.status_code for r in resultados)
    assert codigos.count(200) >= 1 and set(codigos) <= {200, 429} and len(real.llamadas) == codigos.count(200)
    assert all(r.json()["error"]["codigo"] == "ocupado" for r in resultados if r.status_code == 429)
    assert contar(AIOperacion, cotizacion_id=id_interno(cot)) == codigos.count(200)  # los rechazados no reservaron nada


def test_timeout_del_proveedor_real_deja_resultado_desconocido_y_no_se_reenvia(cliente, cotizaciones_propias, real):
    cot = cotizaciones_propias()
    real.modo = "timeout"
    r = enviar(cliente, cot, "g", jpeg(450), clave="clave-timeout-01")
    assert r.status_code == 504 and r.json()["error"]["codigo"] == "proveedor_timeout"
    with SessionLocal() as db:
        fila = db.scalars(select(AIOperacion).where(AIOperacion.cotizacion_id == id_interno(cot))).one()
        assert fila.estado == "resultado_desconocido" and fila.llamadas_realizadas is None  # se desconoce: cuenta como gastada en el tope
    (e,) = eventos(cot)
    assert not e.simulado and e.estado == "error_timeout" and e.tokens_entrada is None and e.costo_reportado_usd is None and e.costo_estimado_usd is None
    assert enviar(cliente, cot, "g", jpeg(450), clave="clave-timeout-01").json()["error"]["codigo"] == "resultado_desconocido" and len(real.llamadas) == 1
    assert estado_p2(cliente, cot)["grupos"][0]["intentos_usuario"] == 0  # el fallo técnico no consumió la fotografía


def test_error_conocido_del_proveedor_real_registra_su_consumo_y_la_reserva_se_completa(cliente, cotizaciones_propias, real):
    cot = cotizaciones_propias()
    real.modo = "cuota"
    r = enviar(cliente, cot, "g", jpeg(460), clave="clave-cuota-001")
    assert r.status_code == 429
    (e,) = eventos(cot)
    assert e.estado == "error_cuota" and not e.simulado and e.metadatos["estado_local"] == "resultado"  # la reserva «resultado_desconocido» se completó


def test_reserva_previa_queda_registrada_antes_de_contactar_al_proveedor(cliente, cotizaciones_propias, real, monkeypatch):
    cot = cotizaciones_propias()
    vistos = []
    original = DobleOpenRouter.analizar_async

    async def espiar(self, solicitud, imagen):
        vistos.append([(e.estado, e.metadatos.get("estado_local")) for e in eventos(cot)])
        return await original(self, solicitud, imagen)

    monkeypatch.setattr(DobleOpenRouter, "analizar_async", espiar)
    assert enviar(cliente, cot, "g", jpeg(470)).status_code == 200
    assert vistos == [[("resultado_desconocido", "reserva_pendiente")]]  # ya estaba en P2, confirmado, con costos null
    (e,) = eventos(cot)
    assert e.estado == "ok"


# --- recuperación del catálogo -----------------------------------------------------------------------------------------------------------------------


def test_si_el_catalogo_falla_se_conservan_los_datos_y_solo_se_reintenta_el_catalogo(cliente, cotizaciones_propias, real, monkeypatch):
    cot = cotizaciones_propias()
    caido = {"si": True}
    original_lote = AdaptadorCatalogoP2.indice_catalogo

    def indice(self, tipo="mudanza"):
        if caido["si"]:
            raise CatalogoNoDisponible("PostgreSQL no responde (simulado)")
        return original_lote(self, tipo)

    monkeypatch.setattr(AdaptadorCatalogoP2, "indice_catalogo", indice)
    r = enviar(cliente, cot, "sala", jpeg(480), clave="clave-cat-0001")
    assert r.status_code == 200
    objetos = r.json()["objetos"]
    assert len(objetos) == 2 and all(o["catalogo_id"] is None and o["medidas_cm"] is None and o["peso_unitario_kg"] is None and o["requiere_revision"] for o in objetos)
    estado, pendientes = Repositorio(SessionLocal).estado_grupo(cot, "sala")
    assert sorted(pendientes) == sorted(o["id"] for o in objetos) and estado.catalogo_disponible is False and len(estado.tomas) == 1

    caido["si"] = False  # PostgreSQL se recupera
    import asyncio

    aplicado = asyncio.run(servicio.reenriquecer_pendientes(Repositorio(SessionLocal), SessionLocal, cot, "sala"))
    assert aplicado is True
    guardado = estado_p2(cliente, cot)["inventario"]
    assert {o["catalogo_id"] for o in guardado} == {"sofa-3-plazas", "television"} and all(o["medidas_cm"] for o in guardado)
    estado, pendientes = Repositorio(SessionLocal).estado_grupo(cot, "sala")
    assert pendientes == [] and estado.catalogo_disponible is True and len(estado.tomas) == 1  # ninguna fotografía nueva
    assert len(real.llamadas) == 1 and len(eventos(cot)) == 1  # ninguna llamada nueva al proveedor ni consumo nuevo
    assert estado_p2(cliente, cot)["grupos"][0]["intentos_usuario"] == 1
    assert asyncio.run(servicio.reenriquecer_pendientes(Repositorio(SessionLocal), SessionLocal, cot, "sala")) is False  # nada más pendiente


def test_la_recuperacion_del_catalogo_conserva_lo_que_dijo_la_persona(cliente, cotizaciones_propias, real, monkeypatch):
    cot = cotizaciones_propias()
    caido = {"si": True}
    original = AdaptadorCatalogoP2.indice_catalogo
    monkeypatch.setattr(AdaptadorCatalogoP2, "indice_catalogo", lambda self, t="mudanza": (_ for _ in ()).throw(CatalogoNoDisponible("simulado")) if caido["si"] else original(self, t))
    r = enviar(cliente, cot, "sala", jpeg(490))
    televisor = next(o for o in r.json()["objetos"] if o["nombre"] == "Televisor")
    repo = Repositorio(SessionLocal)
    estado, _ = repo.estado_grupo(cot, "sala")
    accion = next(a for a in estado.acciones if a.objeto_id == televisor["id"] and "peso_manual" in [m.value for m in a.metodos_permitidos])
    resultado = evid.responder(estado, accion.id, evid.MetodoRespuesta.PESO_MANUAL, peso_unitario_kg=21.5)  # dato aportado por la persona (catálogo caído)
    assert repo.aplicar_reenriquecimiento(cot, "sala", repo.version_estado(cot, "sala"), resultado) is True
    caido["si"] = False
    import asyncio

    assert asyncio.run(servicio.reenriquecer_pendientes(repo, SessionLocal, cot, "sala")) is True
    tv = next(o for o in estado_p2(cliente, cot)["inventario"] if o["nombre"] == "Televisor")
    assert tv["peso_unitario_kg"]["estimado"] == 21.5 and tv["origen_peso"] == "usuario" and tv["catalogo_id"] == "television" and tv["medidas_cm"]


def test_si_el_catalogo_sigue_caido_el_reintento_no_cambia_nada(cliente, cotizaciones_propias, real, monkeypatch):
    cot = cotizaciones_propias()
    monkeypatch.setattr(AdaptadorCatalogoP2, "indice_catalogo", lambda self, t="mudanza": (_ for _ in ()).throw(CatalogoNoDisponible("simulado")))
    enviar(cliente, cot, "sala", jpeg(495))
    import asyncio

    antes = estado_p2(cliente, cot)["inventario"]
    assert asyncio.run(servicio.reenriquecer_pendientes(Repositorio(SessionLocal), SessionLocal, cot, "sala")) is False
    assert estado_p2(cliente, cot)["inventario"] == antes and Repositorio(SessionLocal).estado_grupo(cot, "sala")[1]


def test_una_segunda_fotografia_con_el_catalogo_ya_recuperado_completa_los_pendientes(cliente, cotizaciones_propias, real, monkeypatch):
    cot = cotizaciones_propias()
    caido = {"si": True}
    original = AdaptadorCatalogoP2.indice_catalogo
    monkeypatch.setattr(AdaptadorCatalogoP2, "indice_catalogo", lambda self, t="mudanza": (_ for _ in ()).throw(CatalogoNoDisponible("simulado")) if caido["si"] else original(self, t))
    enviar(cliente, cot, "sala", jpeg(496), clave="clave-cat-0003")
    caido["si"] = False
    r2 = enviar(cliente, cot, "sala", jpeg(497), clave="clave-cat-0004")
    assert r2.status_code == 200 and all(o["catalogo_id"] for o in r2.json()["objetos"])
    assert Repositorio(SessionLocal).estado_grupo(cot, "sala")[1] == []


# --- compatibilidad ------------------------------------------------------------------------------------------------------------------------------


def test_openapi_documenta_la_ruta_y_el_esquema_de_respuesta(cliente):
    esquema = cliente.get("/openapi.json").json()
    ruta = esquema["paths"]["/api/ai/cotizaciones/{cotizacion_id}/analizar"]["post"]
    assert "AnalisisFoto" in str(ruta["responses"]["200"]) and "multipart/form-data" in ruta["requestBody"]["content"]


def test_no_hay_endpoints_publicos_de_escritura_de_consumo(cliente):
    rutas = {(m, r.path) for r in app.routes for m in getattr(r, "methods", ()) if "consumo" in getattr(r, "path", "")}
    assert all(m == "GET" for m, _ in rutas)
