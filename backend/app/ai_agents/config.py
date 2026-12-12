"""Configuración del módulo de IA (AI-004), leída del entorno en cada uso y validada.

Nada de esto vive en archivos versionados ni en el `.env.example` compartido con P2: son variables de entorno de
la sesión local de P1. `OPENROUTER_API_KEY` solo se lee en `openrouter.py` en el momento de llamar; jamás se
copia a objetos de configuración, respuestas, registros ni al navegador.
"""

import os
import re
from dataclasses import dataclass

MODELO_PRIMARIO_DEFECTO = "google/gemini-3.5-flash-lite"  # AJ-001: más rápido y estable en la prueba real
MODELO_REVISION_DEFECTO = "qwen/qwen3.8-flash"
MODELOS_AUTORIZADOS_DEFECTO = (MODELO_PRIMARIO_DEFECTO, MODELO_REVISION_DEFECTO)

# AJ-002: esfuerzo de razonamiento por modelo. «omitir» = no se envía el parámetro `reasoning`.
ESFUERZOS_VALIDOS = ("none", "minimal", "low", "medium", "high", "omitir")
ESFUERZO_GENERAL = "low"
ESFUERZOS_DEFECTO = {"google/gemini-3.5-flash-lite": "minimal"}  # Qwen se queda en «low» (experimental vía entorno)
_PATRON_MODELO = re.compile(r"^[a-z0-9][a-z0-9._-]*/[a-z0-9][a-z0-9._:-]*$")


class ErrorConfiguracion(RuntimeError):
    """Configuración inválida o insegura. El mensaje nunca incluye valores secretos."""


def _num(nombre: str, defecto: float, minimo: float, maximo: float, entero: bool = True) -> float:
    bruto = os.environ.get(nombre)
    if bruto is None or bruto.strip() == "":
        return int(defecto) if entero else defecto
    try:
        valor = int(bruto) if entero else float(bruto)
    except ValueError as exc:
        raise ErrorConfiguracion(f"{nombre} debe ser un número{' entero' if entero else ''}.") from exc
    if not minimo <= valor <= maximo:
        raise ErrorConfiguracion(f"{nombre} debe estar entre {minimo:g} y {maximo:g}.")
    return valor


def _bool(nombre: str) -> bool:
    return os.environ.get(nombre, "false").strip().lower() == "true"


def _modelo(nombre: str, defecto: str) -> str:
    valor = os.environ.get(nombre, "").strip() or defecto
    if not _PATRON_MODELO.match(valor):
        raise ErrorConfiguracion(f"{nombre} no es un identificador de modelo válido (formato «proveedor/modelo»).")
    return valor


