"""Punto único de importación de los esquemas compartidos (CT-002).

Usa `app.schemas.contrato` de P2 cuando esté disponible (integrado en `develop`) y, mientras tanto, la
réplica provisional `_provisional.py`. El resto del módulo importa SIEMPRE desde aquí.
`FUENTE_CONTRATO` indica cuál se está usando.
"""

try:  # pragma: no cover - depende de que P2 esté integrado
    from app.schemas.contrato import (  # type: ignore[import-not-found]
        AccionRequerida,
        Calidad,
        Dinero,
        Estado,
        MedidasCm,
        MetodoRespuesta,
        ObjetoInventario,
        OrigenDato,
        PesoRango,
        RespuestaAccion,
        ResultadoAnalisis,
        TipoAccion,
    )

    FUENTE_CONTRATO = "p2"
except ImportError:
    from app.ai_agents.schemas._provisional import (
        AccionRequerida,
        Calidad,
        Dinero,
        Estado,
        MedidasCm,
        MetodoRespuesta,
        ObjetoInventario,
        OrigenDato,
        PesoRango,
        RespuestaAccion,
        ResultadoAnalisis,
        TipoAccion,
    )

    FUENTE_CONTRATO = "provisional"

__all__ = [
    "AccionRequerida",
    "Calidad",
    "Dinero",
    "Estado",
    "FUENTE_CONTRATO",
    "MedidasCm",
    "MetodoRespuesta",
    "ObjetoInventario",
    "OrigenDato",
    "PesoRango",
    "RespuestaAccion",
    "ResultadoAnalisis",
    "TipoAccion",
]
