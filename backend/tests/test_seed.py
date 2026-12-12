import json
import shutil
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.config import get_settings
from app.models import CatalogoItem, Vehiculo
from app.seed import SeedItem, cargar
from app.services.catalogo import listar_catalogo

SEEDS = Path(get_settings().seeds_dir)


def test_cargar_es_idempotente(db_session):
    primero = cargar(db_session, SEEDS)
    segundo = cargar(db_session, SEEDS)

    total = db_session.scalar(select(func.count()).select_from(CatalogoItem))
    assert primero == segundo
    assert total == primero["catalogo_items"]
    assert primero["vehiculos"] == len(json.loads((SEEDS / "vehiculos.json").read_text(encoding="utf-8")))


def test_seed_actualiza_un_objeto_existente(db_session, tmp_path):
    carpeta = tmp_path / "seeds"
    shutil.copytree(SEEDS, carpeta)
    archivo = carpeta / "catalogo_mudanza.json"
    datos = json.loads(archivo.read_text(encoding="utf-8"))
    datos["items"][0]["medidas_cm"] = [222, 91, 86]
    archivo.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")

    cargar(db_session, carpeta)

    sofa = db_session.scalar(select(CatalogoItem).where(CatalogoItem.codigo == datos["items"][0]["codigo"]))
    db_session.refresh(sofa)
    assert float(sofa.largo_cm) == 222
    assert float(sofa.volumen_m3) == pytest.approx(222 * 91 * 86 / 1_000_000, abs=1e-4)


def test_vehiculos_tienen_dimensiones_interiores_y_carga_util(db_session):
    cargar(db_session, SEEDS)

    vehiculos = db_session.scalars(select(Vehiculo).order_by(Vehiculo.orden)).all()
    esperados = sorted(v["orden"] for v in json.loads((SEEDS / "vehiculos.json").read_text(encoding="utf-8")))
    assert [v.orden for v in vehiculos] == esperados
    assert all(v.largo_interior_cm > 0 and v.carga_util_kg > 0 for v in vehiculos)


def test_sinonimos_se_normalizan_sin_repetir():
    item = SeedItem.model_validate(
        {
            "codigo": "refri",
            "nombre": "Refrigerador",
            "categoria": "cocina",
            "medidas_cm": [65, 60, 150],
            "peso_unitario_kg": {"estimado": 55},
            "sinonimos": ["REFRIGERADOR", "Nevéra"],
        }
    )

    assert item.sinonimos_normalizados() == ["refrigerador", "nevera"]


@pytest.mark.parametrize(
    "peso",
    [{"min": 60, "estimado": 55}, {"estimado": 55, "max": 40}, {"estimado": 0}],
)
def test_peso_fuera_de_rango_falla(peso):
    with pytest.raises(ValueError):
        SeedItem.model_validate(
            {"codigo": "x", "nombre": "X", "categoria": "otros", "medidas_cm": [1, 1, 1], "peso_unitario_kg": peso}
        )


def test_lo_que_p4_quita_del_json_queda_inactivo_y_vuelve_si_lo_regresa(db_session, tmp_path):
    carpeta = tmp_path / "seeds"
    shutil.copytree(SEEDS, carpeta)
    vehiculos = carpeta / "vehiculos.json"
    catalogo = carpeta / "catalogo_mudanza.json"
    originales_v, originales_c = vehiculos.read_text(encoding="utf-8"), catalogo.read_text(encoding="utf-8")
    lista_v, datos_c = json.loads(originales_v), json.loads(originales_c)
    retirado_v, retirado_c = lista_v[-1]["codigo"], datos_c["items"][0]["codigo"]
    vehiculos.write_text(json.dumps(lista_v[:-1], ensure_ascii=False), encoding="utf-8")
    catalogo.write_text(json.dumps({**datos_c, "items": datos_c["items"][1:]}, ensure_ascii=False), encoding="utf-8")

    cargar(db_session, carpeta)
    activo_v = db_session.scalar(select(Vehiculo.activo).where(Vehiculo.codigo == retirado_v))
    activo_c = db_session.scalar(select(CatalogoItem.activo).where(CatalogoItem.codigo == retirado_c))
    assert (activo_v, activo_c) == (False, False)
    assert retirado_c not in [i.id for i in listar_catalogo(db_session, limite=500)]

    vehiculos.write_text(originales_v, encoding="utf-8")
    catalogo.write_text(originales_c, encoding="utf-8")
    cargar(db_session, carpeta)
    activo_v = db_session.scalar(select(Vehiculo.activo).where(Vehiculo.codigo == retirado_v))
    activo_c = db_session.scalar(select(CatalogoItem.activo).where(CatalogoItem.codigo == retirado_c))
    assert (activo_v, activo_c) == (True, True)


@pytest.mark.parametrize("peso", [{"estimado": 5500}, {"estimado": 0.004}])
def test_seed_rechaza_pesos_que_el_contrato_no_puede_devolver(peso):
    with pytest.raises(ValueError):
        SeedItem.model_validate(
            {"codigo": "x", "nombre": "X", "categoria": "c", "medidas_cm": [10, 10, 10], "peso_unitario_kg": peso}
        )
