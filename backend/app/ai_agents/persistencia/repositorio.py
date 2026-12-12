"""AI-009.A: transacciones del análisis sobre PostgreSQL, reutilizando los servicios de P2 (`cotizaciones`, `consumo_ia`).

Reglas (todas verificadas por `tests_postgres/test_endpoint_analizar.py`):
- CADA método abre su propia sesión, hace COMMIT al terminar y la cierra. Nunca hay una transacción abierta durante la llamada al proveedor
  ni durante las consultas al catálogo, y una sesión nunca se comparte entre hilos.
- La cotización se bloquea con `SELECT … FOR UPDATE` (`cotizaciones.cargar(bloquear=True)`): la comprobación de límites, la idempotencia y la
  reserva ocurren dentro de esa única sección crítica, así que dos procesos (o un reinicio a mitad) no pueden exceder un límite.
- El inventario, las acciones, los contadores de fotografías y el consumo siguen siendo de P2; aquí solo se añade `ai_operaciones`
  (idempotencia y reservas) y `ai_estados_grupo` (el `EstadoGrupo` del agente).
"""

from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Iterator

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai_agents import evidencia as evid
from app.ai_agents import operacion as op
from app.ai_agents.operacion import ErrorOperacion, ProveedorElegido
from app.ai_agents.persistencia import estado_agente
from app.ai_agents.persistencia.modelos import AIEstadoGrupo, AIOperacion
from app.ai_agents.schemas.contrato import AccionRequerida as AccionIA
from app.ai_agents.schemas.contrato import ObjetoInventario as ObjetoIA
from app.errors import AppError
from app.models import Accion, Cotizacion, Grupo
from app.schemas.contrato import EventoConsumoIA, ResultadoAnalisis
from app.schemas.cotizacion import AnalisisFoto
from app.services import consumo_ia, cotizaciones
from app.schemas.contrato import Estado


@dataclass
class Reserva:
    """Resultado de reservar: lo que el servicio necesita para llamar al proveedor SIN volver a leer la base."""

    operacion_id: int
    request_id: str
    intento: int
    estado: evid.EstadoGrupo
    tipo_servicio: str
    llamadas_reservadas: int
    proveedor: ProveedorElegido
    sha256: str
    accion_id: str | None
    clave: str


@dataclass
class Reproduccion:
    """La operación ya existía: se devuelve lo guardado, sin ejecutar nada."""

    status: int
    cuerpo: dict
    estado: str


@dataclass
class Final:
    status: int
    cuerpo: dict
    fotos_usadas: int
    fotos_restantes: int
    simulado: bool
    cabeceras: dict[str, str] = field(default_factory=dict)


def _json(modelo: Any) -> dict:
    return modelo.model_dump(mode="json")


def _analisis_foto(resultado: ResultadoAnalisis, proveedor: ProveedorElegido, request_id: str | None) -> dict:
    """Contrato unificado (INT-002): `ResultadoAnalisis` de P1/P2 + `request_id`, `simulado`, `proveedor` y `modelo` (los pide P2 y el frontend)."""
    return _json(AnalisisFoto(**resultado.model_dump(), request_id=request_id, simulado=proveedor.simulado, proveedor=proveedor.nombre, modelo=proveedor.modelo))


