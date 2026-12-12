"""Calidad de evidencia, aclaraciones y segunda fotografía de un grupo (AI-007).

Capa SOBRE el agente de una toma (`AgenteAnalisis`): recibe su `RespuestaAgente` y mantiene el estado de UN grupo
(`EstadoGrupo`: serializable, sin I/O). La persistencia definitiva y los endpoints de producción son de AI-009: aquí solo hay
lógica pura, el laboratorio guarda el estado en el navegador y el backend futuro lo guardará en PostgreSQL.

Qué decide:
- Calidad de evidencia (`NivelEvidencia`): técnicamente inválida (la rechaza `imagenes.py` ANTES del agente: no consume foto),
  insuficiente visual (el modelo pide repetir), insuficiente semántica (foto clara en la que no se reconoce ningún objeto
  transportable), incompleta (clara, con dudas o contenido por aclarar) o suficiente. Una caja cerrada es una foto CLARA:
  genera `confirmar_contenido`, nunca `otra_fotografia`.
- Acciones del contrato real de P2 (`AccionRequerida`): otra_fotografia, confirmar_contenido, confirmar_cantidad, confirmar_peso y
  confirmar_medidas, sin repetir una pregunta ya hecha o contestada.
- Máximo DOS fotografías por grupo. La segunda se integra con el inventario previo sin sumar: lo ya identificado se conserva,
  lo que coincide se cuenta una vez, lo nuevo se añade y lo dudoso se pregunta. Los datos que dio la persona usuaria no se pisan.
- Un fallo técnico (proveedor, red) NO consume fotografía: `registrar_fallo_tecnico`. Repetir la misma imagen tampoco.
- Estados: awaiting_information (hay una pregunta que bloquea), awaiting_confirmation (la persona confirma el inventario),
  manual_review (hace falta una persona del equipo) y failed (fallos técnicos agotados). NUNCA completed/calculating:
  una cotización definitiva exige la confirmación explícita del inventario (AI-009).
- No inventa: ni contenido de cajas, ni pesos, ni medidas, ni cantidades que la persona no haya dicho.
"""

import re
from enum import StrEnum
from typing import Literal

from pydantic import Field, ValidationError

from app.ai_agents import enriquecimiento
from app.ai_agents.evaluacion import clave
from app.ai_agents.reconocimiento import analizar_nombre
from app.ai_agents.schemas.analisis import Coincidencia, ModeloInterno, RespuestaAgente, SolicitudAnalisis
from app.ai_agents.tools.base import BackendTools
from app.ai_agents.schemas.contrato import (
    AccionRequerida,
    Calidad,
    Estado,
    MetodoRespuesta,
    ObjetoInventario,
    OrigenDato,
    PesoRango,
    ResultadoAnalisis,
    TipoAccion,
)

MAX_FOTOS = 2
MAX_FALLOS_TECNICOS = 3  # = MAX_REINTENTOS_TECNICOS de P2 (services/cotizaciones.py): fallos técnicos ACUMULADOS del grupo → manual_review
MAX_OBJETOS = 200  # límite de ResultadoAnalisis (P2)


class NivelEvidencia(StrEnum):
    INVALIDA_TECNICA = "invalida_tecnica"  # no es una imagen utilizable (formato/corrupta): se rechaza antes del agente
    INSUFICIENTE_VISUAL = "insuficiente_visual"  # borrosa, oscura, tapada o lejana
    INSUFICIENTE_SEMANTICA = "insuficiente_semantica"  # nítida, pero no se reconoce ningún objeto transportable
    INCOMPLETA = "incompleta"  # clara, con información por aclarar (cajas cerradas, cantidades dudosas…)
    SUFICIENTE = "suficiente"


class ErrorEvidencia(Exception):
    def __init__(self, codigo: str, mensaje: str):
        super().__init__(mensaje)
        self.codigo, self.mensaje = codigo, mensaje


class Toma(ModeloInterno):
    numero: int = Field(ge=1, le=MAX_FOTOS)
    evidencia_id: str | None = Field(default=None, max_length=60)
    sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    nivel: NivelEvidencia
    calidad: Calidad
    motivo: str = Field(default="", max_length=500)
    objetos_reconocidos: int = Field(ge=0)
    modelo: str | None = Field(default=None, max_length=120)
    simulado: bool | None = None
    request_id: str | None = Field(default=None, max_length=100)


class RespuestaUsuario(ModeloInterno):
    accion_id: str
    tipo: TipoAccion
    objeto_id: str | None = None
    metodo: MetodoRespuesta
    descripcion: str | None = Field(default=None, max_length=1000)
    peso_unitario_kg: float | None = None
    efecto: str = Field(max_length=300)


class ComparacionObjeto(ModeloInterno):
    objeto: str = Field(max_length=120)
    primera: int | None = None
    segunda: int | None = None
    consolidado: int
    resultado: Literal["solo_primera", "solo_segunda", "coincide", "cantidad_distinta", "variante_a_confirmar", "contenido_a_refinar"]
    accion_id: str | None = None


class EstadoGrupo(ModeloInterno):
    """Todo lo que hay que recordar de un grupo entre fotografías y respuestas. Serializable; sin imágenes."""

    cotizacion_id: str = Field(min_length=1, max_length=40)
    grupo_id: str = Field(min_length=1, max_length=60)
    estado: Estado = Estado.AWAITING_IMAGES
    tomas: list[Toma] = Field(default_factory=list, max_length=MAX_FOTOS)
    inventario: list[ObjetoInventario] = Field(default_factory=list, max_length=MAX_OBJETOS)
    acciones: list[AccionRequerida] = Field(default_factory=list, max_length=500)
    respuestas: list[RespuestaUsuario] = Field(default_factory=list, max_length=500)
    datos_usuario: dict[str, list[str]] = Field(default_factory=dict, description="objeto_id → campos que dijo la persona")
    notas: list[str] = Field(default_factory=list, max_length=100)
    comparacion: list[ComparacionObjeto] = Field(default_factory=list, max_length=500)
    revision_humana: bool = False
    motivo_revision: str = Field(default="", max_length=500)
    nivel: NivelEvidencia | None = None
    siguiente_accion: int = Field(default=1, ge=1)
    siguiente_objeto: int = Field(default=1, ge=1)
    reintentos_tecnicos: int = Field(default=0, ge=0, description="Fallos técnicos ACUMULADOS del grupo (no consumen fotografía); como en P2, no se reinician.")
    fallo_reciente: bool = Field(default=False, description="El último análisis falló (estado `failed`) y aún no hubo una toma buena.")
    motivo_fallo: str = Field(default="", max_length=500)
    coincidencias: dict[str, Coincidencia] = Field(default_factory=dict, description="AI-008: objeto_id → cómo se relacionó con el catálogo.")
    catalogo_fuente: str = Field(default="desconocido", max_length=40, description="postgresql (real) | simulado (FakeBackendTools).")
    catalogo_disponible: bool = Field(default=True, description="False: la última consulta al catálogo falló; los datos quedaron pendientes.")


