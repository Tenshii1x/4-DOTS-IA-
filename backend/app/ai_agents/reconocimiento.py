"""Reglas LOCALES de reconocimiento y conteo (AI-006), independientes del modelo y deterministas.

Complementan el prompt `vision-v3`: un modelo puede nombrar de forma genérica, contar de más o listar como objeto algo que no
lo es. Estas reglas solo miran el TEXTO de las detecciones (nunca interpretan imágenes) y son deliberadamente conservadoras:
- NUNCA inventan cantidades, marcas, modelos, dimensiones ni pesos, ni asignan una variante del catálogo (eso es AI-008).
- NUNCA cambian una cantidad: ante una cantidad sospechosa la dejan y registran la duda.
- Solo DESCARTAN (con motivo, visible en `descartados`) cuando hay EVIDENCIA EXPLÍCITA en el nombre de que no es un objeto transportable
  propio: instalación fija, reflejo, parte de un mueble («cajones de la cómoda») o contenido de una caja ya contada («libros dentro de la
  caja»). Nunca por mera coexistencia (una caja y unos libros en la foto) ni por una palabra suelta («mueble con puertas», «puerta
  desmontada»). Ante la duda CONSERVAN el objeto y registran la incertidumbre (clasificación o posible duplicado).
- Las dudas se registran tipificadas (`clasificacion`, `cantidad`, `visibilidad_parcial`, `variante`, `contenido`, `duplicado`),
  sin porcentajes de confianza, y solo cuando afectan al inventario (no se piden aclaraciones por detalles irrelevantes).
La generación de acciones (`confirmar_cantidad`, `otra_fotografia`…) y la segunda toma son de AI-007.
"""

import re
from dataclasses import dataclass

from app.ai_agents.clasificacion import ClaseContenedor, _normal, clasificar
from app.ai_agents.schemas.analisis import Deteccion, Descarte, IncertidumbreObjeto

_NUM = {"1": "una", "2": "dos", "3": "tres", "4": "cuatro", "5": "cinco", "6": "seis"}
_NUMERO_PLAZAS = {"una": 1, "un": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6}


def _norm(nombre: str) -> str:
    n = re.sub(r"\s+", " ", _normal(nombre)).strip()
    return re.sub(r"\b([1-6])\b", lambda m: _NUM[m.group(1)], n)


# --- elementos que NO son objetos transportables propios ------------------------------------------------------------------

# Elementos que NUNCA se transportan por sí solos. Solo cuentan si son el SUSTANTIVO PRINCIPAL del nombre (al inicio): «mueble de TV con
# puertas» o «armario con puertas» no empiezan por «puerta», así que jamás se evalúan aquí.
_SIEMPRE_FIJO = (r"pared(?:es)?|muros?|pisos?|suelos?|techos?|plafon(?:es)?|escaleras?|vigas?|columnas?|inodoros?|sanitarios?|lavabos?|lavamanos|"
                 r"regaderas?|duchas?|tinas?|banera|encimeras?|mesadas?|interruptores?|enchufes?|tomacorrientes?|zocalos?|rodapies?|chimeneas?|"
                 r"cocina integral|barandales?")
# Elementos que pueden ser fijos o estar sueltos (una puerta desmontada se muda). Se descartan solo con evidencia de que están instalados.
_AMBIGUO = r"puertas?|ventanas?|marcos? de (?:puerta|ventana)"
_INICIO_FIJO = re.compile(rf"^(?:(?:el|la|los|las|un|una|unos|unas) )?(?P<elem>{_SIEMPRE_FIJO}|{_AMBIGUO})\b(?P<resto>.*)$")
_SOLO_AMBIGUO = re.compile(rf"^(?:{_AMBIGUO})$")
# Evidencia de que es transportable: gana siempre sobre cualquier otra regla.
_TRANSPORTABLE = re.compile(r"\b(?:desmontad\w*|portatil(?:es)?|suelt\w*|apoyad\w*|recostad\w*|embalad\w*|de repuesto|nuev\w*|usad\w*|sin instalar|"
                            r"por instalar|para (?:instalar|mudanza)|en (?:una )?caja|enrollad\w*|plegable|movible|cargad\w*)\b")
