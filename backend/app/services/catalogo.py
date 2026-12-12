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
from app.services.texto import PALABRAS_NEUTRAS, PALABRAS_VACIAS, clave_busqueda, normalizar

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
SELECT p.id,
       least(1.0, p.bruto) * p.factor AS puntaje,  -- lo que se informa (0–1)
       p.bruto * p.factor AS orden,                -- para ordenar: el contenido de la caja desempata
       p.similitud
FROM (
SELECT ci.id,
       m.puntaje
         + CASE
             WHEN ci.contenido IS NULL THEN 0
             WHEN ci.contenido = CAST(:contenido AS text) THEN 0.3
             -- 'caja de libros' sí; 'mesa de herramientas' o 'mueble de cocina' no son cajas.
             WHEN strpos(CAST(:q AS text), ci.contenido) > 0
                  AND string_to_array(CAST(:q AS text), ' ') && ARRAY['caja', 'cajas'] THEN 0.3
             ELSE -0.3
           END
         + CASE WHEN lower(ci.categoria) = CAST(:categoria AS text) THEN 0.05 ELSE 0 END AS bruto,
       1 - CAST(:castigo AS float8) * (1 - c.cobertura) AS factor,
       ci.categoria,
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
-- Qué parte del nombre explica este objeto: palabras que aparecen en alguno de sus sinónimos
-- (o en su contenido, si es caja), sin contar números, medidas ni PALABRAS_NEUTRAS. Con
-- 'cama perro' la cama solo explica 'cama': la coincidencia baja y deja de ser 1.0.
CROSS JOIN LATERAL (
    SELECT coalesce(avg(CASE WHEN EXISTS (
                            SELECT 1 FROM unnest(ci.sinonimos) AS s2 WHERE strict_word_similarity(w, s2) >= 0.5
                        ) OR (ci.contenido IS NOT NULL AND strict_word_similarity(w, ci.contenido) >= 0.5)
                        THEN 1.0 ELSE 0.0 END), 0.0) AS cobertura  -- solo números o neutras ('madera'): nada explicado
    FROM unnest(string_to_array(CAST(:q AS text), ' ')) AS w
    WHERE w <> ''
      AND w !~ '^[0-9][0-9a-z./x]*$'
      AND w <> ALL(CAST(:neutras AS text[]))
) c
) p
"""

# Cuánto baja la coincidencia si ninguna palabra del nombre se explica (proporcional a las
# que faltan): 'cama perro' frente a la cama (la mitad sin explicar) queda en 0.75.
# Así 1.0 significa "el catálogo explica todo el nombre"; menos, coincidencia parcial que
# el agente debe validar (puede ser 'Refrigerador Samsung' o puede ser 'Cama de perro').
CASTIGO_SIN_EXPLICAR = 0.5


def _parametros(nombre: str, categoria: str | None, contenido: str | None, tipo_servicio: str) -> dict:
    return {
        "q": clave_busqueda(nombre),
        "categoria": normalizar(categoria) if categoria else None,
        "contenido": normalizar(contenido) if contenido else None,
        "tipo": tipo_servicio,
        "neutras": sorted(PALABRAS_NEUTRAS),
        "castigo": CASTIGO_SIN_EXPLICAR,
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
        text(_SQL_PUNTAJE + " ORDER BY orden DESC, p.similitud DESC, p.id LIMIT 1"), parametros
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
        filtro_categoria = "AND lower(p.categoria) = CAST(:categoria AS text)" if categoria else ""
        filas = db.execute(
            text(
                f"SELECT * FROM ({_SQL_PUNTAJE} WHERE true {filtro_categoria}) r"
                " WHERE r.puntaje >= :umbral ORDER BY r.orden DESC, r.similitud DESC, r.id LIMIT :limite"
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



def contenido_de_caja(db: Session, descripcion: str, tipo_servicio: str = "mudanza") -> str | None:
    """Traduce lo que el usuario dice que hay en una caja a un contenido del catálogo.

    "son puros libros" -> "libros"; "trastes y ollas" -> "cocina" (por los sinónimos de las
    cajas). None si no se reconoce o si menciona contenidos distintos ("ropa y libros"): el
    peso no se adivina y la caja queda para revisión.
    """
    cajas = _cajas(db, tipo_servicio)
    # Palabras de las cajas genéricas ("caja", "grande", "carton"): dicen el tamaño, no el contenido.
    genericas = {p for c in cajas if c.contenido is None for s in c.sinonimos for p in s.split()}
    pistas: dict[str, set[str]] = {}
    for caja in cajas:
        if caja.contenido is None:
            continue
        for texto in (caja.contenido, clave_busqueda(caja.nombre), *caja.sinonimos):
            for palabra in texto.split():
                if palabra in genericas or palabra in PALABRAS_VACIAS or len(palabra) < 4:
                    continue
                for forma in {palabra, palabra.removesuffix("s"), palabra.removesuffix("es")}:
                    pistas.setdefault(forma, set()).add(caja.contenido)

    encontrados: list[str] = []
    for palabra in clave_busqueda(descripcion).split():
        contenidos = pistas.get(palabra, set())
        if len(contenidos) == 1 and (contenido := next(iter(contenidos))) not in encontrados:
            encontrados.append(contenido)
    return encontrados[0] if len(encontrados) == 1 else None


def caja_con_contenido(
    db: Session, contenido: str, volumen_m3: float | None, tipo_servicio: str = "mudanza"
) -> ItemCatalogo | None:
    """La caja del catálogo con ese contenido y el tamaño más parecido (por volumen)."""
    opciones = [ItemCatalogo.desde_modelo(c) for c in _cajas(db, tipo_servicio) if c.contenido == contenido]
    if not opciones:
        return None
    if volumen_m3 is None:  # sin tamaño: la de en medio
        return sorted(opciones, key=lambda o: o.volumen_m3)[len(opciones) // 2]
    return min(opciones, key=lambda o: (abs(o.volumen_m3 - volumen_m3), o.id))


def _cajas(db: Session, tipo_servicio: str) -> list[CatalogoItem]:
    return list(
        db.scalars(
            select(CatalogoItem)
            .join(TipoServicio)
            .where(TipoServicio.codigo == tipo_servicio, CatalogoItem.activo, CatalogoItem.categoria == "cajas")
            .order_by(CatalogoItem.id)
        )
    )

def listar_vehiculos(db: Session) -> list[VehiculoCatalogo]:
    vehiculos = db.scalars(select(Vehiculo).where(Vehiculo.activo).order_by(Vehiculo.orden))
    return [VehiculoCatalogo.desde_modelo(v) for v in vehiculos]


def enriquecer_objeto(
    db: Session, objeto: ObjetoInventario, tipo_servicio: str = "mudanza"
) -> ObjetoInventario:
    """Completa medidas y peso desde el catálogo sin pisar lo que corrigió el usuario.

    - Sin coincidencia: lo deja igual y marca requiere_revision si le faltan medidas o peso.
    - Coincidencia parcial (< 1): completa los datos, pero marca requiere_revision.
    - Caja con contenido desconocido: completa medidas, pero el peso queda desconocido
      (no se inventa el peso de una caja cerrada) y requiere revisión.
    """
    encontrado = buscar_objeto(db, objeto.nombre, objeto.categoria, objeto.contenido, tipo_servicio)
    if encontrado is None:
        falta_dato = objeto.medidas_cm is None or objeto.peso_unitario_kg is None
        return objeto.model_copy(update={"requiere_revision": objeto.requiere_revision or falta_dato})

    cambios: dict = {"catalogo_id": encontrado.id}
    if encontrado.coincidencia is not None and encontrado.coincidencia < 1:
        # Coincidencia parcial: el catálogo no explica todo el nombre ('cama de perro' frente a
        # la cama). Se usan sus datos, pero el usuario los revisa antes de cotizar.
        cambios["requiere_revision"] = True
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