class ResultadoGrupo(ModeloInterno):
    resultado: ResultadoAnalisis
    estado_grupo: EstadoGrupo
    nivel_evidencia: NivelEvidencia | None
    fotos_usadas: int
    fotos_restantes: int
    comparacion: list[ComparacionObjeto]
    motivo_revision: str
    acciones_nuevas: list[str]
    reintentos_tecnicos: int


def nuevo_estado(cotizacion_id: str, grupo_id: str) -> EstadoGrupo:
    return EstadoGrupo(cotizacion_id=cotizacion_id, grupo_id=grupo_id)


def fotos_restantes(estado: EstadoGrupo) -> int:
    return max(0, MAX_FOTOS - len(estado.tomas))


def verificar_foto_permitida(estado: EstadoGrupo, sha256: str | None = None) -> None:
    """Antes de gastar una llamada: ¿se puede aceptar otra fotografía en este grupo?"""
    if estado.reintentos_tecnicos >= MAX_FALLOS_TECNICOS:  # P2: 429 reintentos_agotados
        raise ErrorEvidencia("reintentos_agotados", f"El análisis falló {estado.reintentos_tecnicos} veces para este grupo; quedó en revisión manual. No se aceptan más análisis.")
    if len(estado.tomas) >= MAX_FOTOS:
        raise ErrorEvidencia("limite_de_fotos", f"Máximo {MAX_FOTOS} fotografías por grupo: no se admite una tercera. Aclara por descripción o pasa a revisión humana.")
    if sha256 and any(t.sha256 == sha256 for t in estado.tomas):
        raise ErrorEvidencia("foto_ya_analizada", "Esa fotografía ya se analizó en este grupo: no cuenta como una nueva.")


def solicitud_siguiente(estado: EstadoGrupo, **kw) -> SolicitudAnalisis:
    """Solicitud del agente para la PRÓXIMA fotografía del grupo (el número de toma lo manda el estado, no el cliente)."""
    verificar_foto_permitida(estado, kw.get("imagenes") and kw["imagenes"][0].sha256)
    return SolicitudAnalisis(cotizacion_id=estado.cotizacion_id, grupo_id=estado.grupo_id, intento=len(estado.tomas) + 1, **kw)


# --- calidad de la evidencia ---------------------------------------------------------------------------------------------------


def _nivel(r: RespuestaAgente, hay_acciones_contenido: bool) -> NivelEvidencia:
    if r.resultado.calidad is Calidad.REPETIR:
        return NivelEvidencia.INSUFICIENTE_VISUAL
    if not r.resultado.objetos:
        return NivelEvidencia.INSUFICIENTE_SEMANTICA
    dudas = {d.tipo for d in r.incertidumbres_detalle}
    if hay_acciones_contenido or dudas & {"cantidad", "duplicado", "clasificacion", "visibilidad_parcial", "variante"}:
        return NivelEvidencia.INCOMPLETA
    return NivelEvidencia.SUFICIENTE


def _motivo_insuficiente(nivel: NivelEvidencia, motivo: str) -> str:
    if nivel is NivelEvidencia.INSUFICIENTE_SEMANTICA:
        return "No se reconoció ningún objeto transportable en la fotografía."
    return motivo or "La fotografía no es suficiente para reconocer los objetos."


# --- construcción de acciones ------------------------------------------------------------------------------------------------------


def _recortar(texto: str, n: int = 500) -> str:
    return texto if len(texto) <= n else texto[: n - 1] + "…"


class _Acciones:
    """Crea acciones sin repetir ni preguntar de nuevo lo ya contestado."""

    def __init__(self, estado: EstadoGrupo):
        self.e = estado
        self.nuevas: list[str] = []

    def _existe(self, tipo: TipoAccion, objeto_id: str | None) -> bool:
        return any(a.tipo is tipo and a.objeto_id == objeto_id for a in self.e.acciones) or any(
            r.tipo is tipo and r.objeto_id == objeto_id for r in self.e.respuestas)

    def agregar(self, tipo: TipoAccion, objeto_id: str | None, pregunta: str, metodos: list[MetodoRespuesta], bloquea: bool) -> str | None:
        if self._existe(tipo, objeto_id):
            return None
        if len(self.e.tomas) >= MAX_FOTOS and MetodoRespuesta.FOTOGRAFIA in metodos:
            metodos = [m for m in metodos if m is not MetodoRespuesta.FOTOGRAFIA]
        if not metodos:
            return None
        aid = f"act-{self.e.siguiente_accion:03d}"
        self.e.siguiente_accion += 1
        self.e.acciones.append(AccionRequerida(id=aid, objeto_id=objeto_id, grupo_id=self.e.grupo_id, tipo=tipo, pregunta=_recortar(pregunta),
                                               metodos_permitidos=metodos, bloquea_cotizacion=bloquea))
        self.nuevas.append(aid)
        return aid


def _obj(e: EstadoGrupo, objeto_id: str | None) -> ObjetoInventario | None:
    return next((o for o in e.inventario if o.id == objeto_id), None)


def _con(o: ObjetoInventario, **cambios) -> ObjetoInventario:
    return ObjetoInventario.model_validate({**o.model_dump(), **cambios})


def _es_caja_sin_contenido(o: ObjetoInventario) -> bool:
    return o.contenido is None and analizar_nombre(o.nombre).familia == "caja"


def _plural(n: int, uno: str, varios: str) -> str:
    return uno if n == 1 else varios


def _pregunta_peso(e: EstadoGrupo, o: ObjetoInventario) -> str:
    c = e.coincidencias.get(o.id or "")
    if c is not None and c.tipo == "variante_ambigua" and c.candidatos:
        return (f"«{o.nombre}» puede ser {', '.join(c.candidatos[:5])}. Descríbelo (por ejemplo, «de tres plazas») o indica cuánto pesa aproximadamente; "
                "si no lo sabes, indícalo.")
    return f"¿Cuánto pesa aproximadamente «{o.nombre}»? Si no lo sabes, indícalo."


def _acciones_de_datos_faltantes(e: EstadoGrupo, ac: _Acciones) -> None:
    """Peso/medidas solo de objetos a los que el catálogo no pudo completar. Una pregunta por objeto, no bloquea.

    Una caja de contenido desconocido NO genera pregunta de peso (la de contenido ya admite peso manual); una caja con contenido
    sin referencia en el catálogo sí.
    """
    for o in e.inventario:
        if _obj_con_contenido_pendiente(e, o) or (_es_caja_sin_contenido(o) and o.peso_unitario_kg is None):
            continue
        if o.peso_unitario_kg is None:
            ac.agregar(TipoAccion.CONFIRMAR_PESO, o.id, _pregunta_peso(e, o),
                       [MetodoRespuesta.PESO_MANUAL, MetodoRespuesta.DESCRIPCION, MetodoRespuesta.DESCONOCIDO], False)
        elif o.medidas_cm is None:
            ac.agregar(TipoAccion.CONFIRMAR_MEDIDAS, o.id, f"¿Cuáles son las medidas aproximadas de «{o.nombre}» (largo, ancho y alto en cm)?",
                       [MetodoRespuesta.DESCRIPCION, MetodoRespuesta.DESCONOCIDO], False)


