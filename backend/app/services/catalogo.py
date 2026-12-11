"""Catálogo de objetos y vehículos (CT-003).

P1 llama a estas funciones directamente en Python (mismo FastAPI), sin HTTP:

    from app.services.catalogo import buscar_objeto, enriquecer_objeto, listar_vehiculos

    item = buscar_objeto(db, "refri de dos puertas")            # ItemCatalogo | None
    objeto = enriquecer_objeto(db, objeto_detectado)             # ObjetoInventario completado
"""

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.errors import AppError
from app.models import CatalogoItem, TipoServicio, Vehiculo
from app.schemas.catalogo import ItemCatalogo, TipoServicioOut, VehiculoCatalogo
from app.schemas.contrato import ObjetoInventario, OrigenDato
from app.services.texto import clave_busqueda, normalizar

# Por debajo de este puntaje no hay coincidencia: el objeto queda como desconocido.
UMBRAL_COINCIDENCIA = 0.45
UMBRAL_LISTADO = 0.25

# Puntaje = mejor similitud entre la consulta y el nombre o sinónimos del objeto.
# - strict_word_similarity en ambos sentidos (palabras completas): "refri" ~ "refri duplex" y
#   "sofa" ~ "sofa 3 plazas gris", pero un sinónimo corto como "cesto" no coincide con un pedazo
#   de otra palabra ("cemento"). Consulta y sinónimos van sin palabras vacías (clave_busqueda).
# - Cajas: +0.3 si su contenido coincide (pedido o mencionado en el nombre), −0.3 si es otro.
# - +0.05 si la categoría coincide.
_SQL_PUNTAJE = """
SELECT ci.id,
       m.puntaje
         + CASE
             WHEN ci.contenido IS NULL THEN 0
             WHEN ci.contenido = CAST(:contenido AS text) OR strpos(CAST(:q AS text), ci.contenido) > 0 THEN 0.3
             ELSE -0.3
           END
         + CASE WHEN lower(ci.categoria) = CAST(:categoria AS text) THEN 0.05 ELSE 0 END AS puntaje,
       m.similitud
FROM catalogo_items ci
JOIN tipos_servicio ts ON ts.id = ci.tipo_servicio_id AND ci.activo AND ts.activo AND ts.codigo = CAST(:tipo AS text)
CROSS JOIN LATERAL (
    SELECT max(greatest(similarity(s, CAST(:q AS text)),
                        strict_word_similarity(s, CAST(:q AS text)),
                        strict_word_similarity(CAST(:q AS text), s))) AS puntaje,
           max(similarity(s, CAST(:q AS text))) AS similitud
    FROM unnest(ci.sinonimos) AS s
) m
"""


def _parametros(nombre: str, categoria: str | None, contenido: str | None, tipo_servicio: str) -> dict:
    return {
        "q": clave_busqueda(nombre),
        "categoria": normalizar(categoria) if categoria else None,
        "contenido": normalizar(contenido) if contenido else None,
        "tipo": tipo_servicio,
    }


def obtener_tipo_servicio(db: Session, codigo: str) -> TipoServicio:
    tipo = db.scalar(select(TipoServicio).where(TipoServicio.codigo == codigo, TipoServicio.activo))
    if tipo is None:
        raise AppError(404, "tipo_servicio_no_encontrado", f"No existe el tipo de servicio '{codigo}'")
    return tipo


def listar_tipos_servicio(db: Session) -> list[TipoServicioOut]:
    tipos = db.scalars(select(TipoServicio).where(TipoServicio.activo).order_by(TipoServicio.id))
    return [TipoServicioOut.desde_modelo(t) for t in tipos]


def buscar_objeto(
    db: Session,
    nombre: str,
    categoria: str | None = None,
    contenido: str | None = None,
    tipo_servicio: str = "mudanza",
) -> ItemCatalogo | None:
    """Mejor coincidencia del catálogo para un nombre libre, o None si no hay ninguna confiable."""
    parametros = _parametros(nombre, categoria, contenido, tipo_servicio)
    if not parametros["q"]:
        return None

    fila = db.execute(
        text(_SQL_PUNTAJE + " ORDER BY puntaje DESC, m.similitud DESC, ci.id LIMIT 1"), parametros
    ).first()
    if fila is None or fila.puntaje is None or fila.puntaje < UMBRAL_COINCIDENCIA:
        return None

    item = db.get(CatalogoItem, fila.id)
    return ItemCatalogo.desde_modelo(item, coincidencia=round(min(1.0, fila.puntaje), 3))


