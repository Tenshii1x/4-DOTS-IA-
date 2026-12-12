"""FakeBackendTools: catálogo determinista en memoria, sin PostgreSQL ni SQLAlchemy.

Los datos son un subconjunto EXACTO de `database/seeds/catalogo_mudanza.json` de `origin/feature/p2-catalogo`
(@ 724683e, "dato de ejemplo"). Es una réplica de prueba, no el catálogo: P2 es la fuente de verdad. La
coincidencia es por nombre/sinónimo normalizado (P2 usa similitud con pg_trgm); un nombre sin coincidencia
devuelve None y NUNCA se inventan medidas ni pesos.
"""

import unicodedata

from app.ai_agents.schemas.catalogo import ItemCatalogo
from app.ai_agents.schemas.contrato import ObjetoInventario, OrigenDato, PesoRango

_FUENTE = "dato de ejemplo"
# Adjetivos de estado que no cambian la identidad del objeto ("caja cerrada" == "caja").
_RUIDO = {"cerrada", "cerradas", "cerrado", "cerrados"}

# (codigo, nombre, categoria, contenido, medidas_cm, (min, estimado, max), requiere_2, sinonimos)
_SEMILLA = [
    ("sofa-3-plazas", "Sofá 3 plazas", "sala", None, (210, 90, 85), (31.5, 45, 58.5), True,
     ["sofa", "sofa grande", "sillon 3 plazas", "sillon grande", "sofa de 3 plazas", "couch", "tres plazas",
      "sofa de tres plazas", "sillon de tres plazas"]),
    ("sofa-2-plazas", "Sofá 2 plazas", "sala", None, (190, 95, 83), (35, 61, 90), True,
     ["loveseat", "sillon 2 plazas", "sofa de 2 plazas", "sofa chico", "dos plazas", "sofa de dos plazas", "sillon de dos plazas"]),
    ("mesa-comedor-4", "Mesa de comedor 4 personas", "comedor", None, (120, 80, 76), (21.0, 30, 39.0), True,
     ["mesa", "mesa de comedor", "mesa comedor", "comedor", "mesa comedor 4"]),
    ("television", "Televisión 55 pulgadas", "sala", None, (125, 10, 75), (12.6, 18, 23.4), False,
     ["tv", "television", "televisor", "pantalla", "smart tv"]),
    ("caja-mediana", "Caja mediana", "cajas", None, (50, 40, 40), (5, 15, 30), False,
     ["caja", "cajas", "caja de carton", "caja mediana"]),
    ("caja-mediana-ropa", "Caja mediana con ropa", "cajas", "ropa", (50, 40, 40), (6, 9, 12), False,
     ["caja de ropa", "caja con ropa"]),
    ("caja-mediana-libros", "Caja mediana con libros", "cajas", "libros", (50, 40, 40), (18, 24, 30), False,
     ["caja de libros", "caja con libros"]),
    ("caja-mediana-cocina", "Caja mediana con trastes de cocina", "cajas", "cocina", (50, 40, 40), (10, 15, 20), False,
     ["caja de cocina", "caja de trastes", "caja con platos"]),
]
# Cómo puede describir un cliente el contenido de cocina (solo para este fake).
_ALIAS_CONTENIDO = {"utensilios": "cocina", "utensilios de cocina": "cocina", "trastes": "cocina", "platos": "cocina"}


def _normalizar(texto: str) -> str:
    sin_acentos = "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")
    palabras = [p for p in sin_acentos.lower().split() if p not in _RUIDO]
    return " ".join(palabras)


def _item(fila: tuple) -> ItemCatalogo:
    codigo, nombre, categoria, contenido, medidas, (pmin, pest, pmax), dos, _ = fila
    largo, ancho, alto = medidas
    return ItemCatalogo(
        id=codigo,
        nombre=nombre,
        categoria=categoria,
        contenido=contenido,
        medidas_cm=medidas,
        volumen_m3=round(largo * ancho * alto / 1_000_000, 4),
        peso_unitario_kg=PesoRango(min=pmin, estimado=pest, max=pmax),
        requiere_2_personas=dos,
        fuente=_FUENTE,
        coincidencia=1.0,
    )