def _depurar_acciones(e: EstadoGrupo) -> None:
    """Tras enriquecer: se retiran SOLO las preguntas de peso/medidas que el catálogo o la persona ya resolvieron. Las demás se conservan."""
    def vigente(a: AccionRequerida) -> bool:
        o = _obj(e, a.objeto_id)
        if o is None:
            return a.objeto_id is None or a.tipo is not TipoAccion.CONFIRMAR_PESO  # el objeto ya no existe: la pregunta no tiene sentido
        if a.tipo is TipoAccion.CONFIRMAR_PESO:
            return o.peso_unitario_kg is None
        if a.tipo is TipoAccion.CONFIRMAR_MEDIDAS:
            return o.medidas_cm is None
        return True
    e.acciones = [a for a in e.acciones if vigente(a)]


def _contenido_de(o: ObjetoInventario) -> str | None:
    """Contenido de una caja: el campo `contenido` o, si el modelo lo escribió en el nombre, la parte tras «con»."""
    if o.contenido:
        return o.contenido
    m = re.search(r"\bcajas?\b.*?\bcon\s+(.+)$", o.nombre, re.I)
    return m.group(1).strip() if m else None


def _obj_con_contenido_pendiente(e: EstadoGrupo, o: ObjetoInventario) -> bool:
    return any(a.tipo is TipoAccion.CONFIRMAR_CONTENIDO and a.objeto_id == o.id for a in e.acciones)


def _pregunta_contenido(o: ObjetoInventario) -> str:
    return f"¿Qué contienen las {o.cantidad} cajas cerradas?" if o.cantidad > 1 else "¿Qué contiene la caja cerrada?"


# --- integración de la segunda fotografía ----------------------------------------------------------------------------------------


def _relacion(a: str, b: str) -> Literal["igual", "posible"] | None:
    """Relación entre dos nombres: `igual` (mismo tipo), `posible` (una variante sin precisar: «Sofá» ~ «Sofá de tres plazas») o None."""
    if clave(a) == clave(b):
        return "igual"
    ia, ib = analizar_nombre(a), analizar_nombre(b)
    if ia.familia is None or ia.familia != ib.familia:
        return None
    if ia.variante is not None and ia.variante == ib.variante:
        return "igual"
    if ia.variante is None or ib.variante is None:
        return "posible"
    return None


def _integrar_segunda(e: EstadoGrupo, nuevos: list[ObjetoInventario], contenido_nuevos: set[str], ac: _Acciones,
                      coin: dict[str, Coincidencia] | None = None) -> None:
    """Fusiona los objetos de la 2.ª foto con el inventario previo: NUNCA suma; conserva; pregunta lo dudoso."""
    coin = coin or {}
    previos = {o.id for o in e.inventario}  # solo se emparejan con objetos de la primera foto
    usados: set[str] = set()
    comparacion: list[ComparacionObjeto] = []
    coincidentes: list[str] = []
    refinamientos: list[tuple[str, int]] = []
    for n in nuevos:
        candidatos = [(o, _relacion(o.nombre, n.nombre)) for o in e.inventario if o.id not in usados and o.id in previos]
        cand = next(((o, r) for o, r in candidatos if r == "igual"), None) or next(((o, r) for o, r in candidatos if r == "posible"), None)
        contenido_n = _contenido_de(n)
        cajas_previas = [o for o in e.inventario if analizar_nombre(o.nombre).familia == "caja" and o.contenido is None and o.id in previos]
        if contenido_n and analizar_nombre(n.nombre).familia == "caja" and cajas_previas and all(o.cantidad != n.cantidad for o in cajas_previas):
            # Cajas CON contenido en la 2.ª foto mientras la 1.ª tiene cajas de contenido desconocido: probablemente son las MISMAS
            # cajas. No se añaden (13 en lugar de 8); el reparto del contenido se pregunta y lo consolida la persona (AI-008 lo automatiza).
            refinamientos.append((contenido_n, n.cantidad))
            comparacion.append(ComparacionObjeto(objeto=n.nombre, segunda=n.cantidad, consolidado=0, resultado="contenido_a_refinar"))
            continue
        if cand is None:
            if len(e.inventario) >= MAX_OBJETOS:
                _pedir_revision(e, f"El inventario superaría {MAX_OBJETOS} objetos; se omitió «{n.nombre}».")
                continue
            nuevo = _con(n, id=f"obj-{e.siguiente_objeto:03d}", grupo_id=e.grupo_id)
            e.siguiente_objeto += 1
            e.inventario.append(nuevo)
            if n.id in coin:
                e.coincidencias[nuevo.id] = coin[n.id].model_copy(update={"objeto_id": nuevo.id})
            usados.add(nuevo.id)
            comparacion.append(ComparacionObjeto(objeto=nuevo.nombre, segunda=n.cantidad, consolidado=n.cantidad, resultado="solo_segunda"))
            if n.id in contenido_nuevos and _es_caja_sin_contenido(nuevo):
                ac.agregar(TipoAccion.CONFIRMAR_CONTENIDO, nuevo.id, _pregunta_contenido(nuevo), _METODOS_CONTENIDO, True)
                _marcar_revision(e, nuevo.id)
            continue
        previo, rel = cand
        usados.add(previo.id)
        # Regla §6.3: ante cantidades distintas se CONSERVA la previa (nunca se suma ni se adopta la nueva sin confirmación).
        cantidad = previo.cantidad
        cambios: dict = {}
        # Una segunda foto más específica («Sofá» → «Sofá de tres plazas») mejora el nombre, salvo que la persona lo haya fijado.
        if rel == "posible" and analizar_nombre(previo.nombre).variante is None and not e.datos_usuario.get(previo.id):
            cambios.update(nombre=n.nombre, catalogo_id=n.catalogo_id, medidas_cm=n.medidas_cm, origen_medidas=n.origen_medidas,
                           peso_unitario_kg=n.peso_unitario_kg if previo.origen_peso is not OrigenDato.USUARIO else previo.peso_unitario_kg,
                           origen_peso=n.origen_peso if previo.origen_peso is not OrigenDato.USUARIO else previo.origen_peso)
        if previo.contenido is None and n.contenido and n.cantidad == previo.cantidad:  # mismo nº de cajas: el contenido visible las describe a todas
            cambios["contenido"] = n.contenido
        aid = None
        if rel == "posible":
            resultado = "variante_a_confirmar"
            aid = ac.agregar(TipoAccion.CONFIRMAR_CANTIDAD, previo.id,
                             f"En la primera foto aparece «{previo.nombre}» y en la segunda «{n.nombre}». ¿Es el mismo objeto o hay otro distinto?",
                             _METODOS_CANTIDAD, False)
            cambios["requiere_revision"] = True
            if "catalogo_id" in cambios and n.id in coin:  # el nombre más específico trae también su coincidencia con el catálogo
                e.coincidencias[previo.id] = coin[n.id].model_copy(update={"objeto_id": previo.id})
        elif n.cantidad != previo.cantidad:
            resultado = "cantidad_distinta"
            aid = ac.agregar(TipoAccion.CONFIRMAR_CANTIDAD, previo.id,
                             f"En la primera foto se contaron {previo.cantidad} y en la segunda {n.cantidad} de «{previo.nombre}». "
                             f"No las sumamos: mantenemos {cantidad}. ¿Cuántas hay en total?", _METODOS_CANTIDAD, False)
            cambios["requiere_revision"] = True
        else:
            resultado = "coincide"
            coincidentes.append(previo.nombre)
        i = e.inventario.index(previo)
        e.inventario[i] = _con(previo, **cambios)
        if n.id in contenido_nuevos and e.inventario[i].contenido is None and _es_caja_sin_contenido(e.inventario[i]) and not _obj_con_contenido_pendiente(e, e.inventario[i]):
            ac.agregar(TipoAccion.CONFIRMAR_CONTENIDO, previo.id, _pregunta_contenido(e.inventario[i]), _METODOS_CONTENIDO, True)
        comparacion.append(ComparacionObjeto(objeto=previo.nombre, primera=previo.cantidad, segunda=n.cantidad, consolidado=cantidad, resultado=resultado,
                                             accion_id=aid))
    if refinamientos:
        detalle = ", ".join(f"{c} ×{k}" for c, k in refinamientos)
        e.notas.append(f"La segunda foto muestra cajas con contenido ({detalle}); no se sumaron a las de la primera.")
        for i, a in enumerate(e.acciones):
            if a.tipo is TipoAccion.CONFIRMAR_CONTENIDO and _recortar(a.pregunta).find("segunda foto") < 0:
                e.acciones[i] = a.model_copy(update={"pregunta": _recortar(f"{a.pregunta} En la segunda foto se ven cajas con: {detalle}. No las sumamos a las anteriores; confirma el reparto.")})
    for o in e.inventario:  # lo previo que no aparece en la segunda foto se CONSERVA tal cual
        if o.id not in usados and o.id in previos:
            comparacion.append(ComparacionObjeto(objeto=o.nombre, primera=o.cantidad, consolidado=o.cantidad, resultado="solo_primera"))
    if coincidentes:
        ac.agregar(TipoAccion.CONFIRMAR_CANTIDAD, None,
                   f"La segunda foto muestra {len(coincidentes)} {_plural(len(coincidentes), 'objeto que ya estaba', 'objetos que ya estaban')} "
                   f"en la primera ({', '.join(coincidentes[:6])}{'…' if len(coincidentes) > 6 else ''}) y los contamos una sola vez. "
                   "Si alguno es en realidad otra unidad distinta, corrige su cantidad o descríbelo.", _METODOS_CANTIDAD, False)
    e.comparacion = comparacion


