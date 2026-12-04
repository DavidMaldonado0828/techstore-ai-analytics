from datetime import date, datetime
from decimal import Decimal
from typing import TypeAlias

from pydantic import BaseModel, Field, field_validator

from app.contracts.visualization import ChartSpec

JSONScalar: TypeAlias = str | int | float | bool | None


class QueryColumn(BaseModel):
    """Nombre de columna y tipo opcional, sin objetos del controlador de base de datos."""

    name: str
    type: str | None = None


class QueryResultMetadata(BaseModel):
    """Datos de ejecución útiles para quienes consumen el resultado de una consulta."""

    row_count: int | None = Field(default=None, ge=0)
    duration_ms: float | None = Field(default=None, ge=0)
    truncated: bool = False


class QueryResult(BaseModel):
    """Filas devueltas al ejecutar SQL, separadas de la consulta propuesta."""

    executed_sql: str
    columns: list[QueryColumn] = Field(default_factory=list)
    rows: list[dict[str, JSONScalar]] = Field(default_factory=list)
    metadata: QueryResultMetadata = Field(default_factory=QueryResultMetadata)

    @field_validator("rows", mode="before")
    @classmethod
    def normalize_row_values(cls, rows):
        """Convierte tipos escalares comunes de la base de datos a valores serializables como JSON."""
        if rows is None:
            return []
        if not isinstance(rows, list):
            raise ValueError("rows debe ser una lista de filas estructuradas")

        normalized_rows = []
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError("cada fila debe ser un mapa de columna a valor")
            normalized_row = {}
            for column, value in row.items():
                if isinstance(value, Decimal):
                    value = str(value)
                elif isinstance(value, (datetime, date)):
                    value = value.isoformat()
                normalized_row[column] = value
            normalized_rows.append(normalized_row)
        return normalized_rows


class AnalysisResult(BaseModel):
    """Interpretación en lenguaje natural e indicación opcional de visualización."""

    answer: str
    limitations: list[str] = Field(default_factory=list)
    chart_spec: ChartSpec | None = None
