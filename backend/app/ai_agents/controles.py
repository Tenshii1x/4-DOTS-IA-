"""Controles técnicos de la capa de IA (AI-004): concurrencia, tasa y llamadas por cotización.

Todo es en memoria y de un solo proceso (laboratorio). NO se usa la dirección IP del cliente ni cabeceras
`X-Forwarded-*`: detrás de un túnel todas las peticiones llegan del mismo origen y esas cabeceras las puede
falsificar cualquiera. Los límites son globales al laboratorio.
"""

import asyncio
import time
from collections import deque

from app.ai_agents.consumo import ErrorRegistro, RegistroUso, ReservaUso
from app.ai_agents.providers.base import ErrorProveedor


class VentanaDeslizante:
    """Máximo N eventos por ventana de tiempo."""

    def __init__(self, ventana_s: float = 60.0, reloj=time.monotonic):
        self._ventana, self._reloj, self._marcas = ventana_s, reloj, deque()

    def intentar(self, maximo: int) -> bool:
        ahora = self._reloj()
        while self._marcas and ahora - self._marcas[0] > self._ventana:
            self._marcas.popleft()
        if len(self._marcas) >= maximo:
            return False
        self._marcas.append(ahora)
        return True

    def reiniciar(self) -> None:
        self._marcas.clear()


class LimiteConcurrencia:
    """Análisis reales simultáneos. No espera en cola: rechaza (el bucle de eventos nunca se acumula)."""

    def __init__(self):
        self.en_curso = 0

    def entrar(self, maximo: int) -> bool:
        if self.en_curso >= maximo:
            return False
        self.en_curso += 1
        return True

    def salir(self) -> None:
        self.en_curso = max(0, self.en_curso - 1)


class ContadorLlamadas:
    """Llamadas reales por cotización (cada intento, incluido el reintento, es una llamada).

    La comprobación del límite y la RESERVA DURABLE ocurren juntas bajo un cerrojo asyncio: solicitudes simultáneas no
    pueden exceder el máximo. El contador de memoria se siembra desde el libro (reservas únicas + líneas heredadas), así
    que sobrevive a reinicios; las reservas pendientes cuentan.
    """

    def __init__(self, registro: RegistroUso):
        self._registro, self._conteo, self._cerrojo = registro, {}, asyncio.Lock()

    @staticmethod
    def _no_fiable() -> ErrorProveedor:
        return ErrorProveedor(
            "registro_no_confiable",
            "No se puede garantizar el registro del consumo: no se realizó la llamada al proveedor (o no se hacen más).",
            simulado=False,
        )

    async def reservar(self, reserva: ReservaUso, maximo: int) -> None:
        async with self._cerrojo:
            if not self._registro.confiable:
                raise self._no_fiable()
            cot = reserva.cotizacion_id
            # En CADA reserva se valida el libro completo (no solo esta cotización) antes de contar: una inconsistencia en
            # cualquier parte bloquea. El conteo es el mayor entre el del disco y el de memoria (una reserva cuya
            # escritura se canceló pudo no llegar al disco, y sigue contando).
            try:
                libro = await asyncio.to_thread(self._registro.leer_libro)
            except ErrorRegistro:
                raise self._no_fiable() from None
            self._conteo[cot] = max(self._conteo.get(cot, 0), libro.llamadas(cot))
            if self._conteo[cot] >= maximo:
                raise ErrorProveedor(
                    "limite_llamadas",
                    f"La cotización alcanzó el máximo de {maximo} llamadas reales al proveedor (cuentan los reintentos).",
                    simulado=False,
                )
            try:
                await self._registro.reservar(reserva, libro)
            except ErrorRegistro:
                raise self._no_fiable() from None
            except asyncio.CancelledError:
                self._conteo[cot] += 1  # la línea pudo escribirse: se cuenta (conservador); NO se envía nada
                raise
            self._conteo[cot] += 1

    def reiniciar(self) -> None:
        self._conteo.clear()


class ControlesIA:
    def __init__(self, registro: RegistroUso | None = None):
        self.registro = registro or RegistroUso()
        self.tasa = VentanaDeslizante(60.0)
        self.concurrencia = LimiteConcurrencia()
        self.llamadas = ContadorLlamadas(self.registro)

    def reiniciar(self) -> None:
        self.tasa.reiniciar()
        self.concurrencia.en_curso = 0
        self.llamadas.reiniciar()
        self.registro._confiable = True  # solo para pruebas: en servicio, el bloqueo dura hasta reiniciar el proceso