_METODOS_CONTENIDO = [MetodoRespuesta.DESCRIPCION, MetodoRespuesta.FOTOGRAFIA, MetodoRespuesta.PESO_MANUAL, MetodoRespuesta.DESCONOCIDO]
_METODOS_CANTIDAD = [MetodoRespuesta.DESCRIPCION, MetodoRespuesta.DESCONOCIDO]


def _marcar_revision(e: EstadoGrupo, objeto_id: str) -> None:
    i = next(k for k, o in enumerate(e.inventario) if o.id == objeto_id)
    e.inventario[i] = _con(e.inventario[i], requiere_revision=True)


def _pedir_revision(e: EstadoGrupo, motivo: str) -> None:
    e.revision_humana = True
    e.motivo_revision = _recortar(f"{e.motivo_revision} {motivo}".strip(), 500)


# --- estado y resultado -------------------------------------------------------------------------------------------------------------


def _estado_final(e: EstadoGrupo) -> Estado:
    if e.revision_humana:
        return Estado.MANUAL_REVIEW
    if e.fallo_reciente:
        return Estado.FAILED
    if any(a.bloquea_cotizacion for a in e.acciones):
        return Estado.AWAITING_INFORMATION
    return Estado.AWAITING_CONFIRMATION


def _refrescar_preguntas(e: EstadoGrupo) -> None:
    """La pregunta de contenido nombra la cantidad: si cambió (2.ª foto, corrección), se actualiza sin crear otra acción."""
    for i, a in enumerate(e.acciones):
        o = _obj(e, a.objeto_id)
        if a.tipo is TipoAccion.CONFIRMAR_CONTENIDO and o is not None and not a.pregunta.startswith(_pregunta_contenido(o)):
            e.acciones[i] = a.model_copy(update={"pregunta": _pregunta_contenido(o)})


def _resultado(e: EstadoGrupo, nuevas: list[str]) -> ResultadoGrupo:
    _refrescar_preguntas(e)
    e.estado = _estado_final(e)
    pide_foto = any(a.tipo is TipoAccion.OTRA_FOTOGRAFIA for a in e.acciones)
    ultima = e.tomas[-1] if e.tomas else None
    motivo = e.motivo_revision or (ultima.motivo if ultima and (pide_foto or ultima.nivel in (NivelEvidencia.INSUFICIENTE_VISUAL, NivelEvidencia.INSUFICIENTE_SEMANTICA)) else "")
    if e.estado is Estado.FAILED:
        motivo = e.motivo_fallo or "El análisis no se pudo completar; vuelve a intentarlo."
    publico = ResultadoAnalisis(
        cotizacion_id=e.cotizacion_id, grupo_id=e.grupo_id, intento=max(1, len(e.tomas)), estado=e.estado,
        calidad=Calidad.REPETIR if pide_foto else Calidad.OK, motivo=_recortar(motivo or "Solicita otra fotografía." if pide_foto else motivo),
        objetos=[o.model_copy() for o in e.inventario], acciones_requeridas=[a.model_copy() for a in e.acciones])
    return ResultadoGrupo(resultado=publico, estado_grupo=e.model_copy(deep=True), nivel_evidencia=e.nivel, fotos_usadas=len(e.tomas),
                          fotos_restantes=fotos_restantes(e), comparacion=list(e.comparacion), motivo_revision=e.motivo_revision,
                          acciones_nuevas=nuevas, reintentos_tecnicos=e.reintentos_tecnicos)


