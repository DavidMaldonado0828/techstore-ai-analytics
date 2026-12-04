from typing import TypeAlias

from pydantic import BaseModel, ConfigDict, Field

MetadataValue: TypeAlias = str | int | float | bool | None


class RetrievedContextItem(BaseModel):
    """Fragmento de una fuente devuelto por un recuperador de contexto."""

    content: str
    source: str
    metadata: dict[str, MetadataValue] = Field(default_factory=dict)


class RetrievedContext(BaseModel):
    """Contexto recuperado para una consulta; una lista vacía indica que no hubo coincidencias."""

    items: list[RetrievedContextItem] = Field(default_factory=list)


class StableBusinessContext(BaseModel):
    """Reglas y definiciones del negocio versionadas y relativamente estables."""

    model_config = ConfigDict(frozen=True)

    content: str
    version: str
    source: str | None = None
