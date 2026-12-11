"""Une el agente de IA (P1) con los datos (P2): lo usan las rutas /api/ai/cotizaciones/...

Una foto (analizar):
1. Se valida y procesa la foto antes de gastar un intento del grupo.
2. registrar_intento cuenta la foto (máximo 2 por grupo) y deja el grupo en analyzing. Commit.
3. El proveedor la analiza: Mock (simulado, por defecto) u OpenRouter
   (AI_PROVIDER=openrouter, AI_LAB_REAL_ENABLED=true y OPENROUTER_API_KEY).
4. El agente arma el inventario con el catálogo de PostgreSQL y guardar_analisis lo guarda. Commit.
Si algo falla después del paso 2, anular_intento_por_fallo devuelve la foto al grupo: un fallo
técnico no cuenta como toma del usuario.

Consumo de IA: el real se registra con la transformación CT-006 de P1 desde su registro JSONL
(el mismo evento que exportaría P1, así que exportarlo después no choca); el simulado, en cero.

Idempotency-Key: la llave se reserva (commit) antes de actuar. Un reintento de una acción que
ya terminó recibe la misma respuesta; uno que llega mientras la primera sigue en curso recibe
409 solicitud_en_curso (no gasta otra foto ni paga otra llamada). Si la acción falla, la llave
se libera y el reintento vuelve a ejecutarla.
"""

import hashlib
import logging
import os
import uuid
from datetime import UTC, datetime, timedelta
from functools import cache

from sqlalchemy import delete, func, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.ai_agents.agents import AgenteAnalisis
from app.ai_agents.config import ConfigIA, ErrorConfiguracion
from app.ai_agents.consumo import ErrorRegistro
from app.ai_agents.controles import ControlesIA
from app.ai_agents.ct006 import transformar_libro
from app.ai_agents.imagenes import ErrorImagen, ImagenProcesada, procesar_imagen_async
from app.ai_agents.providers import ErrorProveedor, MockProvider
from app.ai_agents.providers.openrouter import OpenRouterProvider
from app.ai_agents.schemas.analisis import (
    ConsumoProveedor,
    ImagenEntrada,
    RespuestaProvider,
    SolicitudAnalisis,
)
from app.errors import AppError
from app.models import SolicitudIdempotente
from app.schemas.catalogo import ItemCatalogo
from app.schemas.contrato import (
    AccionRequerida,
    ConfirmacionInventario,
    EventoConsumoIA,
    MetodoRespuesta,
    ObjetoInventario,
    OrigenDato,
    RespuestaAccion,
    TipoAccion,
)
from app.schemas.cotizacion import AnalisisFoto
from app.services import catalogo, consumo_ia, cotizaciones

logger = logging.getLogger(__name__)

# Mismos códigos HTTP que el laboratorio de P1 para cada fallo del proveedor.
HTTP_POR_ERROR_PROVEEDOR = {
    "conexion": 503,
    "autenticacion": 503,  # no se dice al cliente que es un problema de credenciales
    "cuota": 429,
    "respuesta_invalida": 503,
    "escenario_desconocido": 422,
    "timeout": 504,
    "solicitud_invalida": 502,  # OpenRouter rechazó lo que enviamos: no es culpa del usuario
    "servidor": 502,
    "registro_no_confiable": 503,
    "limite_llamadas": 429,
    "modelo_no_autorizado": 422,
    "credenciales_ausentes": 503,
}
HTTP_POR_ERROR_IMAGEN = {"imagen_dimensiones_excesivas": 413, "imagen_pixeles_excesivos": 413}
# Una llave reservada por una petición que murió (reinicio del proceso) se puede volver a tomar.
RESERVA_VENCIDA = timedelta(minutes=10)


def config_ia() -> ConfigIA:
    try:
        return ConfigIA.desde_entorno()
    except ErrorConfiguracion as exc:  # el mensaje solo nombra variables, nunca valores
        raise AppError(503, "configuracion_ia_invalida", str(exc)) from exc


@cache
def controles() -> ControlesIA:
    """Tasa, concurrencia y llamadas por cotización (en memoria: un solo proceso, como el laboratorio)."""
    return ControlesIA()


def crear_cliente_http():
    """Punto de sustitución para pruebas. None = el proveedor crea su propio cliente HTTPX."""
    return None