class Repositorio:
    def __init__(self, fabrica: Callable[[], Session]):
        self._fabrica = fabrica

    @contextmanager
    def _tx(self) -> Iterator[Session]:
        """Una transacción corta: COMMIT si todo salió bien, ROLLBACK si hubo cualquier excepción. La sesión nace y muere aquí."""
        db = self._fabrica()
        try:
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    # --- lectura barata antes de gastar CPU en la imagen ---------------------------------------------------------------------------------

    def verificar_cotizacion(self, cotizacion_id: str) -> None:
        """404 si no existe; 409 si ya no acepta cambios (calculando o completada). Solo lectura."""
        db = self._fabrica()
        try:
            c = cotizaciones.cargar(db, cotizacion_id)
            if Estado(c.estado) in cotizaciones.ESTADOS_BLOQUEADOS:
                raise AppError(409, "estado_incompatible", f"La cotización está en '{c.estado}' y ya no acepta cambios", {"estado": c.estado})
        finally:
            db.rollback()
            db.close()

    # --- 1. reservar -----------------------------------------------------------------------------------------------------------------------

    def reservar(self, *, cotizacion_id: str, grupo_id: str, accion_id: str | None, clave: str, huella: str, sha256: str, proveedor: ProveedorElegido,
                 llamadas: int, tope_llamadas: int, lease_s: float) -> Reserva | Reproduccion:
        """Sección crítica de entrada. Todo o nada: o queda reservada la operación (foto contada en P2 + fila de idempotencia + llamadas reales
        apartadas) o no cambia nada y se lanza el error que corresponda."""
        with self._tx() as db:
            cot = cotizaciones.cargar(db, cotizacion_id, bloquear=True)

            previa = db.scalar(select(AIOperacion).where(AIOperacion.cotizacion_id == cot.id, AIOperacion.clave == clave).with_for_update())
            if previa is not None:
                return self._reproducir(db, cot, previa, huella, lease_s)

            self._liberar_vencidas(db, cot, grupo_id, lease_s)
            activa = db.scalar(select(AIOperacion.id).where(AIOperacion.cotizacion_id == cot.id, AIOperacion.grupo_id == grupo_id,
                                                           AIOperacion.estado.in_(op.ESTADOS_ACTIVOS)))
            if activa is not None:
                raise ErrorOperacion(409, "grupo_ocupado", "Ya hay un análisis en curso para este grupo; espera a que termine.", {"grupo_id": grupo_id})

            # (tras cerrar las vencidas, que pueden contar un fallo técnico) INT-002: el inventario, las acciones y el estado salen de P2 (autoritativos); del agente solo la evidencia y las tomas.
            estado, _fila = estado_agente.estado_autoritativo(db, cot, grupo_id)

            self._validar_accion(db, cot, grupo_id, accion_id)
            try:
                evid.verificar_foto_permitida(estado, sha256)  # 429 reintentos_agotados · 409 limite_de_fotos · 409 foto_ya_analizada
            except evid.ErrorEvidencia as exc:
                raise ErrorOperacion(429 if exc.codigo == "reintentos_agotados" else 409, exc.codigo, exc.mensaje, {"grupo_id": grupo_id}) from exc

            reservadas = 0
            if llamadas:
                usadas = db.scalar(select(func.coalesce(func.sum(func.coalesce(AIOperacion.llamadas_realizadas, AIOperacion.llamadas_reservadas)), 0))
                                   .where(AIOperacion.cotizacion_id == cot.id))
                if usadas >= tope_llamadas:
                    raise ErrorOperacion(429, "limite_llamadas_cotizacion", f"Esta cotización ya usó sus {tope_llamadas} llamadas al proveedor de IA.",
                                         {"limite": tope_llamadas})
                reservadas = min(llamadas, tope_llamadas - usadas)

            # P2: cuenta la foto del grupo (409 intentos_agotados, 429 reintentos_agotados, 409 estado bloqueado) y deja el grupo en `analyzing`.
            intento = cotizaciones.registrar_intento(db, cotizacion_id, grupo_id)
            en_cotizacion = db.scalar(select(func.coalesce(func.sum(Grupo.intentos_usuario), 0)).where(Grupo.cotizacion_id == cot.id))
            if en_cotizacion > op.MAX_FOTOS_COTIZACION:
                raise ErrorOperacion(409, "limite_fotos_cotizacion", f"Máximo {op.MAX_FOTOS_COTIZACION} fotografías por cotización.",
                                     {"limite": op.MAX_FOTOS_COTIZACION})  # la excepción revierte también el intento recién contado
            if intento != len(estado.tomas) + 1:
                raise ErrorOperacion(409, "estado_inconsistente", "El estado guardado del grupo no coincide con el contador de fotografías; revisión necesaria.",
                                     {"grupo_id": grupo_id, "intento_p2": intento, "tomas_guardadas": len(estado.tomas)})

            # Los ids nuevos que cree el agente seguirán la numeración del servidor (así casi nunca hay que reasignarlos).
            estado = estado.model_copy(update={"siguiente_objeto": max(estado.siguiente_objeto, cot.contador_objetos + 1),
                                               "siguiente_accion": max(estado.siguiente_accion, cot.contador_acciones + 1)})
            fila = AIOperacion(cotizacion_id=cot.id, grupo_id=grupo_id, clave=clave, huella=huella, sha256_imagen=sha256, accion_id=accion_id,
                               estado="reservada", intento=intento, proveedor=proveedor.nombre, modelo=proveedor.modelo, simulado=proveedor.simulado,
                               request_id=op.nuevo_request_id(), llamadas_reservadas=reservadas, foto_contada=True)
            db.add(fila)
            try:
                with db.begin_nested():
                    db.flush()
            except IntegrityError as exc:  # otra petición con la misma clave ganó la carrera (no debería: tenemos el bloqueo de la cotización)
                raise ErrorOperacion(409, "operacion_en_curso", "Ya hay una operación con esa clave en curso.") from exc
            return Reserva(operacion_id=fila.id, request_id=fila.request_id, intento=intento, estado=estado, tipo_servicio=cot.tipo_servicio.codigo,
                           llamadas_reservadas=reservadas, proveedor=proveedor, sha256=sha256, accion_id=accion_id, clave=clave)

    def _reproducir(self, db: Session, cot: Cotizacion, previa: AIOperacion, huella: str, lease_s: float) -> Reproduccion:
        if previa.huella != huella:
            raise ErrorOperacion(409, "clave_reutilizada", "Esa clave de idempotencia ya se usó con otro contenido.", {"clave": previa.clave})
        if previa.estado in op.ESTADOS_ACTIVOS:
            if not self._vencida(previa, lease_s):
                raise ErrorOperacion(409, "operacion_en_curso", "Esa operación sigue en curso; espera su resultado.", {"clave": previa.clave})
            self._cerrar_como_desconocida(db, cot, previa)
        if previa.estado == "resultado_desconocido" or previa.respuesta is None:
            # Se DEVUELVE (no se lanza): la transacción debe confirmar el cierre de la operación vencida (foto devuelta, fallo contado).
            error = {"error": {"codigo": "resultado_desconocido", "detalles": {"clave": previa.clave}, "mensaje":
                     "El resultado de esa operación se desconoce (el servidor se interrumpió o el proveedor no respondió). No se reenvía "
                     "automáticamente; si quieres reintentar, envía la fotografía con una clave nueva."}}
            return Reproduccion(status=409, cuerpo=error, estado="resultado_desconocido")
        return Reproduccion(status=previa.http_status or 200, cuerpo=previa.respuesta, estado=previa.estado)

    @staticmethod
    def _vencida(fila: AIOperacion, lease_s: float) -> bool:
        return (op.ahora() - fila.actualizado_en).total_seconds() > lease_s

    def liberar_vencidas_de_cotizacion(self, db: Session, cot: Cotizacion, lease_s: float) -> None:
        """Cierra (sin reenviar nada) las operaciones activas que superaron su plazo, en TODOS los grupos. La usan /responder y /confirmar."""
        for grupo_id in sorted(set(db.scalars(select(AIOperacion.grupo_id).where(AIOperacion.cotizacion_id == cot.id, AIOperacion.estado.in_(op.ESTADOS_ACTIVOS))))):
            self._liberar_vencidas(db, cot, grupo_id, lease_s)

    def _liberar_vencidas(self, db: Session, cot: Cotizacion, grupo_id: str, lease_s: float) -> None:
        for fila in db.scalars(select(AIOperacion).where(AIOperacion.cotizacion_id == cot.id, AIOperacion.grupo_id == grupo_id,
                                                         AIOperacion.estado.in_(op.ESTADOS_ACTIVOS)).with_for_update()):
            if self._vencida(fila, lease_s):
                self._cerrar_como_desconocida(db, cot, fila)

    def _cerrar_como_desconocida(self, db: Session, cot: Cotizacion, fila: AIOperacion) -> None:
        """Una operación que nunca terminó. Si NO llegó a contactar al proveedor (`reservada`) es un fallo sin consecuencias; si pudo haberlo
        contactado (`proveedor_en_curso`) su resultado se desconoce y NUNCA se reenvía sola. En ambos casos la fotografía se devuelve (un fallo
        técnico no es una toma) y las llamadas reservadas se conservan como gastadas (peor caso) salvo que no hubo contacto."""
        contacto = fila.estado == "proveedor_en_curso"
        self._devolver_foto(db, cot, fila)
        fila.estado = "resultado_desconocido" if contacto else "fallida"
        fila.codigo_error = "resultado_desconocido" if contacto else "no_enviada"
        fila.llamadas_realizadas = None if contacto else 0
        fila.http_status = fila.respuesta = None
        self._estado_tras_fallo(db, cot, fila.grupo_id, fila.codigo_error)

    def _devolver_foto(self, db: Session, cot: Cotizacion, fila: AIOperacion) -> None:
        if not fila.foto_contada:
            return
        try:
            with db.begin_nested():
                cotizaciones.anular_intento_por_fallo(db, cot.codigo, fila.grupo_id)
        except AppError:  # el grupo ya no estaba `analyzing`: no hay nada que devolver
            pass
        fila.foto_contada = False

    def _estado_tras_fallo(self, db: Session, cot: Cotizacion, grupo_id: str, codigo: str) -> evid.ResultadoGrupo | None:
        fila = db.scalar(select(AIEstadoGrupo).where(AIEstadoGrupo.cotizacion_id == cot.id, AIEstadoGrupo.grupo_id == grupo_id).with_for_update())
        estado = evid.EstadoGrupo.model_validate(fila.estado) if fila else evid.nuevo_estado(cot.codigo, grupo_id)
        try:
            r = evid.registrar_fallo_tecnico(estado, codigo)
        except evid.ErrorEvidencia:
            return None
        self._guardar_estado(db, cot, r.estado_grupo, fila)
        return r

    def _guardar_estado(self, db: Session, cot: Cotizacion, estado: evid.EstadoGrupo, fila: AIEstadoGrupo | None = None) -> None:
        estado_agente.guardar_estado_agente(db, cot, estado, fila)

    def _validar_accion(self, db: Session, cot: Cotizacion, grupo_id: str, accion_id: str | None) -> None:
        if accion_id is None:
            return
        accion = db.scalar(select(Accion).where(Accion.cotizacion_id == cot.id, Accion.codigo == accion_id))
        if accion is None or accion.grupo_id != grupo_id or accion.resuelta:
            raise ErrorOperacion(422, "accion_invalida", "Esa acción no existe, ya se resolvió o es de otro grupo de esta cotización.", {"accion_id": accion_id})
        if "fotografia" not in accion.metodos_permitidos:
            raise ErrorOperacion(422, "metodo_no_permitido", "Esa acción no admite una fotografía como respuesta.", {"accion_id": accion_id})

    # --- 2. marcar que se va a contactar al proveedor -------------------------------------------------------------------------------------

    def marcar_en_curso(self, reserva: Reserva, cotizacion_id: str, grupo_id: str) -> None:
        """Se confirma (commit) ANTES de salir: si el proceso muere ahora, la operación queda `proveedor_en_curso` y su resultado es desconocido."""
        with self._tx() as db:
            fila = db.scalar(select(AIOperacion).where(AIOperacion.id == reserva.operacion_id).with_for_update())
            if fila is None or fila.estado != "reservada":
                raise ErrorOperacion(409, "operacion_vencida", "La operación ya no está vigente.")
            fila.estado = "proveedor_en_curso"
            if not reserva.proveedor.simulado:  # CT-006: constancia durable de la llamada real antes de enviarla
                consumo_ia.registrar_consumo_ia(db, EventoConsumoIA(**op.evento_reserva(
                    request_id=op.request_id_consumo(fila.request_id), cotizacion_id=cotizacion_id, grupo_id=grupo_id, proveedor=reserva.proveedor, fecha=op.ahora())))

    # --- 3a. éxito -------------------------------------------------------------------------------------------------------------------------

    def finalizar_exito(self, reserva: Reserva, cotizacion_id: str, grupo_id: str, resultado: evid.ResultadoGrupo, consumo: Any, intento_llamada: int) -> Final:
        with self._tx() as db:
            cot = cotizaciones.cargar(db, cotizacion_id, bloquear=True)
            fila = db.scalar(select(AIOperacion).where(AIOperacion.id == reserva.operacion_id).with_for_update())
            evento = op.evento_resultado(consumo, request_id=op.request_id_consumo(fila.request_id, intento_llamada), cotizacion_id=cotizacion_id, grupo_id=grupo_id,
                                         proveedor=reserva.proveedor, fecha=op.ahora())
            if fila.estado not in op.ESTADOS_ACTIVOS:
                # Tardó más que la reserva y se dio por desconocida: la llamada SÍ ocurrió, así que su consumo se registra; el resultado no se aplica.
                consumo_ia.registrar_consumo_ia(db, EventoConsumoIA(**evento))
                raise ErrorOperacion(409, "operacion_vencida", "El análisis terminó fuera de tiempo y no se aplicó; vuelve a enviar la fotografía con una clave nueva.")
            previo = db.scalar(select(AIEstadoGrupo).where(AIEstadoGrupo.cotizacion_id == cot.id, AIEstadoGrupo.grupo_id == grupo_id).with_for_update())
            conocidos = {i.codigo for i in cot.items if i.grupo_id == grupo_id}
            conocidas_acc = {a.codigo for a in cot.acciones if a.grupo_id == grupo_id}

            estado_nuevo = resultado.estado_grupo
            guardado = cotizaciones.guardar_analisis(db, self._con_ids_del_servidor(resultado))
            db.refresh(cot)
            ids_obj, ids_act = op.ids_de(estado_nuevo)
            mapa = op.mapa_de_ids_nuevos(ids_obj, conocidos, [o.id for o in guardado.objetos])
            mapa.update(op.mapa_de_ids_nuevos(ids_act, conocidas_acc, [a.id for a in guardado.acciones_requeridas]))
            estado_nuevo = op.remapear_ids(estado_nuevo, mapa)
            # La fuente de verdad es PostgreSQL: lo que P2 guardó (con sus redondeos y su estado) es lo que queda en el estado del agente.
            estado_nuevo = estado_nuevo.model_copy(update={
                "inventario": [ObjetoIA.model_validate(o.model_dump(mode="json")) for o in guardado.objetos],
                "acciones": [AccionIA.model_validate(a.model_dump(mode="json")) for a in guardado.acciones_requeridas],
                "estado": guardado.estado})
            self._guardar_estado(db, cot, estado_nuevo, previo)

            consumo_ia.registrar_consumo_ia(db, EventoConsumoIA(**evento))
            fila.estado, fila.llamadas_realizadas = "completada", (0 if reserva.proveedor.simulado else intento_llamada)
            cuerpo = _analisis_foto(guardado, reserva.proveedor, evento["request_id"])
            fila.respuesta, fila.http_status = cuerpo, 200
            usadas = len(estado_nuevo.tomas)
            return Final(200, cuerpo, usadas, max(0, op.MAX_FOTOS_GRUPO - usadas), reserva.proveedor.simulado)

    @staticmethod
    def _con_ids_del_servidor(resultado: evid.ResultadoGrupo) -> ResultadoAnalisis:
        """`ResultadoAnalisis` de P2 a partir del contractual del agente (mismo contrato; se revalida con el esquema de P2)."""
        return ResultadoAnalisis.model_validate(resultado.resultado.model_dump(mode="json"))

    # --- 3b. fallo técnico -----------------------------------------------------------------------------------------------------------------

    def finalizar_fallo(self, reserva: Reserva, cotizacion_id: str, grupo_id: str, *, codigo: str, http_status: int, mensaje: str, evento: dict | None,
                        llamadas_realizadas: int | None, desconocido: bool = False) -> Final:
        """Fallo técnico del proveedor (o del agente) tras contactarlo: NO consume fotografía. Si es el tercero del grupo, pasa a manual_review y
        se devuelve un `ResultadoAnalisis` normal (200); si no, un error HTTP con el estado del grupo."""
        with self._tx() as db:
            cot = cotizaciones.cargar(db, cotizacion_id, bloquear=True)
            fila = db.scalar(select(AIOperacion).where(AIOperacion.id == reserva.operacion_id).with_for_update())
            if evento is not None:
                consumo_ia.registrar_consumo_ia(db, EventoConsumoIA(**evento))
            if fila.estado not in op.ESTADOS_ACTIVOS:
                raise ErrorOperacion(409, "operacion_vencida", "La operación ya no estaba vigente cuando terminó.")
            self._devolver_foto(db, cot, fila)
            r = self._estado_tras_fallo(db, cot, grupo_id, codigo)
            fila.estado = "resultado_desconocido" if desconocido else "fallida"
            fila.codigo_error = codigo
            fila.llamadas_realizadas = llamadas_realizadas
            grupo = db.scalar(select(Grupo).where(Grupo.cotizacion_id == cot.id, Grupo.grupo_id == grupo_id))
            db.refresh(grupo)
            usadas = grupo.intentos_usuario
            if grupo.estado == Estado.MANUAL_REVIEW.value and r is not None:
                cuerpo = _analisis_foto(ResultadoAnalisis.model_validate(r.resultado.model_dump(mode="json")), reserva.proveedor,
                                        evento["request_id"] if evento else None)
                fila.respuesta, fila.http_status = cuerpo, 200
                return Final(200, cuerpo, usadas, max(0, op.MAX_FOTOS_GRUPO - usadas), reserva.proveedor.simulado)
            cuerpo = {"error": {"codigo": codigo, "mensaje": mensaje, "detalles": {"estado": grupo.estado, "reintentos_tecnicos": grupo.reintentos_tecnicos,
                                                                                  "fotos_usadas": usadas, "fotos_restantes": max(0, op.MAX_FOTOS_GRUPO - usadas)}}}
            fila.respuesta, fila.http_status = cuerpo, http_status
            return Final(http_status, cuerpo, usadas, max(0, op.MAX_FOTOS_GRUPO - usadas), reserva.proveedor.simulado)

    # --- estado del grupo y recuperación del catálogo --------------------------------------------------------------------------------------

    def estado_grupo(self, cotizacion_id: str, grupo_id: str) -> tuple[evid.EstadoGrupo | None, list[str]]:
        db = self._fabrica()
        try:
            cot = cotizaciones.cargar(db, cotizacion_id)
            fila = db.scalar(select(AIEstadoGrupo).where(AIEstadoGrupo.cotizacion_id == cot.id, AIEstadoGrupo.grupo_id == grupo_id))
            return (evid.EstadoGrupo.model_validate(fila.estado), list(fila.reenriquecer or [])) if fila else (None, [])
        finally:
            db.rollback()
            db.close()

    def aplicar_reenriquecimiento(self, cotizacion_id: str, grupo_id: str, base_version: int, resultado: evid.ResultadoGrupo) -> bool:
        """Guarda SOLO el resultado de reintentar el catálogo para los objetos pendientes. Si el estado cambió mientras tanto (otra operación),
        no se aplica (se reintenta después): nunca se pisa información más reciente."""
        with self._tx() as db:
            cot = cotizaciones.cargar(db, cotizacion_id, bloquear=True)
            fila = db.scalar(select(AIEstadoGrupo).where(AIEstadoGrupo.cotizacion_id == cot.id, AIEstadoGrupo.grupo_id == grupo_id).with_for_update())
            if fila is None or fila.version != base_version:
                return False
            r = resultado.resultado
            conocidos = {i.codigo for i in cot.items if i.grupo_id == grupo_id}
            conocidas_acc = {a.codigo for a in cot.acciones if a.grupo_id == grupo_id}
            cotizaciones.guardar_estado(db, cotizacion_id, r.estado, r.objetos, r.acciones_requeridas, grupo_id=grupo_id, motivo=r.motivo or None)
            db.refresh(cot)
            ids_obj, ids_act = op.ids_de(resultado.estado_grupo)
            guardados_obj = [i.codigo for i in cot.items if i.grupo_id == grupo_id]
            guardadas_acc = [a.codigo for a in cot.acciones if a.grupo_id == grupo_id and not a.resuelta]
            mapa = op.mapa_de_ids_nuevos(ids_obj, conocidos, guardados_obj)
            mapa.update(op.mapa_de_ids_nuevos(ids_act, conocidas_acc, guardadas_acc))
            self._guardar_estado(db, cot, op.remapear_ids(resultado.estado_grupo, mapa), fila)
            return True

    def version_estado(self, cotizacion_id: str, grupo_id: str) -> int | None:
        db = self._fabrica()
        try:
            cot = cotizaciones.cargar(db, cotizacion_id)
            return db.scalar(select(AIEstadoGrupo.version).where(AIEstadoGrupo.cotizacion_id == cot.id, AIEstadoGrupo.grupo_id == grupo_id))
        finally:
            db.rollback()
            db.close()
