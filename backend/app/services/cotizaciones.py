"""Estado persistente de las cotizaciones (CT-001, CT-002 y CT-004).

P1 llama a estas funciones directo en Python desde sus rutas /api/ai/...:

    from app.services import cotizaciones as cot

    intento = cot.registrar_intento(db, "COT-7KQ2M9XH4PRTWB5NC8DJ3FGA6E", "sala-01")      # 1 o 2; la 3.ª da 409
    ...                                                                 # analizar la foto
    guardado = cot.guardar_analisis(db, resultado)                     # ResultadoAnalisis con IDs del servidor
    db.commit()

    # si el proveedor de IA falla, la toma no cuenta:
    cot.anular_intento_por_fallo(db, "COT-7KQ2M9XH4PRTWB5NC8DJ3FGA6E", "sala-01"); db.commit()

    # CT-004
    cot.registrar_respuesta(db, "COT-7KQ2M9XH4PRTWB5NC8DJ3FGA6E", respuesta)                # valida la acción y el método
    cot.guardar_estado(db, "COT-7KQ2M9XH4PRTWB5NC8DJ3FGA6E", "awaiting_confirmation",
                       inventario=objetos_del_grupo, acciones=[], grupo_id="sala-01")
    cot.confirmar_inventario(db, "COT-7KQ2M9XH4PRTWB5NC8DJ3FGA6E", inventario_editado)      # calcula: completed o manual_review
    db.commit()

    # CT-005: el resultado (volumen, vehículo, ayudantes, precio) queda guardado y, si quedó
    # completed, también el caso con su PDF y su enlace de seguimiento (app.services.casos)
    cot.obtener_resultado(db, "COT-7KQ2M9XH4PRTWB5NC8DJ3FGA6E")   # caso_id, pdf_url, seguimiento_url

    # manual_review la resuelve el negocio desde el panel: POST /api/cotizaciones/{id}/revision
    # (resolver_revision: recalcular con datos corregidos o fijar un precio manual)

Las funciones hacen flush, no commit: quien llama hace db.commit() al final de su ruta,
así varias operaciones quedan en una sola transacción. Los errores son AppError con el
formato común (404 no existe, 409 estado incompatible, 422 dato inválido, 429 límite).
"""

import dataclasses
import secrets
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.errors import AppError
from app.models import Accion, CatalogoItem, Cotizacion, Grupo, InventarioItem, RevisionManual, Tarifa, Vehiculo
from app.models.cotizacion import MAX_INTENTOS_USUARIO
from app.schemas.contrato import (
    AccionRequerida,
    Calidad,
    CotizacionCreada,
    Estado,
    MetodoRespuesta,
    ObjetoInventario,
    OrigenDato,
    PesoRango,
    RespuestaAccion,
    ResultadoAnalisis,
    ResultadoCotizacion,
    SolicitudCotizacion,
    TipoAccion,
    Traslado,
)
from app.schemas.cotizacion import (
    DecisionRevision,
    EstadoCotizacion,
    GrupoEstado,
    PrecioManual,
    ResolucionRevision,
    ResumenCotizacion,
    RevisionRegistrada,
    RevisionResuelta,
)
from app.services import calculo
from app.services.catalogo import obtener_tipo_servicio

# MVP: empresa fija. Nunca se toma un empresa_id del cliente.
EMPRESA_DEMO = "demo"
ALFABETO_CODIGO = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"  # sin 0, 1, I, L, O
LARGO_CODIGO = 26  # 31^26 ≈ 2^128
MAX_REINTENTOS_TECNICOS = 3
# Más que la llamada más larga al proveedor (AI_REQUEST_TIMEOUT_S ≤ 180 s, con un reintento).
ANALISIS_VENCIDO = timedelta(minutes=10)
LARGO_MAX_GRUPO = 60  # grupos.grupo_id

# Estados que el agente no puede asignar con guardar_estado: los pone el cálculo.
ESTADOS_DEL_CALCULO = {Estado.CALCULATING, Estado.COMPLETED}
# En estos estados la cotización no acepta cambios.
ESTADOS_BLOQUEADOS = {Estado.CALCULATING, Estado.COMPLETED}
# AI-010.B (tarifas EXPERIMENTALES del hackathon, viaje privado): kilómetros cubiertos por la tarifa base de cualquier vehículo.
# Criterio operativo y no precio (no hay columna en `vehiculos` y no se añaden migraciones); los precios viven en database/seeds.
KM_INCLUIDOS = Decimal(15)
# Si algún grupo está en uno de estos estados, la cotización entera lo está (de más a
# menos urgente): otro grupo que termine después no lo tapa.
PRIORIDAD_GRUPOS = (Estado.ANALYZING, Estado.MANUAL_REVIEW, Estado.FAILED, Estado.AWAITING_INFORMATION)


# --- Lectura -------------------------------------------------------------------


def crear_cotizacion(db: Session, solicitud: SolicitudCotizacion) -> CotizacionCreada:
    """CT-001: crea la solicitud con el traslado; queda esperando fotos."""
    tipo = obtener_tipo_servicio(db, solicitud.tipo_servicio)
    cotizacion = Cotizacion(
        codigo=_nuevo_codigo_publico(db),
        empresa_id=EMPRESA_DEMO,
        tipo_servicio_id=tipo.id,
        estado=Estado.AWAITING_IMAGES.value,
        traslado=solicitud.traslado.model_dump(mode="json"),
        version=1,
        contador_objetos=0,
        contador_acciones=0,
    )
    db.add(cotizacion)
    db.flush()
    db.refresh(cotizacion)
    return CotizacionCreada(cotizacion_id=cotizacion.codigo, estado=Estado(cotizacion.estado))


def recuperar_estado(db: Session, cotizacion_id: str) -> EstadoCotizacion:
    """Todo lo que se sabe de la cotización: inventario, preguntas pendientes, grupos y estado."""
    return _estado(_obtener(db, cotizacion_id))


def obtener_resultado(db: Session, cotizacion_id: str) -> ResultadoCotizacion:
    """CT-005 (GET /api/cotizaciones/{id}): estado, resultado del cálculo si existe e inventario."""
    return armar_resultado(_obtener(db, cotizacion_id))


