"""PDF de la cotización (CT-005): HTML con Jinja2 → PDF con WeasyPrint.

Sin BD: recibe los datos ya armados (ver app.services.casos.generar_pdf).

Seguridad: nombres y contenidos del inventario los escribe el usuario o la IA, así que
la plantilla escapa todo (autoescape) y el PDF no descarga nada de fuera (ni imágenes,
ni hojas de estilo, ni file://): así un texto con <img src="http://..."> no hace que el
servidor pida URLs internas.
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from weasyprint import HTML

from app.schemas.contrato import ResultadoCotizacion, Traslado

PLANTILLAS = Path(__file__).resolve().parent.parent / "templates"

ORIGENES = {
    "catalogo": "Catálogo",
    "estimacion_ia": "Estimado por IA",
    "usuario": "Usuario",
    "desconocido": "Desconocido",
}
# AI-010.B: el aviso depende de quién fijó el precio. Nunca se presenta como definitivo uno que el sistema no identifica como tal.
AVISO = (
    "Estimación preliminar basada en la información proporcionada y las referencias del catálogo. "
    "El precio final está sujeto a confirmación del servicio."
)
AVISO_PRECIO_MANUAL = "Precio definido por el negocio después de revisar la solicitud."


@dataclass(frozen=True)
class DatosPDF:
    folio: str
    caso_id: str
    emitido_en: datetime
    seguimiento_url: str
    tipo_servicio: str
    traslado: Traslado
    resultado: ResultadoCotizacion
    precio_manual: bool = False  # lo fijó el negocio en la revisión manual, no las reglas


def construir_html(datos: DatosPDF) -> str:
    return _entorno().get_template("cotizacion.html").render(
        d=datos, origenes=ORIGENES, aviso=AVISO_PRECIO_MANUAL if datos.precio_manual else AVISO
    )


def html_a_pdf(html: str) -> bytes:
    return HTML(string=html, url_fetcher=_sin_recursos_externos).write_pdf()


def generar(datos: DatosPDF) -> bytes:
    return html_a_pdf(construir_html(datos))


# --- Internos ---------------------------------------------------------------------


def _entorno() -> Environment:
    entorno = Environment(
        loader=FileSystemLoader(PLANTILLAS),
        autoescape=select_autoescape(["html"]),
        trim_blocks=True,
        lstrip_blocks=True,
    )
    entorno.filters["numero"] = _numero
    entorno.filters["dinero"] = _dinero
    return entorno


def _sin_recursos_externos(url: str, *args, **kwargs):
    raise ValueError(f"El PDF no carga recursos externos ({url[:40]})")


def _numero(valor, decimales: int = 2) -> str:
    if valor is None:
        return "—"
    texto = f"{float(valor):,.{decimales}f}"
    return texto.rstrip("0").rstrip(".") if "." in texto else texto


def _dinero(valor: Decimal | float) -> str:
    return f"${float(valor):,.2f}"