def incorporar_toma(estado: EstadoGrupo | None, respuesta: RespuestaAgente, *, sha256: str | None = None, evidencia_id: str | None = None,
                    accion_id: str | None = None) -> ResultadoGrupo:
    """Integra la respuesta del agente para la siguiente fotografía del grupo. No muta `estado`."""
    r = respuesta.resultado
    e = (estado or nuevo_estado(r.cotizacion_id, r.grupo_id)).model_copy(deep=True)
    if (e.cotizacion_id, e.grupo_id) != (r.cotizacion_id, r.grupo_id):
        raise ErrorEvidencia("grupo_distinto", "La respuesta del agente es de otro grupo o cotización.")
    verificar_foto_permitida(e, sha256)
    if r.intento != len(e.tomas) + 1:
        raise ErrorEvidencia("intento_incoherente", f"La respuesta es de la toma {r.intento} pero el grupo espera la {len(e.tomas) + 1}.")
    if accion_id is not None:
        pendiente = next((a for a in e.acciones if a.id == accion_id), None)
        if pendiente is None:
            raise ErrorEvidencia("accion_desconocida", f"No hay una acción pendiente «{accion_id}» en este grupo.")
        if MetodoRespuesta.FOTOGRAFIA not in pendiente.metodos_permitidos:
            raise ErrorEvidencia("metodo_no_permitido", "Esa acción no admite una fotografía como respuesta.")

    ac = _Acciones(e)
    coin = {c.objeto_id: c for c in respuesta.coincidencias if c.objeto_id}
    e.catalogo_fuente, e.catalogo_disponible = respuesta.catalogo_fuente, respuesta.catalogo_disponible
    if not respuesta.catalogo_disponible and r.objetos:
        e.notas.append("El catálogo no estaba disponible: dimensiones y pesos quedaron pendientes (no se usó otro catálogo).")
    contenido_base = {a.objeto_id for a in r.acciones_requeridas if a.tipo is TipoAccion.CONFIRMAR_CONTENIDO}
    nivel = _nivel(respuesta, bool(contenido_base))
    insuficiente = nivel in (NivelEvidencia.INSUFICIENTE_VISUAL, NivelEvidencia.INSUFICIENTE_SEMANTICA)
    toma = Toma(numero=len(e.tomas) + 1, evidencia_id=evidencia_id, sha256=sha256, nivel=nivel, calidad=r.calidad,
                motivo=_motivo_insuficiente(nivel, r.motivo) if insuficiente else r.motivo,
                objetos_reconocidos=len(r.objetos), modelo=respuesta.meta.modelo, simulado=respuesta.meta.simulado, request_id=respuesta.meta.request_id)
    e.tomas.append(toma)
    e.fallo_reciente, e.motivo_fallo = False, ""
    e.nivel = nivel
    e.comparacion = []
    # La nueva fotografía contesta cualquier petición de «otra fotografía» (la acción de contenido sigue pendiente: una foto no la llena).
    e.acciones = [a for a in e.acciones if a.tipo is not TipoAccion.OTRA_FOTOGRAFIA]
    if accion_id and not any(a.id == accion_id for a in e.acciones):
        e.respuestas.append(RespuestaUsuario(accion_id=accion_id, tipo=TipoAccion.OTRA_FOTOGRAFIA, metodo=MetodoRespuesta.FOTOGRAFIA, efecto="Nueva fotografía recibida."))
    suficiente = not insuficiente

    if toma.numero == 1:
        e.inventario = [o.model_copy() for o in r.objetos]
        e.siguiente_objeto = len(e.inventario) + 1
        e.coincidencias = dict(coin)
        if suficiente or e.inventario:
            for o in e.inventario:
                if o.id in contenido_base and o.contenido is None:
                    ac.agregar(TipoAccion.CONFIRMAR_CONTENIDO, o.id, _pregunta_contenido(o), _METODOS_CONTENIDO, True)
        _acciones_de_cantidad(e, respuesta, ac)
        if not suficiente:
            motivo = _motivo_insuficiente(nivel, r.motivo)
            ac.agregar(TipoAccion.OTRA_FOTOGRAFIA, None, f"{motivo} Toma otra fotografía con buena luz y enfoque, mostrando los objetos completos.",
                       [MetodoRespuesta.FOTOGRAFIA, MetodoRespuesta.DESCRIPCION, MetodoRespuesta.DESCONOCIDO], True)
    else:
        if not suficiente:
            # 2.ª foto insuficiente: se CONSERVA el inventario previo; no se pide una tercera.
            motivo = _motivo_insuficiente(nivel, r.motivo)
            primera_util = e.tomas[0].nivel not in (NivelEvidencia.INSUFICIENTE_VISUAL, NivelEvidencia.INSUFICIENTE_SEMANTICA)
            if not e.inventario or not primera_util:
                _pedir_revision(e, f"Ninguna de las dos fotografías fue suficiente ({motivo.rstrip('.')}). Revisión humana.")
            else:
                e.notas.append(f"La segunda fotografía no fue suficiente: {motivo} Se conserva el inventario de la primera.")
        else:
            _integrar_segunda(e, list(r.objetos), contenido_base, ac, coin)
            _acciones_de_cantidad(e, respuesta, ac, solo_nuevos=True)
            if not e.inventario:
                _pedir_revision(e, "No se pudo construir un inventario con las dos fotografías.")
    _ajustar_metodos_sin_fotos(e)
    _depurar_acciones(e)
    if suficiente and not e.revision_humana:
        _acciones_de_datos_faltantes(e, ac)
    return _resultado(e, ac.nuevas)


def _acciones_de_cantidad(e: EstadoGrupo, respuesta: RespuestaAgente, ac: _Acciones, solo_nuevos: bool = False) -> None:
    """confirmar_cantidad por dudas de cantidad/duplicado de la propia fotografía (una por objeto, sin repetir)."""
    for d in respuesta.incertidumbres_detalle:
        if d.tipo not in ("cantidad", "duplicado"):
            continue
        o = next((x for x in e.inventario if x.nombre == d.objeto or _relacion(x.nombre, d.objeto) == "igual"), None)
        if o is None:
            continue
        if d.tipo == "duplicado":
            pregunta = f"«{o.nombre}» podría estar ya incluido en otro objeto de la foto (por ejemplo, como contenido de una caja). ¿Es un objeto aparte?"
        else:
            pregunta = f"¿Cuántas unidades de «{o.nombre}» hay realmente? Se contaron {o.cantidad}."
        ac.agregar(TipoAccion.CONFIRMAR_CANTIDAD, o.id, pregunta, _METODOS_CANTIDAD, False)


def _ajustar_metodos_sin_fotos(e: EstadoGrupo) -> None:
    """Agotadas las dos fotografías, ninguna acción pendiente ofrece «fotografía»; las de «otra fotografía» se eliminan."""
    if len(e.tomas) < MAX_FOTOS:
        return
    nuevas = []
    for a in e.acciones:
        if a.tipo is TipoAccion.OTRA_FOTOGRAFIA:
            continue
        metodos = [m for m in a.metodos_permitidos if m is not MetodoRespuesta.FOTOGRAFIA] or [MetodoRespuesta.DESCRIPCION, MetodoRespuesta.DESCONOCIDO]
        nuevas.append(a.model_copy(update={"metodos_permitidos": metodos}))
    e.acciones = nuevas


# --- respuestas de la persona usuaria ------------------------------------------------------------------------------------------------

_NUMEROS = {"un": 1, "uno": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8, "nueve": 9, "diez": 10}


def _cantidad_de(texto: str) -> int | None:
    """Un número inequívoco (1–500) en el texto; si hay varios distintos o ninguno, None (no se adivina)."""
    t = texto.lower()
    valores = {int(x) for x in re.findall(r"\b\d{1,3}\b", t)} | {v for k, v in _NUMEROS.items() if re.search(rf"\b{k}\b", t)}
    valores = {v for v in valores if 1 <= v <= 500}
    return valores.pop() if len(valores) == 1 else None


def _marcar_dato_usuario(e: EstadoGrupo, objeto_id: str, campo: str) -> None:
    campos = e.datos_usuario.setdefault(objeto_id, [])
    if campo not in campos:
        campos.append(campo)


