"""Métricas no sensibles asociadas a una petición pública."""

from pydantic import BaseModel, ConfigDict, Field


class LLMCallMetrics(BaseModel):
    component: str
    provider: str | None = None
    model: str | None = None
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)
    cached_input_tokens: int | None = Field(default=None, ge=0)
    reasoning_tokens: int | None = Field(default=None, ge=0)
    usage_available: bool = False
    estimated_cost_usd: float | None = Field(default=None, ge=0)


class LLMComponentMetrics(BaseModel):
    calls: int = Field(default=0, ge=0)
    errors: int = Field(default=0, ge=0)
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)
    usage_available: bool = False
    estimated_cost_usd: float | None = Field(default=None, ge=0)


class RequestMetrics(BaseModel):
    model_config = ConfigDict(frozen=True)

    request_id: str
    total_ms: float = Field(ge=0)
    rag_ms: float | None = Field(default=None, ge=0)
    sql_agent_ms: float | None = Field(default=None, ge=0)
    sql_execution_ms: float | None = Field(default=None, ge=0)
    analyzer_ms: float | None = Field(default=None, ge=0)
    charts_ms: float | None = Field(default=None, ge=0)
    sql_attempts: int = Field(default=0, ge=0)
    sql_rejections: int = Field(default=0, ge=0)
    sql_rows: int = Field(default=0, ge=0)
    sql_truncated: bool = False
    llm_calls: int = Field(default=0, ge=0)
    llm_errors: int = Field(default=0, ge=0)
    llm_models: list[str] = Field(default_factory=list)
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)
    llm_by_component: dict[str, LLMComponentMetrics] = Field(default_factory=dict)
    llm_call_details: list[LLMCallMetrics] = Field(default_factory=list)
    estimated_cost_usd: float | None = Field(default=None, ge=0)
    errors_by_component: dict[str, int] = Field(default_factory=dict)