@dataclass(frozen=True)
class ConfigIA:
    proveedor: str  # "mock" | "openrouter": proveedor preseleccionado en el laboratorio
    real_habilitado: bool
    modelo_primario: str
    modelo_revision: str
    modelos_autorizados: tuple[str, ...]
    esfuerzos_razonamiento: tuple[tuple[str, str], ...]  # (modelo, esfuerzo) solo los que difieren del general
    app_titulo: str
    app_url: str  # opcional: cabecera HTTP-Referer de atribución (vacía = no se envía)
    cascada_habilitada: bool  # reservado: AI-004 NO implementa el escalamiento automático
    lado_max_px: int
    calidad_jpeg: int
    max_tokens_salida: int
    timeout_solicitud_s: float
    timeout_subida_s: float
    max_reintentos: int
    max_llamadas_por_cotizacion: int
    max_concurrentes: int
    max_solicitudes_por_minuto: int

    @classmethod
    def desde_entorno(cls) -> "ConfigIA":
        proveedor = os.environ.get("AI_PROVIDER", "mock").strip().lower() or "mock"
        if proveedor not in ("mock", "openrouter"):
            raise ErrorConfiguracion("AI_PROVIDER debe ser «mock» u «openrouter».")
        bruto = os.environ.get("AI_ALLOWED_MODELS", "").strip()
        autorizados = tuple(dict.fromkeys(m.strip() for m in bruto.split(",") if m.strip())) \
            if bruto else MODELOS_AUTORIZADOS_DEFECTO
        for m in autorizados:
            if not _PATRON_MODELO.match(m):
                raise ErrorConfiguracion("AI_ALLOWED_MODELS contiene un identificador de modelo inválido.")
        primario = _modelo("AI_PRIMARY_MODEL", MODELO_PRIMARIO_DEFECTO)
        revision = _modelo("AI_REVIEW_MODEL", MODELO_REVISION_DEFECTO)
        for nombre, m in (("AI_PRIMARY_MODEL", primario), ("AI_REVIEW_MODEL", revision)):
            if m not in autorizados:
                raise ErrorConfiguracion(f"{nombre} debe estar incluido en AI_ALLOWED_MODELS.")
        esfuerzos = dict(ESFUERZOS_DEFECTO)
        for par in os.environ.get("AI_REASONING_EFFORTS", "").split(","):
            if not par.strip():
                continue
            modelo_p, sep, esfuerzo = par.strip().partition("=")
            if not sep or not _PATRON_MODELO.match(modelo_p.strip()) or esfuerzo.strip().lower() not in ESFUERZOS_VALIDOS:
                raise ErrorConfiguracion(
                    "AI_REASONING_EFFORTS debe ser «modelo=esfuerzo,…» con esfuerzo en " + "/".join(ESFUERZOS_VALIDOS) + ".")
            esfuerzos[modelo_p.strip()] = esfuerzo.strip().lower()
        titulo = os.environ.get("AI_APP_TITLE", "").strip() or "Cotiza Carga AI Lab"
        url = os.environ.get("AI_APP_URL", "").strip()
        if len(titulo) > 80 or not titulo.isprintable() or (url and not re.match(r"^https://[^\s]{4,200}$", url)):
            raise ErrorConfiguracion("AI_APP_TITLE (≤80 caracteres) o AI_APP_URL (https://…) no son válidos.")
        return cls(
            proveedor=proveedor,
            real_habilitado=_bool("AI_LAB_REAL_ENABLED"),
            modelo_primario=primario,
            modelo_revision=revision,
            modelos_autorizados=autorizados,
            esfuerzos_razonamiento=tuple(sorted(esfuerzos.items())),
            app_titulo=titulo,
            app_url=url,
            cascada_habilitada=_bool("AI_CASCADE_ENABLED"),
            lado_max_px=int(_num("AI_IMAGE_MAX_SIDE", 1600, 256, 4096)),
            calidad_jpeg=int(_num("AI_IMAGE_JPEG_QUALITY", 85, 50, 95)),
            max_tokens_salida=int(_num("AI_MAX_OUTPUT_TOKENS", 4000, 200, 16000)),
            timeout_solicitud_s=_num("AI_REQUEST_TIMEOUT_S", 60, 5, 180, entero=False),
            timeout_subida_s=_num("AI_UPLOAD_TIMEOUT_S", 60, 5, 300, entero=False),
            max_reintentos=int(_num("AI_MAX_RETRIES", 1, 0, 1)),
            max_llamadas_por_cotizacion=int(_num("AI_MAX_CALLS_PER_QUOTE", 6, 1, 50)),
            max_concurrentes=int(_num("AI_MAX_CONCURRENT_REQUESTS", 2, 1, 10)),
            max_solicitudes_por_minuto=int(_num("AI_MAX_REQUESTS_PER_MINUTE", 6, 1, 120)),
        )

    def api_key_configurada(self) -> bool:
        """Solo informa SI hay clave (booleano). El valor nunca sale de `openrouter.py`."""
        return bool(os.environ.get("OPENROUTER_API_KEY", "").strip())

    def modelo_autorizado(self, modelo: str) -> bool:
        return modelo in self.modelos_autorizados

    def esfuerzo_razonamiento(self, modelo: str) -> str | None:
        """Esfuerzo a enviar para ese modelo, o None si se debe omitir el parámetro `reasoning`."""
        esfuerzo = dict(self.esfuerzos_razonamiento).get(modelo, ESFUERZO_GENERAL)
        return None if esfuerzo == "omitir" else esfuerzo