def armar_resultado(cotizacion: Cotizacion) -> ResultadoCotizacion:
    """Resultado de una cotización ya cargada (también lo usa el PDF).

    Un resultado calculado para otra versión del inventario o del traslado no se muestra.
    caso_id, pdf_url y seguimiento_url solo aparecen cuando existen de verdad.
    """
    resultado = cotizacion.resultado or {}
    vigente = resultado if resultado.get("version") == cotizacion.version else {}
    caso = cotizacion.caso
    entrega = {}
    if caso is not None:
        entrega = {
            "caso_id": caso.codigo,
            "seguimiento_url": f"/api/seguimiento/{caso.token_seguimiento}",
            "pdf_url": f"/api/cotizaciones/{cotizacion.codigo}/pdf" if caso.pdf_generado_en else None,
        }
    return ResultadoCotizacion.model_validate(
        {
            **vigente,
            **entrega,
            "cotizacion_id": cotizacion.codigo,
            "estado": cotizacion.estado,
            "motivo": cotizacion.motivo,
            "inventario": [_a_objeto(item) for item in cotizacion.items],
        }
    )


def cargar(db: Session, cotizacion_id: str, bloquear: bool = False) -> Cotizacion:
    """La cotización de la empresa actual, para otros servicios de P2 (404 si no existe)."""
    return _obtener(db, cotizacion_id, bloquear)


def listar_cotizaciones(
    db: Session, estado: Estado | None = None, limite: int = 50
) -> list[ResumenCotizacion]:
    """Panel del negocio: solo las cotizaciones de la empresa actual, más recientes primero."""
    objetos = (
        select(func.count(InventarioItem.id))
        .where(InventarioItem.cotizacion_id == Cotizacion.id)
        .scalar_subquery()
    )
    pendientes = (
        select(func.count(Accion.id))
        .where(Accion.cotizacion_id == Cotizacion.id, Accion.resuelta.is_(False))
        .scalar_subquery()
    )
    consulta = (
        select(Cotizacion, objetos, pendientes)
        .where(Cotizacion.empresa_id == EMPRESA_DEMO)
        .order_by(Cotizacion.creado_en.desc(), Cotizacion.id.desc())
        .limit(limite)
    )
    if estado is not None:
        consulta = consulta.where(Cotizacion.estado == estado.value)
    return [
        ResumenCotizacion(
            cotizacion_id=c.codigo,
            tipo_servicio=c.tipo_servicio.codigo,
            estado=Estado(c.estado),
            objetos=n_objetos,
            acciones_pendientes=n_pendientes,
            creado_en=c.creado_en,
            actualizado_en=c.actualizado_en,
        )
        for c, n_objetos, n_pendientes in db.execute(consulta)
    ]


# --- Tomas por grupo -------------------------------------------------------------


def registrar_intento(db: Session, cotizacion_id: str, grupo_id: str) -> int:
    """Cuenta una foto del usuario para el grupo y devuelve el número de intento (1 o 2).

    La tercera foto del mismo grupo responde 409 intentos_agotados: el agente debe pasar
    a revisión manual en vez de pedir otra.
    """
    cotizacion = _obtener(db, cotizacion_id, bloquear=True)
    _exigir_editable(cotizacion)
    grupo = _grupo(cotizacion, grupo_id, crear=True)
    if grupo.intentos_usuario >= MAX_INTENTOS_USUARIO:
        raise AppError(
            409,
            "intentos_agotados",
            f"El grupo '{grupo_id}' ya tiene {MAX_INTENTOS_USUARIO} fotos; pasa a revisión manual",
            {"grupo_id": grupo_id},
        )
    if grupo.reintentos_tecnicos >= MAX_REINTENTOS_TECNICOS:
        raise AppError(
            429,
            "reintentos_agotados",
            f"El análisis falló {grupo.reintentos_tecnicos} veces para este grupo; quedó en revisión manual",
            {"grupo_id": grupo_id},
        )
    grupo.intentos_usuario += 1
    grupo.analizando_desde = _ahora()
    _fijar_estado_grupo(cotizacion, grupo, Estado.ANALYZING, None)
    db.flush()
    return grupo.intentos_usuario


def liberar_analisis_vencidos(db: Session, cotizacion_id: str) -> list[str]:
    """Devuelve la foto de los grupos cuyo análisis no terminó (p. ej. el proceso se reinició
    a media llamada): sin esto el grupo quedaría en analyzing para siempre y no se podría
    subir otra foto ni confirmar. Cuenta como fallo técnico. Devuelve los grupos liberados."""
    cotizacion = _obtener(db, cotizacion_id, bloquear=True)
    limite = _ahora() - ANALISIS_VENCIDO
    vencidos = [
        g.grupo_id
        for g in cotizacion.grupos
        if g.estado == Estado.ANALYZING.value and (g.analizando_desde is None or g.analizando_desde < limite)
    ]
    for grupo_id in vencidos:
        anular_intento_por_fallo(db, cotizacion_id, grupo_id, "El análisis anterior no terminó; vuelve a intentarlo")
    return vencidos


def anular_intento_por_fallo(
    db: Session,
    cotizacion_id: str,
    grupo_id: str,
    motivo: str = "El análisis no se pudo completar; vuelve a intentarlo",
) -> None:
    """Un fallo técnico del proveedor no es una toma del usuario: la devuelve y lo cuenta aparte.

    Solo vale para un grupo con un análisis en curso (409 si no). Al llegar a
    MAX_REINTENTOS_TECNICOS fallos el grupo pasa a manual_review en vez de quedar trabado.
    """
    cotizacion = _obtener(db, cotizacion_id, bloquear=True)
    _exigir_editable(cotizacion)
    grupo = _grupo(cotizacion, grupo_id, crear=False)
    if grupo.estado != Estado.ANALYZING.value:
        raise AppError(
            409,
            "estado_incompatible",
            f"El grupo '{grupo_id}' no tiene un análisis en curso",
            {"grupo_id": grupo_id, "estado": grupo.estado},
        )
    grupo.intentos_usuario = max(0, grupo.intentos_usuario - 1)
    grupo.reintentos_tecnicos += 1
    if grupo.reintentos_tecnicos >= MAX_REINTENTOS_TECNICOS:
        motivo = f"El análisis falló {grupo.reintentos_tecnicos} veces; el negocio revisa este grupo"
        _fijar_estado_grupo(cotizacion, grupo, Estado.MANUAL_REVIEW, motivo)
    else:
        _fijar_estado_grupo(cotizacion, grupo, Estado.FAILED, motivo)
    db.flush()


