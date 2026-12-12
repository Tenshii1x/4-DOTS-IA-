"""MockProvider determinista: sin red, sin credenciales, consumo real igual a cero.

Todo lo que produce está marcado `simulado=True`. Escenarios disponibles:
`sala_cajas` (éxito, por defecto), los escenarios de reconocimiento de AI-006 (`reco_*`: inventarios FICTICIOS para probar las
reglas locales; NO miden la precisión de ningún modelo) y errores controlados `error_conexion`, `error_autenticacion`,
`error_cuota`, `respuesta_invalida`. AI-007 añade escenarios de CALIDAD de evidencia (`foto_borrosa`, `foto_oscura`, `sin_objetos`) y de
SEGUNDA fotografía (`sala_cajas_toma2`, `sala_cajas_toma2_contenido`, `solo_lampara`, `sala_distinta`): todos FICTICIOS, sin relación con una imagen real.
"""

import hashlib
from decimal import Decimal

from app.ai_agents.schemas.contrato import Calidad
from app.ai_agents.providers.base import ErrorProveedor, validar_respuesta
from app.ai_agents.schemas.analisis import (
    ConsumoProveedor,
    Deteccion,
    MetaEjecucion,
    RespuestaProvider,
    SolicitudAnalisis,
)

ESCENARIO_POR_DEFECTO = "sala_cajas"

_DETECCIONES_SALA_CAJAS = (
    Deteccion(nombre="Sofá de tres plazas", categoria="sala", cantidad=1),
    Deteccion(nombre="Mesa de comedor", categoria="comedor", cantidad=1),
    Deteccion(nombre="Televisor", categoria="sala", cantidad=1),
    Deteccion(nombre="Caja cerrada", categoria="cajas", cantidad=5, cerrada=True),
)

# AI-006: respuestas simuladas que reproducen errores típicos de un modelo, para ejercitar las reglas locales.
_RECO = {
    "reco_variantes": (
        Deteccion(nombre="Sofá en L", categoria="sala", cantidad=1),
        Deteccion(nombre="Sofá de tres plazas", categoria="sala", cantidad=3),  # error típico: cuenta las plazas
        Deteccion(nombre="Mesa de centro", categoria="sala", cantidad=1),
        Deteccion(nombre="Lámpara", categoria="sala", cantidad=1),  # variante no distinguible
        Deteccion(nombre="Planta", categoria="otros", cantidad=2),
    ),
    "reco_oficina": (
        Deteccion(nombre="Escritorio", categoria="recamara", cantidad=1),
        Deteccion(nombre="Silla de oficina", categoria="recamara", cantidad=1),
        Deteccion(nombre="Torre de computadora", categoria="otros", cantidad=1, cerrada=True),  # el modelo se equivoca
        Deteccion(nombre="Monitor", categoria="otros", cantidad=2),
        Deteccion(nombre="Lámpara de mesa", categoria="otros", cantidad=1),
        Deteccion(nombre="Puerta de entrada", categoria="otros", cantidad=1),  # instalación fija explícita
        Deteccion(nombre="Reflejo del monitor", categoria="otros", cantidad=1),
    ),
    "reco_cajas": (
        Deteccion(nombre="Caja mediana", categoria="cajas", cantidad=6, cerrada=True),
        Deteccion(nombre="Libros dentro de la caja", categoria="otros", cantidad=1),  # contenido de caja explícito
        Deteccion(nombre="Libros", categoria="otros", cantidad=2),  # ambiguo: se conserva y se marca
        Deteccion(nombre="Maleta", categoria="otros", cantidad=1),
        Deteccion(nombre="Cómoda", categoria="recamara", cantidad=1),
        Deteccion(nombre="Cajones de la cómoda", categoria="recamara", cantidad=4),  # partes del mueble, explícito
    ),
}