# Evidencia de que es fijo (para puertas/ventanas): instalación explícita.
_EVIDENCIA_FIJO = re.compile(r"\b(?:empotrad\w*|fij[oa]s?|instalad\w*|integrad\w*|incorporad\w*|de entrada|principal|montad\w* en (?:la )?pared|"
                             r"de la (?:casa|habitacion|recamara|sala|cocina|bano)|del (?:bano|cuarto|balcon)|corredera|del edificio)\b")
_EMPOTRADO = re.compile(r"^(?:(?:el|la|los|las|un|una|unos|unas) )?(?:gabinetes?|closets?|armarios?|roperos?|alacenas?|cocina|estantes?|libreros?|repisas?)\b"
                        r".*\b(?:empotrad\w*|integrad\w*|incorporad\w*)\b")
_REFLEJO = re.compile(r"^(?:el |la |los |las )?reflejos?\b|\bimagen reflejada\b|\breflejad[oa]s? (?:en|de)\b")
_PARTE_MUEBLE = re.compile(r"^(?:\w+ )?(?:cajon(?:es)?|gavetas?|patas?|respaldos?)$")
# Evidencia EXPLÍCITA de que «cajones/gavetas» son del mueble y no objetos aparte.
_PARTE_EXPLICITA = re.compile(r"^(?:los |las |unos |unas )?(?:cajon(?:es)?|gavetas?) (?:de|del) (?:la |el |una |un )?\w+")
_CONTENIDO_PURO = re.compile(r"^(?:(?:los|las|el|la|unos|unas|varios|varias|algunos|algunas) )?(?:libros?|ropa|prendas|utensilios(?: de cocina)?|"
                             r"trastes|platos|vajilla|juguetes|papeles|documentos|cosas|articulos|objetos varios|adornos|zapatos|"
                             r"herramientas|sabanas|cobijas|toallas|cables|revistas|cuadernos)(?: (?:de|del) \w+)?$")
# Evidencia EXPLÍCITA de pertenencia a una caja ya contabilizada (la coexistencia de cajas en la foto NO basta).
_DENTRO_DE_CAJA = re.compile(r"\b(?:dentro|interior|contenido)\b.*\bcajas?\b|\b(?:de|en|dentro de) (?:la|las|una|unas|cada) cajas?\b|\bcontenido de (?:la |las )?cajas?\b")


def _motivo_estructural(n: str) -> tuple[str | None, bool]:
    """(motivo de descarte o None, dudoso). Solo se descarta con evidencia; ante la duda se conserva y se marca."""
    if _TRANSPORTABLE.search(n):
        return None, False
    if _EMPOTRADO.search(n):
        return "elemento_estructural_o_fijo", False
    m = _INICIO_FIJO.match(n)
    if not m:
        return None, False
    if re.fullmatch(_AMBIGUO, m["elem"]):
        if _EVIDENCIA_FIJO.search(m["resto"]):
            return "elemento_estructural_o_fijo", False
        return None, True  # «Puerta», «Ventana grande»: no se sabe si es una instalación o una pieza suelta
    return "elemento_estructural_o_fijo", False


# --- familias y variantes (solo desde el NOMBRE; no se adivina lo que el nombre no dice) ---------------------------------------


@dataclass(frozen=True)
class InfoObjeto:
    familia: str | None
    variante: str | None
    variante_pendiente: bool  # la familia tiene variantes relevantes y el nombre no dice cuál
    plazas: int | None = None