def tiempo_subida_s() -> float:
    """Tiempo máximo para recibir la foto (AI_UPLOAD_TIMEOUT_S, 60 s por defecto)."""
    try:
        return ConfigIA.desde_entorno().timeout_subida_s
    except ErrorConfiguracion:
        return 60.0


def max_imagen_bytes() -> int:
    try:
        megas = float(os.environ.get("AI_MAX_IMAGE_MB", "10"))
    except ValueError:
        megas = 10.0
    return int(max(megas, 0.1) * 1024 * 1024)


class HerramientasCatalogo:
    """BackendTools del agente sobre el catálogo de PostgreSQL (reemplaza a FakeBackendTools)."""

    def __init__(self, db: Session, tipo_servicio: str):
        self._db, self._tipo = db, tipo_servicio

    def buscar_objeto(
        self,
        nombre: str,
        categoria: str | None = None,
        contenido: str | None = None,
        tipo_servicio: str | None = None,
    ) -> ItemCatalogo | None:
        return catalogo.buscar_objeto(self._db, nombre, categoria, contenido, tipo_servicio or self._tipo)

    def enriquecer_objeto(self, objeto: ObjetoInventario, tipo_servicio: str | None = None) -> ObjetoInventario:
        return catalogo.enriquecer_objeto(self._db, objeto, tipo_servicio or self._tipo)


class _RespuestaObtenida:
    """Proveedor que entrega una respuesta ya obtenida.

    La llamada al proveedor real es asíncrona; armar el inventario consulta la BD (síncrona).
    Así el agente corre en un hilo con el mismo código para Mock y OpenRouter.
    """

    simulado: bool

    def __init__(self, respuesta: RespuestaProvider):
        self._respuesta = respuesta
        self.simulado = respuesta.meta.simulado

    def analizar(self, _solicitud: SolicitudAnalisis) -> RespuestaProvider:
        return self._respuesta


# --- analizar ---------------------------------------------------------------------


async def analizar_foto(
    db: Session, cotizacion_id: str, grupo_id: str, datos: bytes, nombre: str, clave: str | None
) -> tuple[dict, bool]:
    """Analiza una foto del grupo. Devuelve (respuesta JSON, si es la repetición de una anterior)."""
    sha = hashlib.sha256(datos).hexdigest()
    firma = _huella("analizar", grupo_id, sha)
    previa = await run_in_threadpool(_reservar, db, cotizacion_id, clave, "analizar", firma)
    if previa is not None:
        return previa, True
    try:
        return await _analizar(db, cotizacion_id, grupo_id, datos, nombre, sha, clave, firma), False
    except Exception:
        await run_in_threadpool(_liberar, db, cotizacion_id, clave)
        raise


async def _analizar(
    db: Session, cotizacion_id: str, grupo_id: str, datos: bytes, nombre: str, sha: str, clave: str | None, firma: str
) -> dict:
    cfg = config_ia()
    proveedor = _proveedor(cfg)
    imagen = await _procesar(datos, cfg)  # 413/422 sin gastar un intento del grupo
    real = not proveedor.simulado
    dentro = False
    if real:
        if not controles().tasa.intentar(cfg.max_solicitudes_por_minuto):
            raise AppError(429, "limite_de_uso", f"Máximo {cfg.max_solicitudes_por_minuto} análisis por minuto")
        if not controles().concurrencia.entrar(cfg.max_concurrentes):
            raise AppError(429, "ocupado", "Hay otros análisis en curso; vuelve a intentarlo en unos segundos")
        dentro = True
    try:
        intento, tipo_servicio = await run_in_threadpool(_abrir_intento, db, cotizacion_id, grupo_id)
        solicitud = SolicitudAnalisis(
            cotizacion_id=cotizacion_id,
            grupo_id=grupo_id,
            intento=intento,
            evidencia_id="ev-" + sha[:12],
            rol="primario",
            imagenes=[ImagenEntrada(nombre=nombre, tipo_mime=imagen.tipo_mime, sha256=sha)],
        )
        try:
            if real:
                respuesta = await proveedor.analizar_async(solicitud, imagen)
            else:
                respuesta = proveedor.analizar(solicitud)
            cuerpo = await run_in_threadpool(_guardar_analisis, db, solicitud, respuesta, tipo_servicio, clave, firma)
        except ErrorProveedor as exc:
            await run_in_threadpool(_cerrar_por_fallo, db, cotizacion_id, grupo_id, exc.consumo, real)
            raise AppError(
                HTTP_POR_ERROR_PROVEEDOR.get(exc.tipo, 502),
                f"proveedor_{exc.tipo}",
                exc.mensaje,
                {"simulado": exc.simulado},
            ) from exc
        except Exception:
            await run_in_threadpool(_cerrar_por_fallo, db, cotizacion_id, grupo_id, None, real)
            raise
        return cuerpo
    finally:
        if dentro:
            controles().concurrencia.salir()


