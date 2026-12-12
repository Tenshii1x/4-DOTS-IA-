"""INT-002: puente transaccional entre `/responder` y `/confirmar` (rutas de P2) y el agente de P1.

Todo ocurre en la transacción del llamador y con la cotización bloqueada (`FOR UPDATE`, el mismo orden que usa `/analizar`: primero la cotización,
luego las filas `ai_*`): una respuesta o una confirmación nunca se cruzan con el análisis de una fotografía del mismo grupo. Aquí NO hay llamadas
externas (ni al proveedor ni a OpenRouter): solo lógica semántica de P1 (`evidencia`, `enriquecimiento`) y lecturas del catálogo de PostgreSQL.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai_agents import evidencia as evid
from app.ai_agents import operacion as op
from app.ai_agents.config import ConfigIA, ErrorConfiguracion
from app.ai_agents.enriquecimiento import AdaptadorCatalogoP2
from app.ai_agents.persistencia import estado_agente
from app.ai_agents.persistencia.repositorio import Repositorio
from app.errors import AppError
from app.models import Cotizacion
from app.schemas.contrato import Estado, MetodoRespuesta, OrigenDato, RespuestaAccion
from app.schemas.cotizacion import EstadoCotizacion
from app.services import cotizaciones

_HTTP_EVIDENCIA = {"accion_desconocida": 404, "grupo_cerrado": 409, "metodo_no_permitido": 422, "respuesta_invalida": 422, "foto_requerida": 422}


def _lease_s() -> float:
    try:
        return op.lease_s(op.config_efectiva(ConfigIA.desde_entorno()))
    except ErrorConfiguracion:
        return 90.0


def exigir_cotizacion_libre(db: Session, cot: Cotizacion, grupo_id: str | None = None) -> None:
    """409 si hay un análisis de fotografía en curso (de la cotización o del grupo). Cierra antes, sin reenviar, las operaciones que superaron su plazo."""
    Repositorio(lambda: db).liberar_vencidas_de_cotizacion(db, cot, _lease_s())
    ocupados = estado_agente.grupos_con_operacion_activa(db, cot, grupo_id)
    if ocupados:
        raise AppError(409, "grupo_ocupado", "Hay un análisis de fotografía en curso; espera a que termine antes de cambiar el inventario.",
                       {"grupos": ocupados})


def recuperar_para_revision(db: Session, cotizacion_id: str) -> list[str]:
    """COR-016: antes de resolver una revisión manual, cierra (sin reenviar nada) las operaciones de análisis de P1 que superaron su plazo, con el
    mismo procedimiento de /responder y /confirmar (cotización `FOR UPDATE` → filas `ai_*`). Devuelve los grupos con una operación TODAVÍA vigente.
    Debe ir ANTES de `cotizaciones.liberar_analisis_vencidos` (P2): así el grupo ya devuelto por P1 no se cuenta dos veces; P2 queda solo para los
    grupos heredados sin operación de P1. No hace commit: lo hace el llamador (la recuperación debe persistir aunque la resolución se rechace)."""
    cot = cotizaciones.cargar(db, cotizacion_id, bloquear=True)
    Repositorio(lambda: db).liberar_vencidas_de_cotizacion(db, cot, _lease_s())
    return estado_agente.grupos_con_operacion_activa(db, cot, None)


def aplicar_respuesta(db: Session, cotizacion_id: str, respuesta: RespuestaAccion) -> EstadoCotizacion:
    """CT-004: aplica la respuesta de la persona a una acción con la lógica semántica de P1 y deja P2 y el agente coherentes. Sin llamadas a OpenRouter."""
    cot = cotizaciones.cargar(db, cotizacion_id, bloquear=True)
    if Estado(cot.estado) in cotizaciones.ESTADOS_BLOQUEADOS:
        raise AppError(409, "estado_incompatible", f"La cotización está en '{cot.estado}' y ya no acepta cambios", {"estado": cot.estado})
    accion = next((a for a in cot.acciones if a.codigo == respuesta.accion_id), None)
    if accion is None:
        raise AppError(404, "accion_no_encontrada", f"No existe la acción '{respuesta.accion_id}'")
    if accion.resuelta:
        raise AppError(409, "accion_resuelta", f"La acción '{accion.codigo}' ya fue respondida")
    if respuesta.metodo.value not in accion.metodos_permitidos:
        raise AppError(422, "metodo_no_permitido", f"La acción '{accion.codigo}' no acepta el método '{respuesta.metodo.value}'",
                       {"metodos_permitidos": accion.metodos_permitidos})
    grupo_id = accion.grupo_id
    exigir_cotizacion_libre(db, cot, grupo_id)

    estado, fila = estado_agente.estado_autoritativo(db, cot, grupo_id)
    herramientas = AdaptadorCatalogoP2(db)  # solo lecturas del catálogo de PostgreSQL, en esta misma transacción
    try:
        r = evid.responder(estado, accion.codigo, respuesta.metodo, respuesta.descripcion, respuesta.peso_unitario_kg, herramientas)
        if any(c.tipo == "catalogo_no_disponible" for c in r.estado_grupo.coincidencias.values()):
            # AI-008: lo que quedó sin catálogo se completa AHORA (solo eso; sin fotografía ni proveedor) y sin pisar lo que dijo la persona.
            # Va DESPUÉS de aplicar la respuesta: la pregunta que contesta la persona puede dejar de existir al recuperar el catálogo.
            recuperado = evid.reenriquecer(r.estado_grupo, herramientas)
            if recuperado.estado_grupo.catalogo_disponible:
                r = recuperado
    except evid.ErrorEvidencia as exc:
        raise AppError(_HTTP_EVIDENCIA.get(exc.codigo, 409), exc.codigo, exc.mensaje) from exc

    conocidos = {i.codigo for i in cot.items if i.grupo_id == grupo_id}
    conocidas_acc = {a.codigo for a in cot.acciones if a.grupo_id == grupo_id}
    publico = r.resultado
    cotizaciones.guardar_estado(db, cotizacion_id, publico.estado, publico.objetos, publico.acciones_requeridas, grupo_id=grupo_id, motivo=publico.motivo or None)
    db.refresh(cot)
    ids_obj, ids_act = op.ids_de(r.estado_grupo)
    mapa = op.mapa_de_ids_nuevos(ids_obj, conocidos, [i.codigo for i in cot.items if i.grupo_id == grupo_id])
    mapa.update(op.mapa_de_ids_nuevos(ids_act, conocidas_acc, [a.codigo for a in cot.acciones if a.grupo_id == grupo_id and not a.resuelta]))
    nuevo = op.remapear_ids(r.estado_grupo, mapa)
    # Lo que P2 guardó (redondeos incluidos) es lo que queda en el estado del agente: nunca dos inventarios distintos.
    nuevo, fila = estado_agente.estado_autoritativo(db, cot, grupo_id, fila, base=nuevo)
    estado_agente.guardar_estado_agente(db, cot, nuevo, fila)

    accion.respuesta = respuesta.model_dump(mode="json", exclude_none=True)  # la respuesta de la persona, no «ya_no_aplica»
    if accion.resuelta_en is None:
        accion.resuelta_en = cotizaciones._ahora()  # noqa: SLF001
    accion.resuelta = True
    db.flush()
    return cotizaciones.recuperar_estado(db, cotizacion_id)


def preparar_confirmacion(db: Session, cotizacion_id: str, inventario: list | None = None, ids_eliminados: list[str] | None = None) -> Cotizacion:
    """Antes de confirmar: bloquea la cotización, cierra operaciones vencidas, rechaza (409) si hay un análisis de fotografía en curso y (COR-015)
    rechaza (422) un inventario que degrade lo ya guardado. Todo ocurre ANTES de escribir nada: un rechazo no deja rastro."""
    cot = cotizaciones.cargar(db, cotizacion_id, bloquear=True)
    exigir_cotizacion_libre(db, cot)
    if inventario is not None and Estado(cot.estado) not in cotizaciones.ESTADOS_BLOQUEADOS:  # ya calculada: P2 responde su propio 409
        validar_confirmacion(cot, inventario, ids_eliminados or [])
    return cot


def _peso(o) -> tuple | None:
    p = o.peso_unitario_kg
    return None if p is None else tuple(None if v is None else round(float(v), 3) for v in (p.min, p.estimado, p.max))


def _medidas(o) -> tuple | None:
    return None if o.medidas_cm is None else tuple(round(float(v), 2) for v in o.medidas_cm)


def _validar_identificadores(cot: Cotizacion, inventario: list, eliminados: list[str]) -> None:
    """COR-015.1: integridad de ids (422 `identificadores_invalidos`) y eliminación explícita (omitir sin listar → 422 `confirmacion_degrada_datos`).
    Los ids son por cotización (`obj-NNN`): uno que no esté en ESTA cotización —desconocido o de otra— nunca se interpreta como alta."""
    existentes = {i.codigo for i in cot.items}
    problemas: list[dict] = []
    vistos: set[str] = set()
    for o in inventario:
        if o.id is None:
            continue
        if o.id not in existentes:
            problemas.append({"tipo": "id_desconocido", "id": o.id, "nombre": o.nombre, "motivo": "el id no pertenece al inventario de esta cotización; los objetos nuevos van sin id"})
        elif o.id in vistos:
            problemas.append({"tipo": "id_duplicado", "id": o.id, "nombre": o.nombre, "motivo": "el id aparece más de una vez en el inventario"})
        vistos.add(o.id)
    en_inventario = {o.id for o in inventario if o.id is not None}
    vistos_elim: set[str] = set()
    for i in eliminados:
        if i not in existentes:
            problemas.append({"tipo": "id_eliminado_desconocido", "id": i, "motivo": "ids_eliminados contiene un id que no pertenece a esta cotización"})
        elif i in vistos_elim:
            problemas.append({"tipo": "id_eliminado_duplicado", "id": i, "motivo": "el id aparece más de una vez en ids_eliminados"})
        elif i in en_inventario:
            problemas.append({"tipo": "id_en_inventario_y_eliminado", "id": i, "motivo": "el id está a la vez en inventario e ids_eliminados"})
        vistos_elim.add(i)
    if problemas:
        raise AppError(422, "identificadores_invalidos", "Los identificadores del inventario o de ids_eliminados no son válidos", {"problemas": problemas})
    omitidos = [i for i in cot.items if i.codigo not in en_inventario and i.codigo not in set(eliminados)]
    if omitidos:
        raise AppError(422, "confirmacion_degrada_datos",
                       "Faltan objetos del inventario guardado: para quitar uno a propósito, incluye su id en ids_eliminados; no se elimina por omisión.",
                       {"objetos": [{"objeto_id": i.codigo, "nombre": i.nombre, "campo": "id", "motivo": "omitido del inventario sin estar en ids_eliminados",
                                     "valor_actual": i.codigo} for i in omitidos]})


def validar_confirmacion(cot: Cotizacion, inventario: list, ids_eliminados: list[str] | None = None) -> None:
    """COR-015: compara el inventario recibido con el AUTORITATIVO (PostgreSQL) por `id` y rechaza (422 `confirmacion_degrada_datos`) lo que borraría o
    falsearía lo ya registrado. No adivina si un `null` es una eliminación deliberada o un defecto del cliente: se rechaza y se indica qué corregir.

    Permitido (contrato existente): cambiar cantidades, editar peso o medidas con `origen = usuario`, cambiar el nombre, añadir objetos (SIN `id`; uno
    desconocido o ajeno se rechaza) y quitar objetos SOLO listándolos en `ids_eliminados` (COR-015.1: primero se validan los identificadores, 422
    `identificadores_invalidos`, y la omisión sin listar da 422 `confirmacion_degrada_datos`). Rechazado, por objeto existente: cambiar `grupo_id`; dejar a `null` `categoria`, `contenido`, `medidas_cm`,
    `peso_unitario_kg` o (sin renombrar) `catalogo_id`; cambiar el valor de medidas o peso sin declarar `origen = usuario`; y bajar la procedencia
    (un dato `usuario` no puede pasar a `catalogo`/`desconocido`; uno de catálogo no puede pasar a `desconocido` con el mismo valor)."""
    _validar_identificadores(cot, inventario, ids_eliminados or [])
    actuales = {i.codigo: cotizaciones._a_objeto(i) for i in cot.items}  # noqa: SLF001
    problemas: list[dict] = []

    def malo(o, campo: str, motivo: str, actual=None) -> None:
        problemas.append({"objeto_id": o.id, "nombre": o.nombre, "campo": campo, "motivo": motivo, "valor_actual": actual})

    for o in inventario:
        a = actuales.get(o.id) if o.id is not None else None
        if a is None:
            continue  # objeto nuevo
        if o.grupo_id != a.grupo_id:
            malo(o, "grupo_id", "cambia de grupo", a.grupo_id)
        if a.categoria is not None and o.categoria is None:
            malo(o, "categoria", "se borraría la categoría guardada", a.categoria)
        if a.catalogo_id is not None and o.catalogo_id is None and o.nombre == a.nombre:
            malo(o, "catalogo_id", "se borraría la referencia al catálogo", a.catalogo_id)
        if a.contenido is not None and not (o.contenido or "").strip():
            malo(o, "contenido", "se borraría el contenido registrado", a.contenido)
        for campo, valor, origen, previo, origen_previo in (
            ("medidas_cm", _medidas(o), o.origen_medidas, _medidas(a), a.origen_medidas),
            ("peso_unitario_kg", _peso(o), o.origen_peso, _peso(a), a.origen_peso),
        ):
            campo_origen = "origen_medidas" if campo == "medidas_cm" else "origen_peso"
            if previo is not None and valor is None:
                malo(o, campo, "se borraría un dato conocido (no se confunde un valor desconocido con cero)", _json_valor(previo))
            elif valor != previo and origen is not OrigenDato.USUARIO:
                malo(o, campo_origen, "un valor editado debe declararse con origen 'usuario'", origen_previo.value)
            elif valor == previo and valor is not None and origen is not origen_previo and not (origen is OrigenDato.USUARIO):
                malo(o, campo_origen, "la procedencia de un dato no puede cambiar sin cambiar el dato (un dato del usuario no pasa a catálogo)", origen_previo.value)
    if problemas:
        raise AppError(422, "confirmacion_degrada_datos",
                       "El inventario enviado borraría o falsearía datos ya registrados; reenvía el inventario completo tal como lo devolvió el servidor, "
                       "cambiando solo lo que la persona editó (con origen 'usuario').", {"objetos": problemas})


def _json_valor(v):
    return list(v) if isinstance(v, tuple) else v


def sincronizar_tras_confirmar(db: Session, cotizacion_id: str) -> None:
    """El estado del agente queda coordinado con el confirmado (o de revisión manual) de P2: mismo inventario, acciones y estado por grupo."""
    cot = cotizaciones.cargar(db, cotizacion_id)
    estado_agente.sincronizar_cotizacion(db, cot)