# --- Guardar estado ----------------------------------------------------------------


def guardar_estado(
    db: Session,
    cotizacion_id: str,
    estado: Estado | str,
    inventario: list[ObjetoInventario] | None = None,
    acciones: list[AccionRequerida] | None = None,
    *,
    grupo_id: str | None = None,
    motivo: str | None = None,
) -> EstadoCotizacion:
    """Guarda lo que el agente sabe ahora. Firma de CT-005: guardar_estado(id, estado, inventario, acciones).

    - grupo_id dado: inventario y acciones reemplazan solo los de ese grupo (una segunda
      foto actualiza el grupo, no suma objetos repetidos). Sin grupo_id: toda la cotización.
    - inventario=None o acciones=None: no se tocan.
    - Los IDs que no son del servidor se reemplazan por obj-NNN / act-NNN, y el objeto_id
      de las acciones se traduce al ID nuevo.
    - Las acciones pendientes del alcance que ya no vienen quedan resueltas.
    - motivo reemplaza al anterior (None lo borra).
    - Con grupo_id, el estado es el de ese grupo; la cotización queda en el más urgente
      de sus grupos (analyzing > manual_review > failed > awaiting_information).
    """
    estado = Estado(estado)
    if estado in ESTADOS_DEL_CALCULO:
        raise AppError(409, "estado_incompatible", f"El estado '{estado.value}' lo asigna el cálculo")

    cotizacion = _obtener(db, cotizacion_id, bloquear=True)
    _exigir_editable(cotizacion)
    grupo = _grupo(cotizacion, grupo_id, crear=True) if grupo_id is not None else None

    huella = _huella(cotizacion)
    mapa: dict[str, str] = {}
    if inventario is not None:
        mapa = _reemplazar_inventario(cotizacion, inventario, grupo_id)
    if acciones is not None:
        _reemplazar_acciones(cotizacion, acciones, grupo_id, mapa)
    _resolver_acciones_huerfanas(cotizacion)
    if _huella(cotizacion) != huella:
        cotizacion.version += 1

    if grupo is not None:
        _fijar_estado_grupo(cotizacion, grupo, estado, motivo)
    else:
        _fijar_estado(cotizacion, estado, motivo)
    return _guardar_y_leer(db, cotizacion)


def guardar_analisis(db: Session, resultado: ResultadoAnalisis) -> ResultadoAnalisis:
    """Guarda el resultado de analizar una foto (CT-002) y lo devuelve con los IDs del servidor.

    Si el grupo ya usó sus 2 fotos y aún falta evidencia (calidad 'repetir' u otra foto
    pedida), pasa a manual_review: no se puede pedir una tercera.
    """
    estado, motivo = resultado.estado, resultado.motivo or None
    cotizacion = _obtener(db, resultado.cotizacion_id)
    grupo = next((g for g in cotizacion.grupos if g.grupo_id == resultado.grupo_id), None)
    intento = grupo.intentos_usuario if grupo and grupo.intentos_usuario else resultado.intento
    pide_otra_foto = resultado.calidad is Calidad.REPETIR or any(
        a.tipo is TipoAccion.OTRA_FOTOGRAFIA for a in resultado.acciones_requeridas
    )
    if intento >= MAX_INTENTOS_USUARIO and (pide_otra_foto or estado == Estado.FAILED):
        estado = Estado.MANUAL_REVIEW
        motivo = motivo or f"Se usaron las {MAX_INTENTOS_USUARIO} fotos del grupo y aún falta evidencia"

    guardar_estado(
        db,
        resultado.cotizacion_id,
        estado,
        resultado.objetos,
        resultado.acciones_requeridas,
        grupo_id=resultado.grupo_id,
        motivo=motivo,
    )
    cotizacion = _obtener(db, resultado.cotizacion_id)
    return resultado.model_copy(
        update={
            "intento": intento,
            "estado": estado,
            "motivo": motivo or "",
            "objetos": [_a_objeto(i) for i in cotizacion.items if i.grupo_id == resultado.grupo_id],
            "acciones_requeridas": [
                _a_accion(a)
                for a in cotizacion.acciones
                if not a.resuelta and a.grupo_id == resultado.grupo_id
            ],
        }
    )


def actualizar_traslado(db: Session, cotizacion_id: str, traslado: Traslado) -> EstadoCotizacion:
    """Cambia los datos del traslado (p. ej. la distancia que quedó pendiente)."""
    cotizacion = _obtener(db, cotizacion_id, bloquear=True)
    _exigir_editable(cotizacion)
    nuevo = traslado.model_dump(mode="json")
    if nuevo != cotizacion.traslado:
        cotizacion.traslado = nuevo
        cotizacion.version += 1
    return _guardar_y_leer(db, cotizacion)


# --- CT-004 ---------------------------------------------------------------------


