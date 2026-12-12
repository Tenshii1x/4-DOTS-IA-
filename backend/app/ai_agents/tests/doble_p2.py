"""DOBLE de prueba de `app.services.catalogo` de P2 sobre los datos REALES de las seeds (`database/seeds/catalogo_mudanza.json`, 66 artículos).

NO es P2 ni PostgreSQL: el entorno de pruebas del agente no tiene SQLAlchemy. Replica la FORMA de las funciones de P2 (firmas, `ItemCatalogo`
con `coincidencia` 0–1, umbral 0,45, ±0,3 por contenido, +0,05 por categoría) y la fusión de `enriquecer_objeto` (no pisa lo del usuario;
caja sin contenido → peso desconocido). La puntuación textual es difflib en lugar de pg_trgm, así que sirve para ejercitar la POLÍTICA del
agente, no para medir la calidad de la búsqueda de P2; eso lo hace `tests_postgres/` contra la base real (Docker).
Las firmas se contrastan con el código fuente de P2 en `test_enriquecimiento.py` (sin importarlo).
"""

import difflib
import functools
import json
import sys
import types
import unicodedata
from pathlib import Path

from app.ai_agents.schemas.catalogo import ItemCatalogo
from app.ai_agents.schemas.contrato import ObjetoInventario, OrigenDato, PesoRango

SEEDS = Path(__file__).resolve().parents[4] / "database" / "seeds" / "catalogo_mudanza.json"
UMBRAL = 0.45


@functools.lru_cache(maxsize=None)
def _n(texto: str) -> str:
    t = "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn").lower()
    return " ".join(t.split())


@functools.lru_cache(maxsize=200_000)
def _ratio(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, a, b).ratio()


def cargar_seeds() -> list[dict]:
    return json.loads(SEEDS.read_text(encoding="utf-8"))["items"]


def _item(f: dict, coincidencia: float | None = None) -> ItemCatalogo:
    l, a, h = f["medidas_cm"]
    p = f["peso_unitario_kg"]
    return ItemCatalogo(id=f["codigo"], nombre=f["nombre"], categoria=f["categoria"], contenido=f.get("contenido"), medidas_cm=(l, a, h),
                        volumen_m3=round(l * a * h / 1e6, 4), peso_unitario_kg=PesoRango(min=p.get("min"), estimado=p["estimado"], max=p.get("max")),
                        requiere_2_personas=f.get("requiere_2_personas", False), fuente=f.get("fuente", "seed"), coincidencia=coincidencia)


