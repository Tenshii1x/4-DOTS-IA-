"""Agente mínimo de AI-002: solicitud → proveedor → validación → inventario estructurado.

AI-006 añade las reglas locales de reconocimiento y conteo (`reconocimiento.py`): descarta lo que no es un objeto
transportable propio (con motivo visible) y registra dudas tipificadas. NO implementa todavía consolidación entre tomas,
evidencia, estimación de peso ni orquestación de estados (AI-007…AI-009): solo convierte las detecciones de UNA toma en líneas
de inventario y registra qué falta.
"""

from typing import Any

from app.ai_agents.clasificacion import pregunta_contenido_procede
from app.ai_agents import enriquecimiento, reconocimiento
from app.ai_agents.imagenes import ImagenProcesada
from app.ai_agents.schemas.analisis import RespuestaAgente, RespuestaProvider, SolicitudAnalisis
from app.ai_agents.schemas.contrato import (
    AccionRequerida,
    Estado,
    MetodoRespuesta,
    ObjetoInventario,
    ResultadoAnalisis,
    TipoAccion,
)
from app.ai_agents.tools.base import BackendTools


class AgenteAnalisis:
    def __init__(self, proveedor: Any, herramientas: BackendTools):
        self._proveedor = proveedor
        self._herramientas = herramientas

    def analizar(self, solicitud: SolicitudAnalisis) -> RespuestaAgente:
        """Lanza ErrorProveedor si el proveedor falla; el llamador decide cómo responder."""
        return self._construir(solicitud, self._proveedor.analizar(solicitud))

    async def analizar_async(self, solicitud: SolicitudAnalisis, imagen: ImagenProcesada) -> RespuestaAgente:
        """Proveedor real: await de su corrutina (los endpoints nunca bloquean el bucle de eventos)."""
        return self._construir(solicitud, await self._proveedor.analizar_async(solicitud, imagen))

    def _construir(self, solicitud: SolicitudAnalisis, respuesta: RespuestaProvider) -> RespuestaAgente:
        objetos: list[ObjetoInventario] = []
        acciones: list[AccionRequerida] = []
        reco = reconocimiento.procesar(respuesta.detecciones)
        lineas = [
            ObjetoInventario(id=f"obj-{n:03d}", grupo_id=solicitud.grupo_id, nombre=d.nombre, categoria=d.categoria, cantidad=d.cantidad,
                             contenido=d.contenido)
            for n, d in enumerate(reco.detecciones, start=1)
        ]
        # AI-008: el catálogo se consulta DESPUÉS de la llamada de IA y en un solo lote (una sesión de P2, sin transacción abierta
        # durante el proveedor). Si el catálogo falla, los datos quedan desconocidos y a revisión: no se usa otro catálogo.
        lineas, coincidencias, catalogo_ok = enriquecimiento.enriquecer_lote(lineas, self._herramientas)
        for deteccion, linea in zip(reco.detecciones, lineas):
            # AJ-003: la pregunta de contenido solo procede para cajas de mudanza, decida lo que decida el modelo.
            # Un archivador, una torre de PC o una maleta marcados como «cerrados» NO generan `confirmar_contenido`.
            if deteccion.cerrada and linea.contenido is None and pregunta_contenido_procede(deteccion.nombre, deteccion.categoria):
                # No se inventa el contenido de una caja cerrada: se pregunta.
                linea = linea.model_copy(update={"requiere_revision": True})
                acciones.append(self._accion_contenido(solicitud, linea, len(acciones) + 1))
            objetos.append(linea)

        bloqueada = any(a.bloquea_cotizacion for a in acciones)
        resultado = ResultadoAnalisis(
            cotizacion_id=solicitud.cotizacion_id,
            grupo_id=solicitud.grupo_id,
            intento=solicitud.intento,
            estado=Estado.AWAITING_INFORMATION if bloqueada else Estado.AWAITING_CONFIRMATION,
            calidad=respuesta.calidad,
            motivo=respuesta.motivo,
            objetos=objetos,
            acciones_requeridas=acciones,
        )
        # Las dudas del modelo (ya en `respuesta.incertidumbres`) se conservan tal cual; se añaden las de las reglas locales.
        locales = [f"{d.objeto}: {d.texto}" for d in reco.incertidumbres if d.origen == "regla_local" and d.tipo != "contenido"]
        return RespuestaAgente(resultado=resultado, meta=respuesta.meta, consumo=respuesta.consumo,
                               incertidumbres=[*respuesta.incertidumbres, *locales][:40],
                               coincidencias=coincidencias, catalogo_fuente=getattr(self._herramientas, "ORIGEN", "desconocido"),
                               catalogo_disponible=catalogo_ok,
                               incertidumbres_detalle=reco.incertidumbres[:100], descartados=reco.descartes)

    @staticmethod
    def _accion_contenido(solicitud: SolicitudAnalisis, linea: ObjetoInventario, n: int) -> AccionRequerida:
        metodos = [MetodoRespuesta.DESCRIPCION, MetodoRespuesta.FOTOGRAFIA, MetodoRespuesta.PESO_MANUAL,
                   MetodoRespuesta.DESCONOCIDO]
        if solicitud.intento >= 2:  # límite de 2 tomas por grupo: ya no se ofrece otra fotografía
            metodos.remove(MetodoRespuesta.FOTOGRAFIA)
        return AccionRequerida(
            id=f"act-{n:03d}",
            objeto_id=linea.id,
            grupo_id=solicitud.grupo_id,
            tipo=TipoAccion.CONFIRMAR_CONTENIDO,
            pregunta=f"¿Qué contienen las {linea.cantidad} cajas cerradas?" if linea.cantidad > 1
            else "¿Qué contiene la caja cerrada?",
            metodos_permitidos=metodos,
            bloquea_cotizacion=True,
        )
