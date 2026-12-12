"""INT-002: el `EstadoGrupo` del agente (metadatos de evidencia) frente a las tablas de dominio de P2 (fuente AUTORITATIVA del inventario).

`ai_estados_grupo.estado` guarda lo que solo el agente sabe (tomas y su evidencia, comparación de tomas, coincidencias con el catálogo, respuestas,
campos que dijo la persona). El inventario, las acciones pendientes y el estado del grupo se leen SIEMPRE de PostgreSQL (P2) antes de cada operación
del agente: así una respuesta, una edición o una confirmación hechas por otra vía nunca se pierden ni se «restauran» al analizar otra fotografía.
Todo ocurre dentro de la transacción del llamador (con la cotización bloqueada); aquí no se hace commit.
"""

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai_agents import evidencia as evid
from app.ai_agents.persistencia.modelos import AIEstadoGrupo
from app.ai_agents.schemas.contrato import AccionRequerida as AccionIA
from app.ai_agents.schemas.contrato import ObjetoInventario as ObjetoIA
from app.models import Cotizacion
from app.schemas.contrato import Estado, OrigenDato
from app.services import cotizaciones


def _json(modelo: Any) -> dict:
    return modelo.model_dump(mode="json")


def fila_estado(db: Session, cot: Cotizacion, grupo_id: str, bloquear: bool = True) -> AIEstadoGrupo | None:
    consulta = select(AIEstadoGrupo).where(AIEstadoGrupo.cotizacion_id == cot.id, AIEstadoGrupo.grupo_id == grupo_id)
    return db.scalar(consulta.with_for_update() if bloquear else consulta)


def guardar_estado_agente(db: Session, cot: Cotizacion, estado: evid.EstadoGrupo, fila: AIEstadoGrupo | None = None) -> None:
    """Guarda el estado del agente y la lista de objetos que siguen sin catálogo (para reintentarlos sin otra fotografía ni proveedor)."""
    pendientes = [o.id for o in estado.inventario if o.id and (estado.coincidencias.get(o.id) and estado.coincidencias[o.id].tipo == "catalogo_no_disponible")]
    datos = _json(estado)
    fila = fila or fila_estado(db, cot, estado.grupo_id)
    if fila is None:
        db.add(AIEstadoGrupo(cotizacion_id=cot.id, grupo_id=estado.grupo_id, estado=datos, reenriquecer=pendientes, version=1))
    else:
        fila.estado, fila.reenriquecer, fila.version = datos, pendientes, fila.version + 1
    db.flush()


def estado_autoritativo(db: Session, cot: Cotizacion, grupo_id: str, fila: AIEstadoGrupo | None = None,
                        base: evid.EstadoGrupo | None = None) -> tuple[evid.EstadoGrupo, AIEstadoGrupo | None]:
    """`EstadoGrupo` del agente (`base`, o el guardado) con el inventario, las acciones pendientes y el estado del grupo tomados de P2 (lo que ve la persona)."""
    fila = fila or fila_estado(db, cot, grupo_id)
    if base is None:
        base = evid.EstadoGrupo.model_validate(fila.estado) if fila else evid.nuevo_estado(cot.codigo, grupo_id)
    filas = [i for i in cot.items if i.grupo_id == grupo_id]
    items = [cotizaciones._a_objeto(i) for i in filas]  # noqa: SLF001  (misma conversión que usa P2 para responder)
    acciones = [cotizaciones._a_accion(a) for a in cot.acciones if a.grupo_id == grupo_id and not a.resuelta]  # noqa: SLF001
    inventario = [ObjetoIA.model_validate(_json(o)) for o in items]
    ids = {o.id for o in inventario}
    # Procedencia «usuario»: lo que P2 marca como dicho por la persona (medidas, peso) se une a lo que el agente ya sabía (contenido, cantidad…).
    datos: dict[str, list[str]] = {k: list(v) for k, v in base.datos_usuario.items() if k in ids}
    for o in filas:
        for campo, origen in (("medidas", o.origen_medidas), ("peso", o.origen_peso)):
            if origen == OrigenDato.USUARIO.value and campo not in datos.setdefault(o.codigo, []):
                datos[o.codigo].append(campo)
    datos = {k: v for k, v in datos.items() if v}
    grupo = next((g for g in cot.grupos if g.grupo_id == grupo_id), None)
    estado = base.model_copy(update={
        "inventario": inventario,
        "acciones": [AccionIA.model_validate(_json(a)) for a in acciones],
        "datos_usuario": datos,
        "coincidencias": {k: v for k, v in base.coincidencias.items() if k in ids},
        "estado": Estado(grupo.estado) if grupo else base.estado,
        "siguiente_objeto": max(base.siguiente_objeto, cot.contador_objetos + 1),
        "siguiente_accion": max(base.siguiente_accion, cot.contador_acciones + 1),
    })
    return estado, fila


def sincronizar_cotizacion(db: Session, cot: Cotizacion) -> None:
    """Tras una operación que cambió el dominio por fuera del agente (p. ej. confirmar): refleja en el estado del agente lo que P2 guardó.
    Si la confirmación dejó la cotización calculada (`completed`) o en revisión manual, el estado del agente lo refleja (P2 conserva además el de cada grupo)."""
    db.refresh(cot)
    grupos = {g.grupo_id for g in cot.grupos}
    for grupo_id in sorted(grupos):
        fila = fila_estado(db, cot, grupo_id)
        if fila is None:
            continue  # sin análisis del agente en ese grupo: no hay nada que mantener
        estado, fila = estado_autoritativo(db, cot, grupo_id, fila)
        if cot.estado in (Estado.COMPLETED.value, Estado.MANUAL_REVIEW.value, Estado.CALCULATING.value):
            estado = estado.model_copy(update={"estado": Estado(cot.estado)})
        guardar_estado_agente(db, cot, estado, fila)


def grupos_con_operacion_activa(db: Session, cot: Cotizacion, grupo_id: str | None = None) -> list[str]:
    from app.ai_agents import operacion as op
    from app.ai_agents.persistencia.modelos import AIOperacion

    consulta = select(AIOperacion.grupo_id).where(AIOperacion.cotizacion_id == cot.id, AIOperacion.estado.in_(op.ESTADOS_ACTIVOS))
    if grupo_id is not None:
        consulta = consulta.where(AIOperacion.grupo_id == grupo_id)
    return sorted(set(db.scalars(consulta)))