class CatalogoDoble:
    """Instala un módulo `app.services.catalogo` falso (y, si se pide, un `sqlalchemy.exc` falso) en `sys.modules`."""

    def __init__(self, items: list[dict] | None = None, fallar: Exception | None = None, forzar: dict[str, tuple[str, float]] | None = None):
        """`forzar`: {nombre normalizado: (codigo, coincidencia)} reproduce una respuesta CONCRETA de P2, p. ej. la observada en PostgreSQL:
        {"cama de perro": ("cama-matrimonial", 1.0)} (word_similarity da 1,0 a una consulta que contiene el alias «cama»)."""
        self.items = items if items is not None else cargar_seeds()
        self.forzar = {_n(k): v for k, v in (forzar or {}).items()}
        self.fallar = fallar
        self.llamadas: list[str] = []
        self.sesiones: list[object] = []

    # --- funciones con las firmas de P2 ---------------------------------------------------------------------------------------------
    def _puntaje(self, f: dict, q: str, categoria: str | None, contenido: str | None) -> float:
        nombres = [_n(f["nombre"]), *[_n(s) for s in f.get("sinonimos", [])]]
        palabras = set(q.split())
        def parecido(t: str) -> float:
            pt = set(t.split())
            if q == t or (pt and (pt <= palabras or palabras <= pt)):  # word_similarity en ambos sentidos: contención de palabras = 1,0
                return 1.0
            return 0.75 * _ratio(q, t)  # pg_trgm puntúa bajo lo que no comparte palabras

        base = max(parecido(t) for t in nombres)
        if f.get("contenido"):
            base += 0.3 if (contenido and _n(contenido) == f["contenido"]) or f["contenido"] in q else -0.3
        if categoria and _n(f["categoria"]) == _n(categoria):
            base += 0.05
        return base

    @staticmethod
    def _similitud(f: dict, q: str) -> float:
        """`similarity` (trigramas) completa, el desempate de P2: ORDER BY puntaje DESC, similitud DESC, id."""
        return max(1.0 if q == _n(t) else difflib.SequenceMatcher(None, q, _n(t)).ratio() for t in (f["nombre"], *f.get("sinonimos", [])))

    def buscar_objeto(self, db, nombre, categoria=None, contenido=None, tipo_servicio="mudanza"):
        self.llamadas.append("buscar_objeto")
        self._falla()
        q = _n(nombre)
        if not q or tipo_servicio != "mudanza":
            return None
        if q in self.forzar:
            codigo, puntaje = self.forzar[q]
            return _item(next(f for f in self.items if f["codigo"] == codigo), puntaje)
        mejor = max(((self._puntaje(f, q, categoria, contenido), self._similitud(f, q), -i, f) for i, f in enumerate(self.items)), default=None)
        if mejor is None or mejor[0] < UMBRAL:
            return None
        return _item(mejor[3], round(min(1.0, mejor[0]), 3))

    def listar_catalogo(self, db, tipo_servicio="mudanza", q=None, categoria=None, limite=100):
        self.llamadas.append("listar_catalogo")
        self._falla()
        if not q:
            return [_item(f) for f in self.items][:limite]
        qq = _n(q)
        puntos = sorted(((self._puntaje(f, qq, categoria, None), f) for f in self.items), key=lambda x: -x[0])
        return [_item(f, round(min(1.0, p), 3)) for p, f in puntos if p >= 0.25][:limite]

    def enriquecer_objeto(self, db, objeto, tipo_servicio="mudanza"):
        """Réplica de `app.services.catalogo.enriquecer_objeto` (P2 cfdf0ec): no pisa lo del usuario; caja sin contenido → peso desconocido."""
        self.llamadas.append("enriquecer_objeto")
        encontrado = self.buscar_objeto(db, objeto.nombre, objeto.categoria, objeto.contenido, tipo_servicio)
        if encontrado is None:
            falta = objeto.medidas_cm is None or objeto.peso_unitario_kg is None
            return objeto.model_copy(update={"requiere_revision": objeto.requiere_revision or falta})
        cambios: dict = {"catalogo_id": encontrado.id}
        if objeto.categoria is None:
            cambios["categoria"] = encontrado.categoria
        if objeto.origen_medidas is not OrigenDato.USUARIO:
            cambios.update(medidas_cm=encontrado.medidas_cm, origen_medidas=OrigenDato.CATALOGO)
        if encontrado.categoria == "cajas" and encontrado.contenido is None:
            cambios["requiere_revision"] = True
            if objeto.origen_peso is not OrigenDato.USUARIO:
                cambios.update(peso_unitario_kg=None, origen_peso=OrigenDato.DESCONOCIDO)
        elif objeto.origen_peso is not OrigenDato.USUARIO:
            cambios.update(peso_unitario_kg=encontrado.peso_unitario_kg, origen_peso=OrigenDato.CATALOGO)
        return objeto.model_copy(update=cambios)

    def _falla(self) -> None:
        if self.fallar is not None:
            raise self.fallar

    # --- sesiones y módulos falsos -----------------------------------------------------------------------------------------------
    def fabrica(self):
        sesion = SesionDoble(self)
        self.sesiones.append(sesion)
        return sesion

    def instalar(self, monkeypatch) -> "CatalogoDoble":
        modulo = types.ModuleType("app.services.catalogo")
        for nombre in ("buscar_objeto", "listar_catalogo", "enriquecer_objeto"):
            setattr(modulo, nombre, getattr(self, nombre))
        monkeypatch.setitem(sys.modules, "app.services.catalogo", modulo)
        sqla, exc = types.ModuleType("sqlalchemy"), types.ModuleType("sqlalchemy.exc")
        exc.SQLAlchemyError = ErrorSQL
        sqla.exc = exc
        monkeypatch.setitem(sys.modules, "sqlalchemy", sqla)
        monkeypatch.setitem(sys.modules, "sqlalchemy.exc", exc)
        sqla.select = lambda *columnas: _Consulta(columnas)
        monkeypatch.setitem(sys.modules, "app.models", types.SimpleNamespace(CatalogoItem=_ModeloItem, TipoServicio=_ModeloTipo))
        monkeypatch.setitem(sys.modules, "app.schemas.catalogo", types.SimpleNamespace(ItemCatalogo=_ItemP2))
        return self