def _proveedor(cfg: ConfigIA):
    if cfg.proveedor == "mock":
        return MockProvider()
    if not cfg.real_habilitado:
        raise AppError(
            503,
            "modo_real_deshabilitado",
            "AI_PROVIDER=openrouter pero las llamadas reales están apagadas (AI_LAB_REAL_ENABLED)",
        )
    if not cfg.api_key_configurada():
        raise AppError(503, "credenciales_ausentes", "Falta OPENROUTER_API_KEY en el entorno del servidor")
    return OpenRouterProvider(
        cfg.modelo_primario,
        cfg,
        controles(),
        request_id="cc-" + uuid.uuid4().hex[:20],
        cliente=crear_cliente_http(),
    )


async def _procesar(datos: bytes, cfg: ConfigIA) -> ImagenProcesada:
    try:
        return await procesar_imagen_async(datos, lado_max=cfg.lado_max_px, calidad=cfg.calidad_jpeg)
    except ErrorImagen as exc:
        raise AppError(HTTP_POR_ERROR_IMAGEN.get(exc.codigo, 422), exc.codigo, exc.mensaje) from exc


def _liberar_vencidos(db: Session, cotizacion_id: str) -> None:
    """Se guarda de inmediato: un error después (409, 422) no debe devolver el grupo a analyzing."""
    if cotizaciones.liberar_analisis_vencidos(db, cotizacion_id):
        db.commit()


def _abrir_intento(db: Session, cotizacion_id: str, grupo_id: str) -> tuple[int, str]:
    _liberar_vencidos(db, cotizacion_id)
    intento = cotizaciones.registrar_intento(db, cotizacion_id, grupo_id)
    tipo_servicio = cotizaciones.cargar(db, cotizacion_id).tipo_servicio.codigo
    db.commit()
    return intento, tipo_servicio


def _guardar_analisis(
    db: Session,
    solicitud: SolicitudAnalisis,
    respuesta: RespuestaProvider,
    tipo_servicio: str,
    clave: str | None,
    firma: str,
) -> dict:
    agente = AgenteAnalisis(_RespuestaObtenida(respuesta), HerramientasCatalogo(db, tipo_servicio))
    resultado = agente.analizar(solicitud)
    guardado = cotizaciones.guardar_analisis(db, resultado.resultado)
    _registrar_consumo(db, solicitud.cotizacion_id, solicitud.grupo_id, resultado.consumo)
    cuerpo = AnalisisFoto(
        **guardado.model_dump(),
        request_id=resultado.meta.request_id,
        simulado=resultado.meta.simulado,
        proveedor=resultado.meta.proveedor,
        modelo=resultado.meta.modelo,
    ).model_dump(mode="json")
    _completar(db, solicitud.cotizacion_id, clave, cuerpo)
    db.commit()
    return cuerpo


def _cerrar_por_fallo(
    db: Session, cotizacion_id: str, grupo_id: str, consumo: ConsumoProveedor | None, real: bool
) -> None:
    """Devuelve la foto al grupo y registra lo que costó la llamada fallida (si se sabe)."""
    db.rollback()
    try:
        cotizaciones.anular_intento_por_fallo(db, cotizacion_id, grupo_id)
    except AppError as exc:
        logger.warning("No se pudo anular el intento de %s/%s: %s", cotizacion_id, grupo_id, exc.codigo)
    _registrar_consumo(db, cotizacion_id, grupo_id, consumo, real=real)
    db.commit()


