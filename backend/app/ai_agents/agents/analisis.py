"""Agente mínimo de AI-002: solicitud → proveedor → validación → inventario estructurado.

NO implementa todavía consolidación entre tomas, evidencia, estimación de peso ni orquestación de estados
(AI-006…AI-009). Solo convierte las detecciones de UNA toma en líneas de inventario y registra qué falta.
"""

from app.ai_agents.providers.base import VisionProvider
from app.ai_agents.schemas.analisis import RespuestaAgente, SolicitudAnalisis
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
    def __init__(self, proveedor: VisionProvider, herramientas: BackendTools):
        self._proveedor = proveedor
        self._herramientas = herramientas

    def analizar(self, solicitud: SolicitudAnalisis) -> RespuestaAgente:
        """Lanza ErrorProveedor si el proveedor falla; el llamador decide cómo responder."""
        respuesta = self._proveedor.analizar(solicitud)

        objetos: list[ObjetoInventario] = []
        acciones: list[AccionRequerida] = []
        for deteccion in respuesta.detecciones:
            linea = ObjetoInventario(
                id=f"obj-{len(objetos) + 1:03d}",
                grupo_id=solicitud.grupo_id,
                nombre=deteccion.nombre,
                categoria=deteccion.categoria,
                cantidad=deteccion.cantidad,
                contenido=deteccion.contenido,
            )
            linea = self._herramientas.enriquecer_objeto(linea)
            if deteccion.cerrada and linea.contenido is None:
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
        return RespuestaAgente(resultado=resultado, meta=respuesta.meta, consumo=respuesta.consumo)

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
