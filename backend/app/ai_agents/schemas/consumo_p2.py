"""Esquema de referencia de CT-006 (`EventoConsumoIA`) para validar eventos ANTES de declararlos exportables (COR-007).

Fuente definitiva: `app.schemas.contrato.EventoConsumoIA` de P2 cuando esté integrado (se importa y se usa tal cual: mismos
tipos, rangos, longitudes, patrones y validadores). Mientras se trabaja en ramas separadas se usa la RÉPLICA de abajo,
copiada literalmente de `origin/feature/backend` @ `664b6a2` (`backend/app/schemas/contrato.py`: tipos base, metadatos de
CT-006 y `EventoConsumoIA`). Una prueba la contrasta con el contrato remoto exacto (`git show 664b6a2:…`) cuando el
repositorio lo tiene disponible; si P2 cambia el contrato, esa huella obliga a revisar la réplica.
`FUENTE_CT006` indica cuál se está usando. Este módulo no importa SQLAlchemy ni nada de P2 salvo ese intento de importación.
"""

try:  # pragma: no cover - depende de que P2 esté integrado
    from app.schemas.contrato import EventoConsumoIA  # type: ignore[import-not-found]

    FUENTE_CT006 = "p2"
except ImportError:
    from datetime import datetime
    from decimal import Decimal
    from typing import Annotated

    from pydantic import BaseModel, ConfigDict, Field, PlainSerializer, StringConstraints, model_validator

    FUENTE_CT006 = "replica@664b6a2"

    Dinero = Annotated[Decimal, PlainSerializer(float, return_type=float, when_used="json")]
    Codigo = Annotated[str, Field(pattern=r"^[a-z_]+$")]
    ENTERO_MAX = 2_147_483_647  # INTEGER de PostgreSQL

    class ContratoModel(BaseModel):
        model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    NUMERO_METADATO_MAX = 10**15
    ClaveMetadato = Annotated[str, StringConstraints(min_length=1, max_length=60, pattern=r"^[a-z0-9_]+$")]
    ValorMetadato = (
        Annotated[str, StringConstraints(max_length=300)]
        | Annotated[int, Field(ge=-NUMERO_METADATO_MAX, le=NUMERO_METADATO_MAX)]
        | Annotated[float, Field(ge=-NUMERO_METADATO_MAX, le=NUMERO_METADATO_MAX, allow_inf_nan=False)]
        | bool
        | None
    )

    class EventoConsumoIA(ContratoModel):  # type: ignore[no-redef]
        request_id: str = Field(min_length=1, max_length=100)
        cotizacion_id: str | None = Field(default=None, max_length=40)
        empresa_id: str = Field(default="demo", max_length=40)
        proveedor: str = Field(min_length=1, max_length=60)
        modelo: str = Field(min_length=1, max_length=120)
        tokens_entrada: int | None = Field(default=None, ge=0, le=ENTERO_MAX)
        tokens_salida: int | None = Field(default=None, ge=0, le=ENTERO_MAX)
        tokens_razonamiento: int | None = Field(default=None, ge=0, le=ENTERO_MAX)
        imagenes: int = Field(default=0, ge=0, le=10_000)
        costo_estimado_usd: Dinero | None = Field(default=None, ge=0, le=999_999)
        costo_reportado_usd: Dinero | None = Field(default=None, ge=0, le=999_999)
        version_tarifa: str | None = Field(default=None, max_length=60)
        latencia_ms: int | None = Field(default=None, ge=0, le=ENTERO_MAX)
        estado: Codigo = Field(default="ok", max_length=40)
        simulado: bool = False
        fecha: datetime
        grupo_id: str | None = Field(default=None, min_length=1, max_length=60)
        metadatos: dict[ClaveMetadato, ValorMetadato] | None = Field(default=None, max_length=30)

        @model_validator(mode="after")
        def _sin_caracter_nulo(self) -> "EventoConsumoIA":
            textos = [v for v in self.__dict__.values() if isinstance(v, str)]
            textos += [v for v in (self.metadatos or {}).values() if isinstance(v, str)]
            if any("\x00" in texto for texto in textos):
                raise ValueError("los textos no pueden contener el carácter nulo (\\x00)")
            return self