def analizar_nombre(nombre: str) -> InfoObjeto:
    n = _norm(nombre)
    if re.search(r"\b(?:sofas?|sillon(?:es)?|couch|loveseat|seccional\w*|chaise)\b", n):
        if re.search(r"\b(?:en u|forma de u|herradura)\b|\bu\b", n):
            return InfoObjeto("sofa", "en_u", False)
        if re.search(r"\b(?:en l|forma de l|esquinero|l)\b|\bchaise\b", n):
            return InfoObjeto("sofa", "en_l", False)
        if re.search(r"\bloveseat\b", n):  # «loveseat» = sofá de dos plazas
            return InfoObjeto("sofa", "dos_plazas", False, 2)
        m = re.search(r"\b(una|un|uno|dos|tres|cuatro|cinco|seis)\s+plazas?\b|\bde\s+(una|dos|tres)\b", n)
        if m:
            k = _NUMERO_PLAZAS[m.group(1) or m.group(2)]
            return InfoObjeto("sofa", {1: "individual", 2: "dos_plazas", 3: "tres_plazas"}.get(k, f"{k}_plazas"), False, k)
        if re.search(r"\b(?:individual|butaca|poltrona|sillon)\b", n) and not re.search(r"\bsofas?\b", n):
            return InfoObjeto("sofa", "individual", False, 1)
        if re.search(r"\bseccional\w*\b", n):
            return InfoObjeto("sofa", "seccional_sin_forma", True)  # ¿en L o en U?
        return InfoObjeto("sofa", None, True)
    if re.search(r"\blamparas?\b", n):
        if re.search(r"\b(?:pie|piso|alta|torre)\b", n):
            return InfoObjeto("lampara", "de_pie", False)
        if re.search(r"\b(?:mesa|escritorio|buro|velador|chica|mesita)\b", n):
            return InfoObjeto("lampara", "de_mesa", False)
        return InfoObjeto("lampara", None, True)
    if re.search(r"\bplantas?\b|\bmacetas?\b", n):
        t = re.search(r"\b(pequena|chica|mediana|grande)\b", n)
        return InfoObjeto("planta", {"pequena": "pequena", "chica": "pequena"}.get(t.group(1), t.group(1)) if t else None, t is None)
    if re.search(r"\bescritorios?\b", n):
        return InfoObjeto("escritorio", None, False)
    if re.search(r"\bmesas?\b", n) and not re.search(r"\bmesas? de noche\b", n):
        for clave, patron in (("centro", r"\bcentro\b"), ("comedor", r"\bcomedor\b"), ("auxiliar", r"\b(?:lateral|auxiliar|esquinera|mesita)\b"),
                              ("escritorio", r"\b(?:trabajo|computadora|escritorio)\b")):
            if re.search(patron, n):
                return InfoObjeto("mesa", clave, False)
        return InfoObjeto("mesa", None, True)
    if re.search(r"\b(?:torres?|cpus?|gabinete de computadora)\b|\bcomputadora de escritorio\b", n):
        return InfoObjeto("computadora", "torre", False)
    if re.search(r"\bmonitor\w*\b", n):
        return InfoObjeto("computadora", "monitor", False)
    if re.search(r"\bcajas?\b", n) and clasificar(nombre) is ClaseContenedor.CAJA_MUDANZA:
        t = re.search(r"\b(chica|pequena|mediana|grande)\b", n)
        return InfoObjeto("caja", {"pequena": "chica"}.get(t.group(1), t.group(1)) if t else None, False)
    return InfoObjeto(None, None, False)


def _es_contenido_explicito(d: Deteccion) -> bool:
    return bool(_DENTRO_DE_CAJA.search(_norm(d.nombre)))


def _es_caja(d: Deteccion) -> bool:
    """Una unidad de transporte. «Libros dentro de la caja» menciona una caja pero es su contenido, no otra caja."""
    return clasificar(d.nombre, d.categoria) is ClaseContenedor.CAJA_MUDANZA and not _es_contenido_explicito(d)


def _mueble_con_gavetas(d: Deteccion) -> bool:
    return clasificar(d.nombre, d.categoria) is ClaseContenedor.MUEBLE_CON_GAVETAS


@dataclass
class Reconocimiento:
    detecciones: list[Deteccion]
    descartes: list[Descarte]
    incertidumbres: list[IncertidumbreObjeto]


def _dudas_del_modelo(d: Deteccion) -> list[IncertidumbreObjeto]:
    if not d.incertidumbre:
        return []
    return [IncertidumbreObjeto(objeto=d.nombre, tipo=d.tipo_incertidumbre or "otra", texto=d.incertidumbre[:300], origen="modelo")]