def registrar_respuesta(db: Session, cotizacion_id: str, respuesta: RespuestaAccion) -> AccionRequerida:
    """Valida y guarda la respuesta del usuario a una acción, y la marca como resuelta.

    - peso_manual con objeto: el peso se aplica a ese objeto (origen 'usuario').
    - desconocido: el peso no se inventa; el objeto queda con requiere_revision.
    - descripcion: solo se guarda; P1 la interpreta y luego llama a guardar_estado.
    """
    cotizacion = _obtener(db, cotizacion_id, bloquear=True)
    _exigir_editable(cotizacion)
    accion = next((a for a in cotizacion.acciones if a.codigo == respuesta.accion_id), None)
    if accion is None:
        raise AppError(404, "accion_no_encontrada", f"No existe la acción '{respuesta.accion_id}'")
    if accion.resuelta:
        raise AppError(409, "accion_resuelta", f"La acción '{accion.codigo}' ya fue respondida")
    if respuesta.metodo.value not in accion.metodos_permitidos:
        raise AppError(
            422,
            "metodo_no_permitido",
            f"La acción '{accion.codigo}' no acepta el método '{respuesta.metodo.value}'",
            {"metodos_permitidos": accion.metodos_permitidos},
        )

    objeto = next((i for i in cotizacion.items if i.codigo == accion.objeto_id), None)
    if objeto is not None and respuesta.metodo is MetodoRespuesta.PESO_MANUAL:
        objeto.peso_min_kg = None
        objeto.peso_estimado_kg = respuesta.peso_unitario_kg
        objeto.peso_max_kg = None
        objeto.origen_peso = OrigenDato.USUARIO.value
        objeto.requiere_revision = objeto.largo_cm is None
        cotizacion.version += 1
    elif objeto is not None and respuesta.metodo is MetodoRespuesta.DESCONOCIDO:
        objeto.requiere_revision = True

    accion.resuelta = True
    accion.resuelta_en = _ahora()
    accion.respuesta = respuesta.model_dump(mode="json", exclude_none=True)
    grupo = next((g for g in cotizacion.grupos if g.grupo_id == accion.grupo_id), None)
    sin_bloqueos_en_grupo = not any(b.grupo_id == accion.grupo_id for b in _bloqueos(cotizacion))
    if grupo is not None and grupo.estado == Estado.AWAITING_INFORMATION.value and sin_bloqueos_en_grupo:
        _fijar_estado_grupo(cotizacion, grupo, Estado.AWAITING_CONFIRMATION, None)
    elif cotizacion.estado == Estado.AWAITING_INFORMATION.value and not _bloqueos(cotizacion):
        _fijar_estado(cotizacion, Estado.AWAITING_CONFIRMATION, None)
    db.flush()
    return _a_accion(accion)


def confirmar_inventario(
    db: Session, cotizacion_id: str, inventario: list[ObjetoInventario]
) -> EstadoCotizacion:
    """CT-004: guarda el inventario completo editado y lo confirma.

    Las preguntas que el usuario ya atendió al editar (objeto borrado, o con medidas y
    peso conocidos) se resuelven solas. Si aún quedan preguntas que bloquean, pasa a
    manual_review con el motivo; si no, corre el cálculo (CT-005) y queda en completed,
    o en manual_review si al cálculo le falta un dato crítico.

    No se confirma con una foto en análisis o cuyo análisis falló (409), y un grupo en
    manual_review deja la cotización en manual_review: sin evidencia no hay precio definitivo.
    """
    cotizacion = _obtener(db, cotizacion_id, bloquear=True)
    _exigir_editable(cotizacion)
    if cotizacion.estado == Estado.ANALYZING.value or _grupos_en(cotizacion, Estado.ANALYZING):
        raise AppError(409, "estado_incompatible", "Espera a que termine el análisis de la foto")
    fallidos = _grupos_en(cotizacion, Estado.FAILED)
    if fallidos:
        raise AppError(
            409,
            "estado_incompatible",
            f"El análisis de la foto del grupo '{fallidos[0].grupo_id}' falló; vuelve a intentarlo",
            {"grupos": [g.grupo_id for g in fallidos]},
        )

    huella = _huella(cotizacion)
    _reemplazar_inventario(cotizacion, inventario, grupo_id=None)
    _resolver_acciones_huerfanas(cotizacion)
    _resolver_acciones_atendidas(cotizacion)
    if _huella(cotizacion) != huella:
        cotizacion.version += 1

    cotizacion.confirmado_version = cotizacion.version
    cotizacion.confirmado_en = _ahora()
    bloqueos = _bloqueos(cotizacion)
    en_revision = _grupos_en(cotizacion, Estado.MANUAL_REVIEW)
    if en_revision or bloqueos:
        motivos = [_motivo_grupo(g) for g in en_revision]
        if bloqueos:
            motivos.append("Quedan preguntas sin resolver: " + "; ".join(a.pregunta for a in bloqueos))
        cotizacion.estado = Estado.MANUAL_REVIEW.value
        cotizacion.motivo = "; ".join(motivos)
    else:
        cotizacion.estado = Estado.CALCULATING.value
        cotizacion.motivo = None
        _calcular(db, cotizacion)
    return _guardar_y_leer(db, cotizacion)


# --- CT-005 ---------------------------------------------------------------------


def calcular_cotizacion(db: Session, cotizacion_id: str) -> ResultadoCotizacion:
    """Vuelve a calcular una cotización confirmada (confirmar_inventario ya lo hace solo).

    Útil si P4 cambió tarifas o vehículos. No recalcula una cotización completed (su
    precio ya se entregó) ni una con preguntas pendientes.
    """
    cotizacion = _obtener(db, cotizacion_id, bloquear=True)
    if (
        not cotizacion.confirmada
        or cotizacion.estado not in (Estado.CALCULATING.value, Estado.MANUAL_REVIEW.value)
        or _bloqueos(cotizacion)
        or _grupos_en(cotizacion, Estado.MANUAL_REVIEW)
    ):
        raise AppError(
            409,
            "estado_incompatible",
            "Solo se calcula un inventario confirmado, sin preguntas pendientes y aún no completado",
            {"estado": cotizacion.estado, "confirmada": cotizacion.confirmada},
        )
    cotizacion.estado = Estado.CALCULATING.value
    _calcular(db, cotizacion)
    db.flush()
    return obtener_resultado(db, cotizacion_id)


# --- Revisión manual (panel del negocio) ----------------------------------------


