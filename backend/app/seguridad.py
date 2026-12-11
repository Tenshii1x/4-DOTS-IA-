"""Acceso a las rutas del panel del negocio.

MVP sin login: el panel manda el token compartido PANEL_TOKEN en el encabezado
X-Panel-Token. Si PANEL_TOKEN no está definido, el panel queda cerrado (503):
nunca abierto por defecto.
"""

import secrets

from fastapi import Depends, Header

from app.config import Settings, get_settings
from app.errors import AppError


def exigir_token_panel(
    x_panel_token: str | None = Header(default=None, description="Token del panel (PANEL_TOKEN)."),
    settings: Settings = Depends(get_settings),
) -> None:
    if not settings.panel_token:
        raise AppError(
            503, "panel_no_configurado", "El panel está cerrado: define PANEL_TOKEN en el .env del backend"
        )
    if not x_panel_token or not secrets.compare_digest(
        x_panel_token.encode(), settings.panel_token.encode()
    ):
        raise AppError(401, "no_autorizado", "Falta el token del panel o no es válido")