def procesar(detecciones: list[Deteccion]) -> Reconocimiento:
    """Aplica las reglas locales a las detecciones de UNA toma. No muta las entradas."""
    hay_cajas = any(_es_caja(d) for d in detecciones)
    hay_mueble_gavetas = any(_mueble_con_gavetas(d) and not _PARTE_MUEBLE.match(_norm(d.nombre)) for d in detecciones)
    conservadas: list[Deteccion] = []
    descartes: list[Descarte] = []
    ambiguas: dict[int, str] = {}  # id(deteccion) -> texto de la duda de pertenencia/instalación
    for d in detecciones:
        n = _norm(d.nombre)
        motivo = None
        if _es_caja(d):
            conservadas.append(d)
            continue
        motivo, dudoso = _motivo_estructural(n)
        if motivo is None and _REFLEJO.search(n):
            motivo = "reflejo"
        elif motivo is None and _PARTE_EXPLICITA.match(n) and hay_mueble_gavetas:
            motivo = "parte_de_mueble"
        elif motivo is None and hay_cajas and _DENTRO_DE_CAJA.search(n):
            motivo = "contenido_de_caja"  # evidencia explícita en el propio nombre; la mera coexistencia con cajas no descarta
        if motivo:
            descartes.append(Descarte(nombre=d.nombre, cantidad=d.cantidad, motivo=motivo))
            continue
        if dudoso:
            ambiguas[id(d)] = "clasificacion|No se sabe si es una instalación fija o una pieza suelta transportable; se conserva."
        elif hay_cajas and _CONTENIDO_PURO.match(n):
            ambiguas[id(d)] = "duplicado|Podría ser contenido de una de las cajas ya contadas o un objeto aparte; se conserva."
        elif hay_mueble_gavetas and _PARTE_MUEBLE.match(n):
            ambiguas[id(d)] = "duplicado|Podría ser parte del mueble con cajones ya contado o una pieza aparte; se conserva."
        conservadas.append(d)

    dudas: list[IncertidumbreObjeto] = []
    vistos: dict[str, int] = {}
    for d in conservadas:
        dudas += _dudas_del_modelo(d)
        propias = {x.tipo for x in _dudas_del_modelo(d)}
        if id(d) in ambiguas and not propias:
            tipo, texto = ambiguas[id(d)].split("|", 1)
            dudas.append(IncertidumbreObjeto(objeto=d.nombre, tipo=tipo, origen="regla_local", texto=texto))
        info = analizar_nombre(d.nombre)
        # Variante: solo se registra si el nombre no la dice y el modelo no la comentó ya.
        if info.variante_pendiente and "variante" not in propias:
            dudas.append(IncertidumbreObjeto(objeto=d.nombre, tipo="variante", origen="regla_local",
                                             texto=_texto_variante(info)))
        # Cantidad sospechosa: tres plazas ×3, un sofá en L/U ×2 o más… (no se corrige: se deja a la confirmación).
        if info.familia == "sofa" and "cantidad" not in propias and d.cantidad >= 2 and (
                (info.plazas is not None and d.cantidad == info.plazas) or info.variante in ("en_l", "en_u", "seccional_sin_forma")):
            dudas.append(IncertidumbreObjeto(objeto=d.nombre, tipo="cantidad", origen="regla_local",
                                             texto="La cantidad podría contar plazas o módulos de un mismo sofá; verificar."))
        if d.cerrada and _es_caja(d) and d.contenido is None and "contenido" not in propias:
            dudas.append(IncertidumbreObjeto(objeto=d.nombre, tipo="contenido", origen="regla_local",
                                             texto="Caja cerrada: su contenido no se ve."))
        clave = _norm(d.nombre) + "|" + str(d.cerrada) + "|" + str(d.contenido)
        vistos[clave] = vistos.get(clave, 0) + 1
        if vistos[clave] == 2 and "duplicado" not in propias:
            dudas.append(IncertidumbreObjeto(objeto=d.nombre, tipo="duplicado", origen="regla_local",
                                             texto="Aparece en más de una fila con el mismo nombre; podría estar contado dos veces."))
    return Reconocimiento(conservadas, descartes, dudas)


def _texto_variante(info: InfoObjeto) -> str:
    return {
        "sofa": "No se distingue la variante del sofá (plazas, en L o en U).",
        "lampara": "No se distingue si la lámpara es de mesa o de pie.",
        "planta": "No se distingue el tamaño de la planta.",
        "mesa": "No se distingue el tipo de mesa (centro, comedor, auxiliar).",
    }.get(info.familia or "", "Variante no especificada.")