def resolver_revision(db: Session, cotizacion_id: str, resolucion: ResolucionRevision) -> RevisionResuelta:
    """El negocio saca una cotización de manual_review (ver ResolucionRevision).

    Solo aplica a una cotización en manual_review (si no, 409). Aplica las correcciones, da
    por resueltas las preguntas pendientes y los grupos que esperaban revisión, confirma la
    versión resultante y luego:
    - recalcular: corre las reglas → completed (caso y PDF) o sigue en manual_review.
    - precio_manual: guarda el resultado con el vehículo, ayudantes y precio del negocio
      (volumen y peso, los de las reglas si se pueden calcular) → completed (caso y PDF).
    Cada resolución queda en el historial (revisiones_manuales), que no se reescribe.
    """
    liberar_analisis_vencidos(db, cotizacion_id)
    cotizacion = _obtener(db, cotizacion_id, bloquear=True)
    if cotizacion.estado != Estado.MANUAL_REVIEW.value:
        raise AppError(
            409,
            "estado_incompatible",
            "Solo se resuelve una cotización en revisión manual",
            {"estado": cotizacion.estado},
        )
    if _grupos_en(cotizacion, Estado.ANALYZING):
        raise AppError(409, "estado_incompatible", "Espera a que termine el análisis de la foto")
    # Se valida antes de tocar nada: un error no deja la cotización a medio cambiar.
    if resolucion.inventario is None and not cotizacion.items:
        raise AppError(422, "inventario_vacio", "La cotización no tiene objetos: envía el inventario corregido")
    manual = _datos_precio_manual(db, cotizacion, resolucion) if resolucion.precio_manual else None

    motivo_previo = cotizacion.motivo
    revisado_en = _ahora()
    huella = _huella(cotizacion)
    if resolucion.inventario is not None:
        _reemplazar_inventario(cotizacion, resolucion.inventario, grupo_id=None)
        _resolver_acciones_huerfanas(cotizacion)
    cambio = _huella(cotizacion) != huella
    if resolucion.traslado is not None:
        nuevo = resolucion.traslado.model_dump(mode="json")
        if nuevo != cotizacion.traslado:
            cotizacion.traslado = nuevo
            cambio = True
    if cambio:
        cotizacion.version += 1

    for accion in cotizacion.acciones:
        if not accion.resuelta:
            _resolver(accion, "revision_manual")
    for grupo in cotizacion.grupos:
        if grupo.estado in (Estado.MANUAL_REVIEW.value, Estado.FAILED.value, Estado.AWAITING_INFORMATION.value):
            grupo.estado = Estado.AWAITING_CONFIRMATION.value
            grupo.motivo = "Resuelto en revisión manual"
    cotizacion.confirmado_version = cotizacion.version
    cotizacion.confirmado_en = revisado_en

    # En el resultado solo va la decisión (el PDF dice si el precio lo fijó el negocio);
    # la nota y el motivo viven en el historial.
    revision = {"decision": resolucion.decision.value, "en": revisado_en.isoformat()}
    if resolucion.decision == DecisionRevision.RECALCULAR:
        cotizacion.estado = Estado.CALCULATING.value
        _calcular(db, cotizacion, revision)
    else:
        _fijar_precio_manual(db, cotizacion, *manual, revision)
    registro = RevisionManual(
        decision=resolucion.decision.value,
        nota=resolucion.nota,
        motivo_previo=motivo_previo,
        estado_resultante=cotizacion.estado,
        version=cotizacion.version,
        revisado_en=revisado_en,
    )
    cotizacion.revisiones.append(registro)
    db.flush()
    return RevisionResuelta(**_revision(registro).model_dump(), resultado=armar_resultado(cotizacion))


def listar_revisiones(db: Session, cotizacion_id: str) -> list[RevisionRegistrada]:
    """Historial de revisiones manuales de la cotización, de la más antigua a la más reciente."""
    return [_revision(r) for r in _obtener(db, cotizacion_id).revisiones]


def _revision(registro: RevisionManual) -> RevisionRegistrada:
    return RevisionRegistrada(
        decision=registro.decision,
        nota=registro.nota,
        revisado_en=registro.revisado_en,
        motivo_previo=registro.motivo_previo,
        estado_resultante=registro.estado_resultante,
        version=registro.version,
    )


def _datos_precio_manual(
    db: Session, cotizacion: Cotizacion, resolucion: ResolucionRevision
) -> tuple[PrecioManual, Vehiculo, str]:
    manual = resolucion.precio_manual
    vehiculo = db.scalar(select(Vehiculo).where(Vehiculo.codigo == manual.vehiculo_id))
    if vehiculo is None or not vehiculo.activo:
        raise AppError(422, "vehiculo_invalido", f"No hay un vehículo activo '{manual.vehiculo_id}'")
    tarifa = db.scalar(select(Tarifa).where(Tarifa.tipo_servicio_id == cotizacion.tipo_servicio_id))
    moneda = manual.moneda or (tarifa.moneda if tarifa is not None else None)
    if not moneda:
        raise AppError(422, "moneda_requerida", "El servicio no tiene tarifa: indica la moneda del precio")
    return manual, vehiculo, moneda


def _fijar_precio_manual(
    db: Session, cotizacion: Cotizacion, manual: PrecioManual, vehiculo: Vehiculo, moneda: str, revision: dict
) -> None:
    reglas = _correr_reglas(db, cotizacion)
    resultado = dataclasses.replace(
        reglas,
        moneda=moneda,
        vehiculo=_vehiculo_datos(vehiculo),
        ayudantes=manual.ayudantes,
        precio_min=manual.precio_min,
        precio_max=manual.precio_max,
        desglose={},
        motivos=[],
    )
    cotizacion.resultado = {**_resultado_json(resultado, cotizacion.version), "revision": revision}
    cotizacion.estado = Estado.COMPLETED.value
    cotizacion.motivo = None
    _registrar_caso(db, cotizacion)


def _calcular(db: Session, cotizacion: Cotizacion, revision: dict | None = None) -> None:
    """Corre las reglas de app.services.calculo y guarda el resultado con su versión."""
    resultado = _correr_reglas(db, cotizacion)
    cotizacion.resultado = _resultado_json(resultado, cotizacion.version)
    if revision is not None:
        cotizacion.resultado["revision"] = revision
    if resultado.requiere_revision:
        cotizacion.estado = Estado.MANUAL_REVIEW.value
        cotizacion.motivo = "; ".join(resultado.motivos)
    else:
        cotizacion.estado = Estado.COMPLETED.value
        cotizacion.motivo = None
        _registrar_caso(db, cotizacion)


def _registrar_caso(db: Session, cotizacion: Cotizacion) -> None:
    # Importación tardía: app.services.casos usa este módulo.
    from app.services import casos

    casos.registrar_para(db, cotizacion)