# AI-007: calidad de evidencia y segunda toma. Pensados para encadenarse tras `sala_cajas` (1.ª toma).
_TOMAS = {
    # Reencuadre de la sala: el sofá y el televisor coinciden; la mesa NO sale; las cajas pasan de 5 a 6; aparece una lámpara nueva.
    "sala_cajas_toma2": (
        Deteccion(nombre="Sofá de tres plazas", categoria="sala", cantidad=1),
        Deteccion(nombre="Televisor", categoria="sala", cantidad=1),
        Deteccion(nombre="Caja cerrada", categoria="cajas", cantidad=6, cerrada=True),
        Deteccion(nombre="Lámpara de pie", categoria="sala", cantidad=1),
    ),
    # Escenario de §6.3: las mismas cajas, ahora con contenido visible (2 con ropa, 2 con libros, 1 con utensilios): 5 cajas, NO 5 + 5.
    "sala_cajas_toma2_contenido": (
        Deteccion(nombre="Sofá de tres plazas", categoria="sala", cantidad=1),
        Deteccion(nombre="Caja mediana con ropa", categoria="cajas", cantidad=2, contenido="ropa"),
        Deteccion(nombre="Caja mediana con libros", categoria="cajas", cantidad=2, contenido="libros"),
        Deteccion(nombre="Caja mediana con utensilios de cocina", categoria="cajas", cantidad=1, contenido="utensilios de cocina"),
    ),
    # Solo un objeto nuevo y nada que coincida con la 1.ª toma.
    "solo_lampara": (Deteccion(nombre="Lámpara de pie", categoria="sala", cantidad=1),),
    # «Sofá» sin variante: posible duplicado de «Sofá de tres plazas» de la 1.ª toma.
    "sala_distinta": (Deteccion(nombre="Sofá", categoria="sala", cantidad=1), Deteccion(nombre="Mesa de centro", categoria="sala", cantidad=1)),
    # Foto oscura que aun así deja ver un objeto (se conserva, pero hay que repetir).
    "foto_oscura": (Deteccion(nombre="Sofá", categoria="sala", cantidad=1),),
}
_CALIDAD = {
    "foto_borrosa": (Calidad.REPETIR, "La fotografía está borrosa: no se distinguen los objetos."),
    "foto_oscura": (Calidad.REPETIR, "La fotografía está muy oscura."),
}
_SIN_DETECCIONES = ("foto_borrosa", "sin_objetos")  # foto nítida pero vacía (`sin_objetos`) o ilegible (`foto_borrosa`)

_ERRORES = {
    "error_conexion": ("conexion", "No se pudo conectar con el proveedor (simulado)."),
    "error_autenticacion": ("autenticacion", "El proveedor rechazó la autenticación (simulado)."),
    "error_cuota": ("cuota", "Se alcanzó el límite de uso del proveedor (simulado)."),
}

ESCENARIOS = (ESCENARIO_POR_DEFECTO, *_RECO, *_TOMAS, *_CALIDAD, "sin_objetos", *_ERRORES, "respuesta_invalida")


class MockProvider:
    nombre = "mock"
    modelo = "mock-v1"
    simulado = True

    def analizar(self, solicitud: SolicitudAnalisis) -> RespuestaProvider:
        escenario = solicitud.escenario or ESCENARIO_POR_DEFECTO
        if escenario not in ESCENARIOS:
            raise ErrorProveedor(
                "escenario_desconocido", f"Escenario Mock desconocido: {escenario!r}. Válidos: {', '.join(ESCENARIOS)}."
            )
        request_id = self._request_id(solicitud, escenario)

        if escenario in _ERRORES:
            tipo, mensaje = _ERRORES[escenario]
            raise ErrorProveedor(tipo, mensaje, self._consumo(request_id, f"error_{tipo}"))

        meta = MetaEjecucion(
            simulado=True, proveedor=self.nombre, modelo=self.modelo, escenario=escenario, request_id=request_id
        )
        consumo = self._consumo(request_id, "ok")
        if escenario == "respuesta_invalida":
            # Emula un modelo que devuelve algo fuera del esquema (cantidad 0): debe fallar la validación.
            return validar_respuesta(
                {
                    "detecciones": [{"nombre": "Sofá", "cantidad": 0}],
                    "consumo": consumo.model_dump(),
                    "meta": meta.model_dump(),
                },
                self._consumo(request_id, "error_respuesta_invalida"),
            )
        if escenario in _SIN_DETECCIONES:
            base: tuple = ()
        else:
            base = _TOMAS.get(escenario) or _RECO.get(escenario, _DETECCIONES_SALA_CAJAS)
        calidad, motivo = _CALIDAD.get(escenario, (Calidad.OK, ""))
        return RespuestaProvider(detecciones=[d.model_copy() for d in base], calidad=calidad, motivo=motivo, consumo=consumo, meta=meta)

    def _consumo(self, request_id: str, estado: str) -> ConsumoProveedor:
        return ConsumoProveedor(
            request_id=request_id,
            proveedor=self.nombre,
            modelo=self.modelo,
            tokens_entrada=0,
            tokens_salida=0,
            tokens_razonamiento=0,
            imagenes=0,
            costo_estimado_usd=Decimal(0),
            latencia_ms=0,
            estado=estado,
            simulado=True,
        )

    @staticmethod
    def _request_id(solicitud: SolicitudAnalisis, escenario: str) -> str:
        base = f"{solicitud.cotizacion_id}|{solicitud.grupo_id}|{solicitud.intento}|{escenario}"
        return "mock-" + hashlib.sha256(base.encode()).hexdigest()[:12]