class FakeBackendTools:
    """Catálogo FICTICIO para pruebas aisladas y para el laboratorio. SIMULADO: nunca es el catálogo real de P2 (`AdaptadorCatalogoP2`)."""

    SIMULADO = True
    ORIGEN = "simulado"

    def buscar_candidatos(self, nombre: str, categoria: str | None = None, tipo_servicio: str = "mudanza") -> list[ItemCatalogo]:
        """Variantes del mismo tipo (el nombre buscado está contenido en el del catálogo o en un sinónimo); sirve a la política de AI-008."""
        if tipo_servicio != "mudanza":
            return []
        buscado = set(_normalizar(nombre).split())
        if not buscado:
            return []
        return [_item(f) for f in _SEMILLA if buscado <= set(_normalizar(f[1]).split())
                or any(buscado <= set(_normalizar(s).split()) for s in f[7])]

    def indice_catalogo(self, tipo_servicio: str = "mudanza"):
        from app.ai_agents.enriquecimiento import EntradaCatalogo

        if tipo_servicio != "mudanza":
            return []
        return [EntradaCatalogo(id=f[0], nombre=f[1], categoria=f[2], contenido=f[3], sinonimos=list(f[7]), datos=_item(f)) for f in _SEMILLA]

    def sinonimos_de(self, catalogo_id: str, tipo_servicio: str = "mudanza") -> list[str]:
        return next((list(f[7]) for f in _SEMILLA if f[0] == catalogo_id), [])

    def buscar_objeto(
        self,
        nombre: str,
        categoria: str | None = None,
        contenido: str | None = None,
        tipo_servicio: str = "mudanza",
    ) -> ItemCatalogo | None:
        if tipo_servicio != "mudanza":
            return None
        buscado = _normalizar(nombre)
        if not buscado:
            return None
        cont = _normalizar(contenido) if contenido else None
        cont = _ALIAS_CONTENIDO.get(cont, cont) if cont else None

        candidatos = [
            f for f in _SEMILLA
            if buscado == _normalizar(f[1]) or buscado in {_normalizar(s) for s in f[7]}
        ]
        if categoria:
            candidatos = [f for f in candidatos if f[2] == _normalizar(categoria)]
        if cont:
            con_contenido = [f for f in candidatos if f[3] == cont]
            if not con_contenido and any(f[2] == "cajas" for f in candidatos):
                # Nombre genérico de caja + contenido: buscar la caja de ese contenido.
                con_contenido = [f for f in _SEMILLA if f[2] == "cajas" and f[3] == cont]
            candidatos = con_contenido
        else:
            # Sin contenido explícito: la caja genérica (nunca una caja de ropa "por defecto"); si el propio
            # nombre ya implica el contenido ("caja con libros"), esa es la coincidencia.
            candidatos = [f for f in candidatos if f[3] is None] or candidatos
        return _item(candidatos[0]) if candidatos else None

    def enriquecer_objeto(self, objeto: ObjetoInventario, tipo_servicio: str = "mudanza") -> ObjetoInventario:
        """Misma regla que P2: sin coincidencia no se inventa; caja sin contenido: peso desconocido."""
        hallado = self.buscar_objeto(objeto.nombre, objeto.categoria, objeto.contenido, tipo_servicio)
        if hallado is None:
            falta = objeto.medidas_cm is None or objeto.peso_unitario_kg is None
            return self._con(objeto, requiere_revision=objeto.requiere_revision or falta)

        cambios: dict = {"catalogo_id": hallado.id}
        if objeto.categoria is None:
            cambios["categoria"] = hallado.categoria
        if objeto.origen_medidas is not OrigenDato.USUARIO:
            cambios["medidas_cm"] = hallado.medidas_cm
            cambios["origen_medidas"] = OrigenDato.CATALOGO
        if hallado.categoria == "cajas" and hallado.contenido is None:
            cambios["requiere_revision"] = True
        elif objeto.origen_peso is not OrigenDato.USUARIO:
            cambios["peso_unitario_kg"] = hallado.peso_unitario_kg
            cambios["origen_peso"] = OrigenDato.CATALOGO
        return self._con(objeto, **cambios)

    @staticmethod
    def _con(objeto: ObjetoInventario, **cambios) -> ObjetoInventario:
        # Revalida para que los invariantes de CT-002 (null <=> desconocido) se cumplan siempre.
        return ObjetoInventario.model_validate({**objeto.model_dump(), **cambios})