def _correr_reglas(db: Session, cotizacion: Cotizacion) -> calculo.Calculo:
    db.flush()
    for item in cotizacion.items:
        db.refresh(item)  # calcula con lo que quedó guardado (redondeos de NUMERIC incluidos)
    inventario = [_a_objeto(item) for item in cotizacion.items]
    tipo = cotizacion.tipo_servicio

    tarifa = db.scalar(select(Tarifa).where(Tarifa.tipo_servicio_id == tipo.id))
    if tarifa is None:
        resultado = calculo.Calculo(moneda="", motivos=[f"El servicio '{tipo.codigo}' no tiene tarifa"])
    else:
        vehiculos = [
            _vehiculo_datos(v)
            for v in db.scalars(select(Vehiculo).where(Vehiculo.activo).order_by(Vehiculo.orden))
        ]
        resultado = calculo.calcular(
            inventario,
            Traslado.model_validate(cotizacion.traslado),
            vehiculos,
            _tarifa_datos(tarifa),
            _referencias_catalogo(db, tipo.id, inventario),
        )
    return resultado


def _vehiculo_datos(vehiculo: Vehiculo) -> calculo.VehiculoDatos:
    return calculo.VehiculoDatos(
        codigo=vehiculo.codigo,
        nombre=vehiculo.nombre,
        dimensiones_cm=(vehiculo.largo_interior_cm, vehiculo.ancho_interior_cm, vehiculo.alto_interior_cm),
        capacidad_m3=vehiculo.capacidad_m3,
        carga_util_kg=vehiculo.carga_util_kg,
        tarifa_base=vehiculo.tarifa_base,
        tarifa_km=vehiculo.tarifa_km,
        ayudantes_base=vehiculo.ayudantes_base,
        km_incluidos=KM_INCLUIDOS,
    )


def _tarifa_datos(tarifa: Tarifa) -> calculo.TarifaDatos:
    return calculo.TarifaDatos(
        moneda=tarifa.moneda,
        costo_ayudante=tarifa.costo_ayudante,
        costo_piso_sin_elevador=tarifa.costo_piso_sin_elevador,
        tarifa_kg=tarifa.tarifa_kg,
        factor_servicio=tarifa.factor_servicio,
        margen_volumen=tarifa.margen_volumen,
        rango_bajo=tarifa.rango_bajo,
        rango_alto=tarifa.rango_alto,
        redondeo=tarifa.redondeo,
        factores_acceso={k: Decimal(str(v)) for k, v in (tarifa.factores_acceso or {}).items()},
        ayudantes_base_incluidos=True,
    )


def _referencias_catalogo(
    db: Session, tipo_servicio_id: int, inventario: list[ObjetoInventario]
) -> dict[str, calculo.ReferenciaCatalogo]:
    codigos = {o.catalogo_id for o in inventario if o.catalogo_id}
    if not codigos:
        return {}
    items = db.scalars(
        select(CatalogoItem).where(
            CatalogoItem.tipo_servicio_id == tipo_servicio_id, CatalogoItem.codigo.in_(codigos)
        )
    )
    return {
        item.codigo: calculo.ReferenciaCatalogo(
            peso_max_kg=item.peso_max_kg if item.peso_max_kg is not None else item.peso_estimado_kg,
            requiere_2_personas=item.requiere_2_personas,
        )
        for item in items
    }


def _resultado_json(resultado: calculo.Calculo, version: int) -> dict:
    """Formato de CT-005 más lo que necesita el PDF (desglose y motivos)."""

    def numero(valor, decimales: int = 4) -> float | None:
        return None if valor is None else round(float(valor), decimales)

    vehiculo = resultado.vehiculo
    precio = None
    if resultado.precio_min is not None:
        precio = {
            "min": str(resultado.precio_min),
            "max": str(resultado.precio_max),
            "moneda": resultado.moneda,
        }
    return {
        "version": version,
        "calculado_en": _ahora().isoformat(),
        "volumen_m3": numero(resultado.volumen_m3),
        "volumen_con_margen_m3": numero(resultado.volumen_con_margen_m3),
        "peso_estimado_kg": numero(resultado.peso_estimado_kg, 2),
        "peso_maximo_estimado_kg": numero(resultado.peso_maximo_estimado_kg, 2),
        "vehiculo": None
        if vehiculo is None
        else {
            "id": vehiculo.codigo,
            "nombre": vehiculo.nombre,
            "capacidad_m3": float(vehiculo.capacidad_m3),
            "carga_util_kg": float(vehiculo.carga_util_kg),
        },
        "ayudantes": resultado.ayudantes,
        "precio": precio,
        "desglose": {clave: str(valor) for clave, valor in resultado.desglose.items()},
        "motivos": resultado.motivos,
    }


# --- Internos -------------------------------------------------------------------


def _ahora() -> datetime:
    return datetime.now(UTC)


def _nuevo_codigo_publico(db: Session) -> str:
    """COT- + 26 caracteres al azar (≈128 bits): es la llave de acceso a la cotización.

    Sin 0/O ni 1/I/L para que no se confunda al copiarlo. Para mostrar a humanos está el folio.
    """
    for _ in range(5):
        codigo = "COT-" + "".join(secrets.choice(ALFABETO_CODIGO) for _ in range(LARGO_CODIGO))
        if db.scalar(select(Cotizacion.id).where(Cotizacion.codigo == codigo)) is None:
            return codigo
    raise AppError(500, "error_interno", "No se pudo generar el código de la cotización")


def _obtener(db: Session, cotizacion_id: str, bloquear: bool = False) -> Cotizacion:
    consulta = select(Cotizacion).where(
        Cotizacion.codigo == cotizacion_id, Cotizacion.empresa_id == EMPRESA_DEMO
    )
    if bloquear:
        # FOR UPDATE: dos peticiones a la misma cotización no se pisan los contadores.
        consulta = consulta.with_for_update().execution_options(populate_existing=True)
    cotizacion = db.scalar(consulta)
    if cotizacion is None:
        raise AppError(404, "cotizacion_no_encontrada", f"No existe la cotización '{cotizacion_id}'")
    return cotizacion


