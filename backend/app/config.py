from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuración leída de variables de entorno (ver .env.example en la raíz)."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://cotiza:cotiza_local@localhost:5432/cotiza_carga"
    cors_origins: str = "http://localhost:5173"
    public_base_url: str = "http://localhost:8000"
    # Carpeta database/seeds montada en el contenedor (ver docker-compose.yml)
    seeds_dir: str = "/database/seeds"
    # Token del panel del negocio (encabezado X-Panel-Token). Vacío = panel cerrado.
    panel_token: str = ""

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
