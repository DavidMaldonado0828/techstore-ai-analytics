from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.contracts.results import QueryColumn
from app.contracts.visualization import ChartSpec
from app.schema.metrics import RequestMetrics


class QueryRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    question: str = Field(min_length=3, max_length=1000)


class AgentStep(BaseModel):
    step_number: int
    action: str
    action_input: Any
    observation: str | None = None


class QueryTableData(BaseModel):
    """Structured tabular data from the already executed SQL query."""

    columns: list[QueryColumn] = Field(default_factory=list)
    rows: list[dict[str, Any]] = Field(default_factory=list)


class QueryResponse(BaseModel):
    question: str
    answer: str
    sql_query: str | None = None
    steps: list[AgentStep] = Field(default_factory=list)
    success: bool = True
    error: str | None = None
    error_code: str | None = None
    analysis_error: str | None = None
    chart_url: str | None = None
    chart_spec: ChartSpec | None = None
    table_data: QueryTableData | None = None
    metrics: RequestMetrics | None = None