def _exigir_editable(cotizacion: Cotizacion) -> None:
    if Estado(cotizacion.estado) in ESTADOS_BLOQUEADOS:
        raise AppError(
            409,
            "estado_incompatible",
            f"La cotización está en '{cotizacion.estado}' y ya no acepta cambios",
            {"estado": cotizacion.estado},
        )


def _grupos_en(cotizacion: Cotizacion, estado: Estado) -> list[Grupo]:
    return [g for g in cotizacion.grupos if g.estado == estado.value]


def _motivo_grupo(grupo: Grupo) -> str:
    return f"Grupo '{grupo.grupo_id}': {grupo.motivo}" if grupo.motivo else f"Grupo '{grupo.grupo_id}'"


def _fijar_estado_grupo(cotizacion: Cotizacion, grupo: Grupo, estado: Estado, motivo: str | None) -> None:
    if estado == Estado.FAILED and grupo.intentos_usuario >= MAX_INTENTOS_USUARIO:
        # Sin fotos restantes, un grupo fallido no tendría salida: lo revisa el negocio.
        estado = Estado.MANUAL_REVIEW
        motivo = motivo or f"Se usaron las {MAX_INTENTOS_USUARIO} fotos del grupo y el análisis falló"
    grupo.estado = estado.value
    grupo.motivo = motivo
    _fijar_estado(cotizacion, estado, motivo, fijado=grupo)


def _fijar_estado(
    cotizacion: Cotizacion, propuesto: Estado, motivo: str | None, fijado: Grupo | None = None
) -> None:
    """Pone el estado propuesto, salvo que un grupo esté en uno más urgente.

    Un grupo que esperaba información y ya no tiene preguntas que bloqueen (se
    resolvieron al editar o confirmar) pasa a awaiting_confirmation y no cuenta. El
    grupo que se acaba de guardar (`fijado`) conserva el estado que pidió el agente.
    """
    con_bloqueos = {a.grupo_id for a in _bloqueos(cotizacion)}
    for grupo in _grupos_en(cotizacion, Estado.AWAITING_INFORMATION):
        if grupo is not fijado and grupo.grupo_id not in con_bloqueos:
            grupo.estado = Estado.AWAITING_CONFIRMATION.value
    for urgente in PRIORIDAD_GRUPOS:
        if propuesto is urgente:
            break
        grupos = _grupos_en(cotizacion, urgente)
        if grupos:
            cotizacion.estado = urgente.value
            cotizacion.motivo = "; ".join(_motivo_grupo(g) for g in grupos)
            return
    cotizacion.estado = propuesto.value
    cotizacion.motivo = motivo


def _grupo(cotizacion: Cotizacion, grupo_id: str, crear: bool) -> Grupo:
    grupo = next((g for g in cotizacion.grupos if g.grupo_id == grupo_id), None)
    if grupo is None:
        if not 1 <= len(grupo_id) <= LARGO_MAX_GRUPO:
            raise AppError(422, "grupo_invalido", f"grupo_id debe tener entre 1 y {LARGO_MAX_GRUPO} caracteres")
        if not crear:
            raise AppError(404, "grupo_no_encontrado", f"No existe el grupo '{grupo_id}'")
        grupo = Grupo(grupo_id=grupo_id, intentos_usuario=0, reintentos_tecnicos=0)
        cotizacion.grupos.append(grupo)
    return grupo


def _nuevo_codigo(cotizacion: Cotizacion, prefijo: str) -> str:
    if prefijo == "obj":
        cotizacion.contador_objetos += 1
        numero = cotizacion.contador_objetos
    else:
        cotizacion.contador_acciones += 1
        numero = cotizacion.contador_acciones
    return f"{prefijo}-{numero:03d}"


def _columnas(objeto: ObjetoInventario) -> dict:
    largo, ancho, alto = objeto.medidas_cm or (None, None, None)
    peso = objeto.peso_unitario_kg
    return {
        "grupo_id": objeto.grupo_id,
        "catalogo_id": objeto.catalogo_id,
        "nombre": objeto.nombre,
        "categoria": objeto.categoria,
        "cantidad": objeto.cantidad,
        "largo_cm": largo,
        "ancho_cm": ancho,
        "alto_cm": alto,
        "origen_medidas": objeto.origen_medidas.value,
        "contenido": objeto.contenido,
        "peso_min_kg": peso.min if peso else None,
        "peso_estimado_kg": peso.estimado if peso else None,
        "peso_max_kg": peso.max if peso else None,
        "origen_peso": objeto.origen_peso.value,
        "requiere_revision": objeto.requiere_revision,
    }


def _flotante(valor) -> float | None:
    return float(valor) if valor is not None else None


def _a_objeto(item: InventarioItem) -> ObjetoInventario:
    medidas = None
    if item.largo_cm is not None:
        medidas = (float(item.largo_cm), float(item.ancho_cm), float(item.alto_cm))
    peso = None
    if item.peso_estimado_kg is not None:
        peso = PesoRango(
            min=_flotante(item.peso_min_kg),
            estimado=float(item.peso_estimado_kg),
            max=_flotante(item.peso_max_kg),
        )
    return ObjetoInventario(
        id=item.codigo,
        grupo_id=item.grupo_id,
        catalogo_id=item.catalogo_id,
        nombre=item.nombre,
        categoria=item.categoria,
        cantidad=item.cantidad,
        medidas_cm=medidas,
        origen_medidas=OrigenDato(item.origen_medidas),
        contenido=item.contenido,
        peso_unitario_kg=peso,
        origen_peso=OrigenDato(item.origen_peso),
        requiere_revision=bool(item.requiere_revision),
    )


def _a_accion(accion: Accion) -> AccionRequerida:
    return AccionRequerida(
        id=accion.codigo,
        objeto_id=accion.objeto_id,
        grupo_id=accion.grupo_id,
        tipo=TipoAccion(accion.tipo),
        pregunta=accion.pregunta,
        metodos_permitidos=[MetodoRespuesta(m) for m in accion.metodos_permitidos],
        bloquea_cotizacion=accion.bloquea_cotizacion,
    )


def _huella(cotizacion: Cotizacion) -> list:
    """Foto del inventario para saber si cambió (y subir la versión)."""
    return sorted(
        (item.codigo, _a_objeto(item).model_dump_json()) for item in cotizacion.items
    )