def _registrar_consumo(
    db: Session, cotizacion_id: str, grupo_id: str, consumo: ConsumoProveedor | None, *, real: bool | None = None
) -> None:
    """Un fallo al registrar el consumo no tumba el análisis: queda en el log."""
    real = (consumo is not None and not consumo.simulado) if real is None else real
    if real:
        try:
            libro = controles().registro.leer_libro(bloquear=False)
        except ErrorRegistro:
            logger.warning("Registro de consumo de IA ilegible: no se copió a la BD (%s)", cotizacion_id)
            return
        for transformacion in transformar_libro(libro):
            evento = transformacion.evento
            if transformacion.estado == "exportable" and evento["cotizacion_id"] == cotizacion_id:
                _registrar_evento(db, EventoConsumoIA.model_validate(evento))
        return
    if consumo is None:
        return
    _registrar_evento(
        db,
        EventoConsumoIA(
            request_id=consumo.request_id,
            cotizacion_id=cotizacion_id,
            proveedor=consumo.proveedor,
            modelo=consumo.modelo,
            tokens_entrada=0,
            tokens_salida=0,
            tokens_razonamiento=0,
            imagenes=0,
            costo_estimado_usd=0,
            latencia_ms=consumo.latencia_ms,
            estado=consumo.estado,
            simulado=True,
            fecha=datetime.now(UTC),
            grupo_id=grupo_id,
            metadatos={"origen": "api_ai", "rol": "primario"},
        ),
    )


def _registrar_evento(db: Session, evento: EventoConsumoIA) -> None:
    try:
        consumo_ia.registrar_consumo_ia(db, evento)
    except AppError as exc:
        logger.warning("Consumo de IA %s no registrado: %s", evento.request_id, exc.codigo)


# --- responder y confirmar -------------------------------------------------------


def responder(db: Session, cotizacion_id: str, respuesta: RespuestaAccion, clave: str | None) -> tuple[dict, bool]:
    """Guarda la respuesta a una pregunta y devuelve el estado (inventario y preguntas pendientes).

    Si la pregunta era qué contiene una caja y la descripción dice un contenido conocido
    ("libros", "trastes"), la caja toma las medidas y el peso de esa caja del catálogo.
    Si no se reconoce, el peso no se inventa: la caja queda para revisión.
    """
    firma = _huella("responder", respuesta.model_dump_json())
    previa = _reservar(db, cotizacion_id, clave, "responder", firma)
    if previa is not None:
        return previa, True
    try:
        accion = cotizaciones.registrar_respuesta(db, cotizacion_id, respuesta)
        if (
            accion.tipo is TipoAccion.CONFIRMAR_CONTENIDO
            and respuesta.metodo is MetodoRespuesta.DESCRIPCION
            and respuesta.descripcion
        ):
            _aplicar_contenido(db, cotizacion_id, accion, respuesta.descripcion)
        cuerpo = cotizaciones.recuperar_estado(db, cotizacion_id).model_dump(mode="json")
        _completar(db, cotizacion_id, clave, cuerpo)
        db.commit()
    except Exception:
        _liberar(db, cotizacion_id, clave)
        raise
    return cuerpo, False


def confirmar(
    db: Session, cotizacion_id: str, confirmacion: ConfirmacionInventario, clave: str | None
) -> tuple[dict, bool]:
    """Confirma el inventario editado y calcula la cotización (o la deja en revisión manual)."""
    firma = _huella("confirmar", confirmacion.model_dump_json())
    previa = _reservar(db, cotizacion_id, clave, "confirmar", firma)
    if previa is not None:
        return previa, True
    try:
        _liberar_vencidos(db, cotizacion_id)
        estado = cotizaciones.confirmar_inventario(db, cotizacion_id, confirmacion.inventario)
        cuerpo = estado.model_dump(mode="json")
        _completar(db, cotizacion_id, clave, cuerpo)
        db.commit()
    except Exception:
        _liberar(db, cotizacion_id, clave)
        raise
    return cuerpo, False