def _dimension_aproximada(e: EstadoGrupo, o: ObjetoInventario) -> bool:
    """Las medidas/peso del catálogo son de un artículo aproximado (tamaño o variante asumidos): resolver otro dato (el peso, la cantidad)
    NO quita esa incertidumbre."""
    c = e.coincidencias.get(o.id or "")
    return c is not None and c.tipo == "aproximada"


def _enriquecer_en_estado(e: EstadoGrupo, o: ObjetoInventario, herramientas: BackendTools | None) -> ObjetoInventario:
    """Vuelve a consultar el catálogo (AI-008) tras un dato nuevo de la persona. Sin herramientas no hace nada; si el catálogo falla, el
    objeto conserva lo que tenía y queda a revisión (no se usa otro catálogo). Nunca pisa datos con `origen = usuario` (lo garantiza P2)."""
    if herramientas is None:
        return o
    try:
        nuevo, c = enriquecimiento.enriquecer(o, herramientas)
    except enriquecimiento.CatalogoNoDisponible:
        e.catalogo_disponible = False
        e.notas.append(f"El catálogo no estaba disponible al consultar «{o.nombre}»: dimensiones y peso quedan pendientes.")
        return _con(o, requiere_revision=True)
    e.catalogo_disponible, e.catalogo_fuente = True, c.fuente_catalogo
    e.coincidencias[o.id] = c
    return nuevo


_CIFRA = r"\d{1,3}|" + "|".join(sorted(_NUMEROS, key=len, reverse=True))


def _reparto_cajas(texto: str, cantidad: int) -> list[tuple[int, str]] | None:
    """Reparto EXPLÍCITO del contenido de varias cajas («2 de ropa, 2 de libros y 1 de utensilios»).

    None si la persona no indicó cuántas cajas tienen cada contenido (entonces NO se reparte nada). Con cifras, la suma debe ser
    exactamente `cantidad` y todos los tramos deben llevar cifra; si no, `respuesta_invalida` (la acción sigue pendiente).
    """
    tramos = [t.strip() for t in re.split(r"\s*(?:,|;|\by\b|\be\b)\s*", texto.lower()) if t.strip()]
    patron = re.compile(rf"^(?P<n>{_CIFRA})\s*(?:cajas?\s*)?(?:de|con)?\s*(?P<c>[^\d].*)$")
    pares = [(patron.match(t)) for t in tramos]
    con_cifra = [m for m in pares if m]
    if not con_cifra:
        return None
    if len(con_cifra) != len(tramos):
        raise ErrorEvidencia("respuesta_invalida", "Indica cuántas cajas tiene cada contenido (por ejemplo «2 de ropa, 2 de libros y 1 de utensilios»).")
    grupos = [(int(m["n"]) if m["n"].isdigit() else _NUMEROS[m["n"]], m["c"].strip()) for m in con_cifra]
    if any(n < 1 for n, _ in grupos) or any(not c for _, c in grupos):
        raise ErrorEvidencia("respuesta_invalida", "Cada contenido necesita una cantidad de cajas mayor que cero.")
    total = sum(n for n, _ in grupos)
    if total != cantidad:
        raise ErrorEvidencia("respuesta_invalida", f"El reparto suma {total} cajas y hay {cantidad}. Debe sumar exactamente {cantidad}; no se reparte nada por tu cuenta.")
    if len(grupos) == 1:
        return None  # «5 cajas de ropa»: todas llevan lo mismo, no hay nada que separar
    return grupos


def _separar_cajas(e: EstadoGrupo, o: ObjetoInventario, grupos: list[tuple[int, str]], herramientas: BackendTools | None) -> str:
    """Divide una línea de cajas en una línea por contenido (reparto indicado por la persona). La suma de cajas se conserva."""
    if len(e.inventario) + len(grupos) - 1 > MAX_OBJETOS:
        raise ErrorEvidencia("respuesta_invalida", f"El inventario superaría {MAX_OBJETOS} objetos.")
    campos_base = [c for c in e.datos_usuario.get(o.id, []) if c != "contenido"]
    ids: list[str] = []
    posicion = e.inventario.index(o)
    for k, (n, contenido) in enumerate(grupos):
        if k == 0:
            nuevo_id = o.id
        else:
            nuevo_id = f"obj-{e.siguiente_objeto:03d}"
            e.siguiente_objeto += 1
        linea = _con(o, id=nuevo_id, cantidad=n, contenido=contenido[:200], requiere_revision=False)
        linea = _enriquecer_en_estado(e, linea, herramientas)
        if k == 0:
            e.inventario[posicion] = linea
        else:
            e.inventario.insert(posicion + k, linea)
        e.datos_usuario[nuevo_id] = [*dict.fromkeys([*campos_base, "contenido", "cantidad"])]
        ids.append(nuevo_id)
    return ", ".join(f"{n} de {c}" for n, c in grupos)


def _resolver_variante(e: EstadoGrupo, o: ObjetoInventario, texto: str, herramientas: BackendTools) -> bool:
    """La persona aclaró la variante de un objeto sin datos de catálogo («de tres plazas»): se vuelve a buscar con ese nombre.
    Solo se acepta una coincidencia exacta o por sinónimo (nunca una aproximada ni ambigua). Devuelve si se aplicó."""
    familia = analizar_nombre(o.nombre).familia
    texto = texto.strip()
    propuestas = [texto] if texto else []
    combinada = f"{o.nombre} {texto}".strip()
    if combinada not in propuestas and not (familia and analizar_nombre(texto).familia == familia):
        propuestas.append(combinada)
    for propuesto in propuestas:
        try:
            nuevo, c = enriquecimiento.enriquecer(_con(o, nombre=propuesto[:120]), herramientas)
        except enriquecimiento.CatalogoNoDisponible:
            e.catalogo_disponible = False
            e.notas.append(f"El catálogo no estaba disponible al aclarar «{o.nombre}».")
            return False
        if c.tipo in ("exacta", "sinonimo"):  # nunca una aproximada ni una ambigua
            # AI-010.B: la frase de la persona («de 6 personas») solo IDENTIFICA la variante; no es el nombre del objeto. Se usa el nombre
            # canónico del artículo del catálogo, salvo que la persona ya hubiera fijado un nombre propio (entonces se conserva el suyo).
            previa = e.coincidencias.get(o.id)
            nombre_propio = "nombre" in e.datos_usuario.get(o.id, []) and not (previa is not None and previa.nombre_catalogo == o.nombre)
            nombre = o.nombre if nombre_propio else (c.nombre_catalogo or propuesto)[:120]
            e.coincidencias[o.id] = c.model_copy(update={"nombre": nombre})
            e.catalogo_disponible = True
            _reemplazar(e, o, {**nuevo.model_dump(), "nombre": nombre})
            _marcar_dato_usuario(e, o.id, "nombre")  # la variante la eligió la persona: una segunda foto no la cambia
            return True
        e.coincidencias[o.id] = c.model_copy(update={"nombre": o.nombre})
    return False