def _reemplazar_inventario(
    cotizacion: Cotizacion, objetos: list[ObjetoInventario], grupo_id: str | None
) -> dict[str, str]:
    """Deja el inventario del alcance igual a `objetos`. Devuelve {id recibido: id del servidor}."""
    en_alcance = {
        item.codigo: item
        for item in cotizacion.items
        if grupo_id is None or item.grupo_id == grupo_id
    }
    mapa: dict[str, str] = {}
    conservados: set[str] = set()
    for objeto in objetos:
        if grupo_id is not None:
            objeto = objeto.model_copy(update={"grupo_id": grupo_id})
        fila = en_alcance.get(objeto.id) if objeto.id else None
        if fila is None or fila.codigo in conservados:
            fila = InventarioItem(codigo=_nuevo_codigo(cotizacion, "obj"))
            cotizacion.items.append(fila)
        for campo, valor in _columnas(objeto).items():
            setattr(fila, campo, valor)
        conservados.add(fila.codigo)
        if objeto.id:
            mapa[objeto.id] = fila.codigo
    for codigo, fila in en_alcance.items():
        if codigo not in conservados:
            cotizacion.items.remove(fila)
    return mapa


def _reemplazar_acciones(
    cotizacion: Cotizacion,
    acciones: list[AccionRequerida],
    grupo_id: str | None,
    mapa: dict[str, str],
) -> None:
    pendientes = {
        a.codigo: a
        for a in cotizacion.acciones
        if not a.resuelta and (grupo_id is None or a.grupo_id == grupo_id)
    }
    codigos_objetos = {item.codigo for item in cotizacion.items}
    vigentes: set[str] = set()
    for accion in acciones:
        objeto_id = mapa.get(accion.objeto_id, accion.objeto_id) if accion.objeto_id else None
        if objeto_id is not None and objeto_id not in codigos_objetos:
            raise AppError(
                422,
                "accion_invalida",
                f"La acción '{accion.id}' apunta a un objeto que no está en el inventario",
                {"accion_id": accion.id, "objeto_id": accion.objeto_id},
            )
        fila = pendientes.get(accion.id)
        if fila is None or fila.codigo in vigentes:
            fila = Accion(codigo=_nuevo_codigo(cotizacion, "act"), resuelta=False)
            cotizacion.acciones.append(fila)
        fila.grupo_id = grupo_id or accion.grupo_id
        fila.objeto_id = objeto_id
        fila.tipo = accion.tipo.value
        fila.pregunta = accion.pregunta
        fila.metodos_permitidos = [m.value for m in accion.metodos_permitidos]
        fila.bloquea_cotizacion = accion.bloquea_cotizacion
        vigentes.add(fila.codigo)
    for codigo, fila in pendientes.items():
        if codigo not in vigentes:
            _resolver(fila, "ya_no_aplica")


def _resolver(accion: Accion, motivo: str) -> None:
    accion.resuelta = True
    accion.resuelta_en = _ahora()
    accion.respuesta = {"resuelta_por": motivo}


def _resolver_acciones_huerfanas(cotizacion: Cotizacion) -> None:
    """Una pregunta sobre un objeto que ya no está en el inventario deja de aplicar."""
    codigos = {item.codigo for item in cotizacion.items}
    for accion in cotizacion.acciones:
        if not accion.resuelta and accion.objeto_id is not None and accion.objeto_id not in codigos:
            _resolver(accion, "objeto_eliminado")


def _resolver_acciones_atendidas(cotizacion: Cotizacion) -> None:
    """Al confirmar, una pregunta queda atendida si el usuario ya la resolvió al editar.

    - confirmar_cantidad: el usuario aprobó la línea (con la cantidad corregida) y ya no
      pide revisión; sus medidas o su peso tienen sus propias preguntas.
    - Las demás: el objeto ya tiene medidas y peso y no pide revisión.
    """
    items = {item.codigo: item for item in cotizacion.items}
    for accion in cotizacion.acciones:
        item = items.get(accion.objeto_id) if accion.objeto_id else None
        if accion.resuelta or item is None or item.requiere_revision:
            continue
        if accion.tipo == TipoAccion.CONFIRMAR_CANTIDAD or (
            item.largo_cm is not None and item.peso_estimado_kg is not None
        ):
            _resolver(accion, "inventario_editado")


def _bloqueos(cotizacion: Cotizacion) -> list[Accion]:
    return [a for a in cotizacion.acciones if not a.resuelta and a.bloquea_cotizacion]


def _guardar_y_leer(db: Session, cotizacion: Cotizacion) -> EstadoCotizacion:
    db.flush()
    # Relee de la BD: lo que se devuelve es lo que quedó guardado (con redondeos de NUMERIC).
    db.refresh(cotizacion)
    for relacion in (cotizacion.items, cotizacion.acciones, cotizacion.grupos):
        for fila in relacion:
            db.refresh(fila)
    return _estado(cotizacion)


def _estado(cotizacion: Cotizacion) -> EstadoCotizacion:
    return EstadoCotizacion(
        cotizacion_id=cotizacion.codigo,
        tipo_servicio=cotizacion.tipo_servicio.codigo,
        estado=Estado(cotizacion.estado),
        motivo=cotizacion.motivo,
        traslado=Traslado.model_validate(cotizacion.traslado),
        grupos=[
            GrupoEstado(
                grupo_id=g.grupo_id,
                intentos_usuario=g.intentos_usuario,
                intentos_restantes=max(0, MAX_INTENTOS_USUARIO - g.intentos_usuario),
                reintentos_tecnicos=g.reintentos_tecnicos,
                estado=Estado(g.estado) if g.estado else None,
                motivo=g.motivo,
            )
            for g in cotizacion.grupos
        ],
        inventario=[_a_objeto(item) for item in cotizacion.items],
        acciones_pendientes=[_a_accion(a) for a in cotizacion.acciones if not a.resuelta],
        version=cotizacion.version,
        confirmada=cotizacion.confirmada,
        confirmado_en=cotizacion.confirmado_en,
        creado_en=cotizacion.creado_en,
        actualizado_en=cotizacion.actualizado_en,
    )