def _aplicar_contenido(db: Session, cotizacion_id: str, accion: AccionRequerida, descripcion: str) -> None:
    estado = cotizaciones.recuperar_estado(db, cotizacion_id)
    grupo = next((g for g in estado.grupos if g.grupo_id == accion.grupo_id), None)
    objetos = [o for o in estado.inventario if o.grupo_id == accion.grupo_id]
    objeto = next((o for o in objetos if o.id == accion.objeto_id), None)
    if grupo is None or grupo.estado is None or objeto is None:
        return

    contenido = catalogo.contenido_de_caja(db, descripcion, estado.tipo_servicio)
    caja = catalogo.caja_con_contenido(db, contenido, _volumen(objeto), estado.tipo_servicio) if contenido else None
    if caja is None:
        nuevo = objeto.model_copy(update={"contenido": descripcion[:200], "requiere_revision": True})
    else:
        cambios: dict = {"catalogo_id": caja.id, "nombre": caja.nombre, "categoria": caja.categoria, "contenido": contenido}
        if objeto.origen_medidas is not OrigenDato.USUARIO:
            cambios |= {"medidas_cm": caja.medidas_cm, "origen_medidas": OrigenDato.CATALOGO}
        if objeto.origen_peso is not OrigenDato.USUARIO:
            cambios |= {"peso_unitario_kg": caja.peso_unitario_kg, "origen_peso": OrigenDato.CATALOGO}
        nuevo = objeto.model_copy(update=cambios)
        nuevo = nuevo.model_copy(
            update={"requiere_revision": nuevo.medidas_cm is None or nuevo.peso_unitario_kg is None}
        )
    cotizaciones.guardar_estado(
        db,
        cotizacion_id,
        grupo.estado,
        [nuevo if o.id == objeto.id else o for o in objetos],
        None,
        grupo_id=accion.grupo_id,
        motivo=grupo.motivo,
    )


def _volumen(objeto: ObjetoInventario) -> float | None:
    if objeto.medidas_cm is None:
        return None
    largo, ancho, alto = objeto.medidas_cm
    return largo * ancho * alto / 1_000_000


# --- Idempotency-Key ---------------------------------------------------------------


def _huella(*partes: str) -> str:
    return hashlib.sha256("\x1f".join(partes).encode()).hexdigest()


def _reservar(db: Session, cotizacion_id: str, clave: str | None, operacion: str, huella: str) -> dict | None:
    """Respuesta de una petición anterior con la misma llave, o None tras reservar la llave (commit).

    409 solicitud_en_curso si otra petición con la llave sigue trabajando.
    """
    cotizacion = cotizaciones.cargar(db, cotizacion_id)  # 404 si no existe, con o sin llave
    if not clave:
        return None
    llave = (cotizacion.id, clave)
    fila = db.get(SolicitudIdempotente, llave, populate_existing=True)
    if fila is None:
        try:
            with db.begin_nested():
                db.add(SolicitudIdempotente(cotizacion_id=cotizacion.id, clave=clave, operacion=operacion, huella=huella))
                db.flush()
            db.commit()
            return None
        except IntegrityError:  # otra petición la reservó a la vez
            fila = db.get(SolicitudIdempotente, llave, populate_existing=True)
    if fila.operacion != operacion or fila.huella != huella:
        raise AppError(
            422,
            "idempotency_key_reutilizada",
            "Esa Idempotency-Key ya se usó con otra petición; genera una nueva para esta acción",
            {"operacion": fila.operacion},
        )
    if fila.respuesta is not None:
        return fila.respuesta
    # Reserva sin respuesta: la otra petición sigue (409) o murió sin terminar (se retoma).
    retomada = db.execute(
        update(SolicitudIdempotente)
        .where(
            SolicitudIdempotente.cotizacion_id == cotizacion.id,
            SolicitudIdempotente.clave == clave,
            SolicitudIdempotente.respuesta.is_(None),
            SolicitudIdempotente.creado_en < func.now() - RESERVA_VENCIDA,
        )
        .values(creado_en=func.now())
    ).rowcount
    db.commit()
    if retomada:
        return None
    raise AppError(
        409,
        "solicitud_en_curso",
        "Esta acción todavía se está procesando; espera unos segundos y vuelve a intentarlo",
    )


def _completar(db: Session, cotizacion_id: str, clave: str | None, respuesta: dict) -> None:
    """Guarda la respuesta en la reserva (el llamador hace commit junto con el resultado)."""
    if not clave:
        return
    cotizacion = cotizaciones.cargar(db, cotizacion_id)
    fila = db.get(SolicitudIdempotente, (cotizacion.id, clave), populate_existing=True)
    if fila is not None:
        fila.respuesta = respuesta


def _liberar(db: Session, cotizacion_id: str, clave: str | None) -> None:
    """La acción falló: se borra la reserva para que el reintento vuelva a ejecutarla."""
    db.rollback()
    if not clave:
        return
    cotizacion = cotizaciones.cargar(db, cotizacion_id)
    db.execute(
        delete(SolicitudIdempotente).where(
            SolicitudIdempotente.cotizacion_id == cotizacion.id,
            SolicitudIdempotente.clave == clave,
            SolicitudIdempotente.respuesta.is_(None),
        )
    )
    db.commit()