def reenriquecer(estado: EstadoGrupo, herramientas: BackendTools) -> ResultadoGrupo:
    """Reintenta el catálogo para los objetos que quedaron sin enriquecer porque no estaba disponible. No muta `estado`.

    Solo toca esos objetos; no cambia cantidades, nombres, ids ni datos de la persona."""
    e = estado.model_copy(deep=True)
    pendientes = [o for o in e.inventario if (e.coincidencias.get(o.id or "") or Coincidencia(nombre="", tipo="exacta")).tipo == "catalogo_no_disponible"]
    if pendientes:
        nuevos, coins, ok = enriquecimiento.enriquecer_lote(pendientes, herramientas)
        e.catalogo_disponible = ok
        if ok:
            for viejo, nuevo, c in zip(pendientes, nuevos, coins):
                e.inventario[e.inventario.index(viejo)] = nuevo
                e.coincidencias[nuevo.id] = c
                e.catalogo_fuente = c.fuente_catalogo
            e.notas.append("El catálogo volvió a estar disponible: se completaron los datos pendientes.")
    _depurar_acciones(e)
    ac = _Acciones(e)
    if not e.revision_humana:
        _acciones_de_datos_faltantes(e, ac)
    return _resultado(e, ac.nuevas)


def responder(estado: EstadoGrupo, accion_id: str, metodo: MetodoRespuesta, descripcion: str | None = None,
              peso_unitario_kg: float | None = None, herramientas: BackendTools | None = None) -> ResultadoGrupo:
    """Aplica la respuesta de la persona a una acción pendiente (sin fotografía: esa va por `incorporar_toma`). No muta `estado`.

    Con `herramientas` (AI-008) el catálogo se consulta de nuevo cuando la respuesta cambia lo que se sabe del objeto (contenido de una
    caja, variante aclarada) y las preguntas de peso/medidas que ya no hacen falta se retiran; sin ellas, el comportamiento es el de AI-007.
    """
    e = estado.model_copy(deep=True)
    if e.reintentos_tecnicos >= MAX_FALLOS_TECNICOS:
        raise ErrorEvidencia("grupo_cerrado", "El grupo quedó en revisión manual por fallos técnicos repetidos; lo resuelve el equipo.")
    acc = next((a for a in e.acciones if a.id == accion_id), None)
    if acc is None:
        raise ErrorEvidencia("accion_desconocida", f"No hay una acción pendiente «{accion_id}» (¿ya se contestó?).")
    if metodo is MetodoRespuesta.FOTOGRAFIA:
        raise ErrorEvidencia("foto_requerida", "Una fotografía se envía como análisis de imagen, no como respuesta de texto.")
    if metodo not in acc.metodos_permitidos:
        raise ErrorEvidencia("metodo_no_permitido", f"Esa acción no admite «{metodo.value}». Permitidos: {', '.join(m.value for m in acc.metodos_permitidos)}.")
    descripcion = (descripcion or "").strip() or None
    if metodo is MetodoRespuesta.DESCRIPCION and not descripcion:
        raise ErrorEvidencia("respuesta_invalida", "La descripción no puede estar vacía.")
    if metodo is MetodoRespuesta.PESO_MANUAL and peso_unitario_kg is None:
        raise ErrorEvidencia("respuesta_invalida", "Falta el peso.")
    if descripcion and len(descripcion) > 1000:
        raise ErrorEvidencia("respuesta_invalida", "La descripción admite hasta 1000 caracteres.")

    o = _obj(e, acc.objeto_id)
    efecto = ""
    repreguntar = False  # COR-017: contenido ambiguo (negado/incierto/mixto) la primera vez → se vuelve a preguntar UNA vez
    if acc.tipo is TipoAccion.OTRA_FOTOGRAFIA:
        _pedir_revision(e, "No se pudo obtener una fotografía suficiente; la persona " + ("no puede tomar otra." if metodo is MetodoRespuesta.DESCONOCIDO else
                        f"aportó una descripción: «{_recortar(descripcion or '', 200)}». Revisión humana."))
        efecto = "Pasa a revisión humana."
    elif acc.tipo is TipoAccion.CONFIRMAR_CONTENIDO and o is not None:
        cambios: dict = {}
        if metodo is MetodoRespuesta.DESCRIPCION:
            if len(descripcion) > 200:
                raise ErrorEvidencia("respuesta_invalida", "El contenido admite hasta 200 caracteres.")
            grupos = _reparto_cajas(descripcion, o.cantidad) if o.cantidad > 1 else None
            if grupos:
                efecto = f"Reparto indicado por la persona ({_separar_cajas(e, o, grupos, herramientas)}): {o.cantidad} cajas en {len(grupos)} líneas."
                e.acciones = [a for a in e.acciones if a.id != accion_id]
                e.respuestas.append(RespuestaUsuario(accion_id=accion_id, tipo=acc.tipo, objeto_id=acc.objeto_id, metodo=metodo, descripcion=descripcion,
                                                     peso_unitario_kg=peso_unitario_kg, efecto=efecto))
                _depurar_acciones(e)
                _acciones_de_datos_faltantes(e, _Acciones(e))
                return _resultado(e, [])
            lectura, clave_contenido = enriquecimiento.interpretar_contenido(descripcion)
            if lectura == "afirmativo":  # COR-017: una sola categoría, sin negación, duda ni mezcla → se guarda con la etiqueta del catálogo
                cambios["contenido"] = enriquecimiento.ETIQUETA_CONTENIDO[clave_contenido]
                _marcar_dato_usuario(e, o.id, "contenido")
                efecto = "Contenido registrado; no se crean objetos nuevos por él."
            elif lectura in ("sin_referencia", "mixto"):
                # «juguetes» (nada que el catálogo reconozca) o «ropa y libros» (mezcla sin reparto): se conserva lo que dijo la persona, SIN variante; el
                # peso queda desconocido y se pregunta (no bloquea). Las cajas no se distribuyen por cuenta propia.
                if o.cantidad > 1 and lectura == "mixto":
                    e.notas.append(f"Contenido de {o.cantidad} cajas descrito sin reparto: «{_recortar(descripcion, 150)}». No se distribuyen las cajas por tu cuenta.")
                cambios["contenido"] = descripcion
                _marcar_dato_usuario(e, o.id, "contenido")
                efecto = "Contenido registrado; no se crean objetos nuevos por él."
            elif lectura == "desconocido":
                efecto = "Contenido desconocido: no se inventa."
                if len(e.tomas) >= MAX_FOTOS and o.peso_unitario_kg is None:
                    _pedir_revision(e, f"El contenido y el peso de «{o.nombre}» siguen desconocidos tras las dos fotografías y la respuesta manual.")
            else:  # negado / incierto: NO se asigna contenido (ni el texto); se vuelve a preguntar UNA vez y después queda para revisión
                previas = sum(1 for r in e.respuestas if r.tipo is TipoAccion.CONFIRMAR_CONTENIDO and r.objeto_id == o.id and r.efecto.startswith("Contenido no interpretado"))
                e.notas.append(f"Contenido de «{o.nombre}» no interpretable con seguridad ({lectura}): «{_recortar(descripcion, 150)}».")
                efecto = f"Contenido no interpretado ({lectura}): no se asigna ninguna variante."
                repreguntar = previas == 0
                if not repreguntar and len(e.tomas) >= MAX_FOTOS and o.peso_unitario_kg is None:  # igual que «contenido desconocido»
                    _pedir_revision(e, f"El contenido y el peso de «{o.nombre}» siguen sin aclararse tras repetir la pregunta y las dos fotografías.")
        elif metodo is MetodoRespuesta.PESO_MANUAL:
            cambios.update(peso_unitario_kg=_peso(peso_unitario_kg), origen_peso=OrigenDato.USUARIO)
            _marcar_dato_usuario(e, o.id, "peso")
            efecto = "Peso por unidad registrado; el contenido sigue desconocido."
        else:
            efecto = "Contenido desconocido: no se inventa."
            if len(e.tomas) >= MAX_FOTOS and o.peso_unitario_kg is None:
                _pedir_revision(e, f"El contenido y el peso de «{o.nombre}» siguen desconocidos tras las dos fotografías y la respuesta manual.")
        cambios["requiere_revision"] = not (cambios.get("contenido") or cambios.get("peso_unitario_kg")) or _dimension_aproximada(e, o)
        _reemplazar(e, o, cambios)
        if cambios.get("contenido") and herramientas is not None:  # el contenido es un dato nuevo: se consulta el catálogo otra vez
            actual = _obj(e, o.id)
            _reemplazar(e, actual, _enriquecer_en_estado(e, _con(actual, requiere_revision=False), herramientas).model_dump())
    elif acc.tipo is TipoAccion.CONFIRMAR_CANTIDAD:
        if metodo is MetodoRespuesta.DESCRIPCION:
            cantidad = _cantidad_de(descripcion)
            if cantidad is not None and o is not None:
                _reemplazar(e, o, {"cantidad": cantidad, "requiere_revision": _dimension_aproximada(e, o)})
                _marcar_dato_usuario(e, o.id, "cantidad")
                efecto = f"Cantidad fijada en {cantidad} por la persona."
            else:
                e.notas.append(f"Aclaración de cantidad sin cifra única: «{_recortar(descripcion, 200)}»")
                _pedir_revision(e, "Una aclaración de cantidad no se pudo interpretar con seguridad.")
                efecto = "No se pudo interpretar una cantidad única; revisión humana."
        else:
            efecto = "Sin aclaración: se mantiene la cantidad actual, marcada para revisión."
            if o is not None:
                _reemplazar(e, o, {"requiere_revision": True})
    elif acc.tipo is TipoAccion.CONFIRMAR_PESO and o is not None:
        if metodo is MetodoRespuesta.PESO_MANUAL:
            _reemplazar(e, o, {"peso_unitario_kg": _peso(peso_unitario_kg), "origen_peso": OrigenDato.USUARIO})
            _marcar_dato_usuario(e, o.id, "peso")
            efecto = "Peso registrado."
        elif metodo is MetodoRespuesta.DESCRIPCION and herramientas is not None and o.catalogo_id is None and _resolver_variante(e, o, descripcion or "", herramientas):
            efecto = "Variante aclarada por la persona: se completaron las dimensiones y el peso desde el catálogo."
        else:
            if descripcion:
                e.notas.append(f"Peso descrito para «{o.nombre}»: «{_recortar(descripcion, 200)}» (sin cifra; no se interpreta).")
            efecto = "Peso desconocido: se estimará después; no se inventa."
            if len(e.tomas) >= MAX_FOTOS:
                _pedir_revision(e, f"El peso de «{o.nombre}» sigue desconocido tras las dos fotografías y la respuesta manual.")
            _reemplazar(e, o, {"requiere_revision": True})
    elif acc.tipo is TipoAccion.CONFIRMAR_MEDIDAS and o is not None:
        if descripcion:
            e.notas.append(f"Medidas descritas para «{o.nombre}»: «{_recortar(descripcion, 200)}» (texto libre; AI-008 las interpretará).")
        efecto = "Medidas pendientes de interpretación; no se inventan."
        _reemplazar(e, o, {"requiere_revision": True})
    e.acciones = [a for a in e.acciones if a.id != accion_id]
    e.respuestas.append(RespuestaUsuario(accion_id=accion_id, tipo=acc.tipo, objeto_id=acc.objeto_id, metodo=metodo, descripcion=descripcion,
                                         peso_unitario_kg=peso_unitario_kg, efecto=efecto or "Respuesta registrada."))
    if repreguntar and o is not None:
        aid = f"act-{e.siguiente_accion:03d}"
        e.siguiente_accion += 1
        e.acciones.append(AccionRequerida(
            id=aid, objeto_id=o.id, grupo_id=e.grupo_id, tipo=TipoAccion.CONFIRMAR_CONTENIDO, metodos_permitidos=_METODOS_CONTENIDO, bloquea_cotizacion=True,
            pregunta=_recortar("No pude asegurar el contenido con esa respuesta. " + _pregunta_contenido(o).rstrip("?") + "? Indica una sola categoría (por ejemplo «libros») "
                               "o cuántas cajas hay de cada una (por ejemplo «2 de ropa y 3 de libros»).")))
    if herramientas is not None:
        _depurar_acciones(e)
        _acciones_de_datos_faltantes(e, _Acciones(e))
    return _resultado(e, [])