def listar_catalogo(
    db: Session,
    tipo_servicio: str = "mudanza",
    q: str | None = None,
    categoria: str | None = None,
    limite: int = 100,
) -> list[ItemCatalogo]:
    obtener_tipo_servicio(db, tipo_servicio)

    if q and normalizar(q):
        parametros = _parametros(q, categoria, None, tipo_servicio)
        filtro_categoria = "AND lower(ci.categoria) = CAST(:categoria AS text)" if categoria else ""
        filas = db.execute(
            text(
                f"SELECT * FROM ({_SQL_PUNTAJE} WHERE true {filtro_categoria}) r"
                " WHERE r.puntaje >= :umbral ORDER BY r.puntaje DESC, r.similitud DESC, r.id LIMIT :limite"
            ),
            {**parametros, "umbral": UMBRAL_LISTADO, "limite": limite},
        ).all()
        items = {i.id: i for i in db.scalars(select(CatalogoItem).where(CatalogoItem.id.in_([f.id for f in filas])))}
        return [ItemCatalogo.desde_modelo(items[f.id], round(min(1.0, f.puntaje), 3)) for f in filas]

    consulta = (
        select(CatalogoItem)
        .join(TipoServicio)
        .where(TipoServicio.codigo == tipo_servicio, CatalogoItem.activo)
        .order_by(CatalogoItem.categoria, CatalogoItem.nombre)
        .limit(limite)
    )
    if categoria:
        consulta = consulta.where(CatalogoItem.categoria == normalizar(categoria))
    return [ItemCatalogo.desde_modelo(item) for item in db.scalars(consulta)]


def listar_vehiculos(db: Session) -> list[VehiculoCatalogo]:
    vehiculos = db.scalars(select(Vehiculo).where(Vehiculo.activo).order_by(Vehiculo.orden))
    return [VehiculoCatalogo.desde_modelo(v) for v in vehiculos]


def enriquecer_objeto(
    db: Session, objeto: ObjetoInventario, tipo_servicio: str = "mudanza"
) -> ObjetoInventario:
    """Completa medidas y peso desde el catálogo sin pisar lo que corrigió el usuario.

    - Sin coincidencia: lo deja igual y marca requiere_revision si le faltan medidas o peso.
    - Caja con contenido desconocido: completa medidas, pero el peso queda desconocido
      (no se inventa el peso de una caja cerrada) y requiere revisión.
    """
    encontrado = buscar_objeto(db, objeto.nombre, objeto.categoria, objeto.contenido, tipo_servicio)
    if encontrado is None:
        falta_dato = objeto.medidas_cm is None or objeto.peso_unitario_kg is None
        return objeto.model_copy(update={"requiere_revision": objeto.requiere_revision or falta_dato})

    cambios: dict = {"catalogo_id": encontrado.id}
    if objeto.categoria is None:
        cambios["categoria"] = encontrado.categoria
    if objeto.origen_medidas is not OrigenDato.USUARIO:
        cambios["medidas_cm"] = encontrado.medidas_cm
        cambios["origen_medidas"] = OrigenDato.CATALOGO

    caja_sin_contenido = encontrado.categoria == "cajas" and encontrado.contenido is None
    if caja_sin_contenido:
        cambios["requiere_revision"] = True
        if objeto.origen_peso is not OrigenDato.USUARIO:
            # Sin saber qué contiene, un peso de la IA (o de otra fuente) no tiene fundamento.
            cambios["peso_unitario_kg"] = None
            cambios["origen_peso"] = OrigenDato.DESCONOCIDO
    elif objeto.origen_peso is not OrigenDato.USUARIO:
        cambios["peso_unitario_kg"] = encontrado.peso_unitario_kg
        cambios["origen_peso"] = OrigenDato.CATALOGO

    return objeto.model_copy(update=cambios)