class _Columna:
    def __init__(self, nombre: str):
        self.nombre = nombre

    def __eq__(self, otro):  # `CatalogoItem.codigo == "x"` → condición
        return ("eq", otro)

    __hash__ = object.__hash__


class _ModeloItem:
    codigo, nombre, categoria = _Columna("codigo"), _Columna("nombre"), _Columna("categoria")
    contenido, sinonimos, activo = _Columna("contenido"), _Columna("sinonimos"), _Columna("activo")


class DetachedInstanceError(Exception):
    """Hace de `sqlalchemy.orm.exc.DetachedInstanceError` (no es un error de base de datos: no se captura como tal)."""


class _FilaORM(types.SimpleNamespace):
    """Como un `CatalogoItem` ORM: tras `rollback()`/`close()` de su sesión queda expirado y leer un atributo lanza `DetachedInstanceError`."""

    def __getattribute__(self, nombre):
        if not nombre.startswith("_") and nombre != "sesion" and not object.__getattribute__(self, "sesion").vigente:
            raise DetachedInstanceError(f"Instance <CatalogoItem> is not bound to a Session; attribute refresh operation cannot proceed ({nombre})")
        return object.__getattribute__(self, nombre)


def _fila(f: dict, sesion=None) -> types.SimpleNamespace:
    """Un `CatalogoItem` de P2 (atributos del modelo) a partir de una entrada de las seeds."""
    l, a, h = f["medidas_cm"]
    p = f["peso_unitario_kg"]
    return _FilaORM(sesion=sesion or types.SimpleNamespace(vigente=True), codigo=f["codigo"], nombre=f["nombre"], categoria=f["categoria"], contenido=f.get("contenido"), sinonimos=f.get("sinonimos", []),
                                 largo_cm=l, ancho_cm=a, alto_cm=h, volumen_m3=round(l * a * h / 1e6, 4), peso_min_kg=p.get("min"), peso_estimado_kg=p["estimado"],
                                 peso_max_kg=p.get("max"), requiere_2_personas=f.get("requiere_2_personas", False), fuente=f.get("fuente", "seed"), fila=f)


class _ItemP2:
    """Hace de `app.schemas.catalogo.ItemCatalogo` de P2: solo `desde_modelo`."""

    @staticmethod
    def desde_modelo(fila, coincidencia=None) -> ItemCatalogo:
        return _item(fila.fila, coincidencia)


class _ModeloTipo:
    codigo, activo = _Columna("codigo"), _Columna("activo")


class _Consulta:
    def __init__(self, columnas):
        self.columnas, self.condiciones = columnas, ()

    def join(self, *_):
        return self

    def where(self, *condiciones):
        self.condiciones = condiciones
        return self


class ErrorSQL(Exception):
    """Hace de `sqlalchemy.exc.SQLAlchemyError`."""


class SesionDoble:
    def __init__(self, catalogo: CatalogoDoble):
        self.catalogo, self.abierta, self.rollbacks, self.vigente, self.commits = catalogo, True, 0, True, 0

    def commit(self) -> None:
        self.commits += 1

    def scalars(self, consulta: _Consulta):
        """`select(CatalogoItem).join(TipoServicio).where(...)`: los artículos activos como filas con los atributos del modelo de P2 (una sola lectura)."""
        self.catalogo._falla()
        self.catalogo.llamadas.append("indice")
        filas = [_fila(f, self) for f in self.catalogo.items]
        return types.SimpleNamespace(all=lambda: filas)

    def rollback(self) -> None:
        self.rollbacks += 1
        self.vigente = False  # como SQLAlchemy: el rollback expira los objetos cargados

    def close(self) -> None:
        self.abierta = False
        self.vigente = False

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        self.close()