def _peso(valor: float | None) -> PesoRango:
    try:
        return PesoRango(estimado=valor)
    except ValidationError as exc:
        raise ErrorEvidencia("respuesta_invalida", "El peso debe estar entre 0,01 y 5000 kg.") from exc


def _reemplazar(e: EstadoGrupo, o: ObjetoInventario, cambios: dict) -> None:
    e.inventario[e.inventario.index(o)] = _con(o, **cambios)


def registrar_fallo_tecnico(estado: EstadoGrupo, codigo: str = "fallo_tecnico") -> ResultadoGrupo:
    """Un fallo técnico (proveedor, red, tiempo) NO consume fotografía ni toca el inventario previo; solo se cuenta. Igual que P2
    (`anular_intento_por_fallo`): antes del umbral el grupo queda en `failed` (se puede reintentar); al llegar a 3 → `manual_review`
    y ya no se aceptan análisis. Con las 2 fotos usadas, un fallo también va a `manual_review` (`_fijar_estado_grupo` de P2)."""
    e = estado.model_copy(deep=True)
    if e.reintentos_tecnicos >= MAX_FALLOS_TECNICOS:
        raise ErrorEvidencia("grupo_cerrado", "El grupo ya está en revisión manual por fallos técnicos repetidos.")
    e.reintentos_tecnicos += 1
    if e.reintentos_tecnicos >= MAX_FALLOS_TECNICOS:
        _pedir_revision(e, f"El análisis falló {e.reintentos_tecnicos} veces ({codigo}); el negocio revisa este grupo. No se consumieron fotografías.")
    elif len(e.tomas) >= MAX_FOTOS:
        _pedir_revision(e, f"Se usaron las {MAX_FOTOS} fotos del grupo y el análisis falló ({codigo}).")
    else:
        e.fallo_reciente = True
        e.motivo_fallo = _recortar(f"El análisis no se pudo completar ({codigo}); vuelve a intentarlo. No se consumió ninguna fotografía.")
    return _resultado(e, [])
