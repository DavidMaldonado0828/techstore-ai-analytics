from typing import TypeAlias

from pydantic import BaseModel

ParameterValue: TypeAlias = str | int | float | bool | None


class SQLPlan(BaseModel):
    """SQL propuesto por el agente antes de validarlo o ejecutarlo en la base de datos."""

    proposed_sql: str
    parameters: dict[str, ParameterValue] | None = None
    explanation: str | None = None
