"""Contexto, métricas y trazabilidad aislados por petición."""

from __future__ import annotations

import logging
import time
from contextlib import contextmanager
from contextvars import ContextVar, Token
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Iterator
from uuid import uuid4

from app.core.config import settings
from app.schema.metrics import LLMCallMetrics, LLMComponentMetrics, RequestMetrics

logger = logging.getLogger(__name__)


@dataclass
class _LLMCallRecord:
    component: str
    provider: str | None
    model: str | None
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    cached_input_tokens: int | None = None
    reasoning_tokens: int | None = None
    usage_available: bool = False
    estimated_cost_usd: float | None = None
    error: bool = False


@dataclass
class RequestObservation:
    request_id: str = field(default_factory=lambda: str(uuid4()))
    started_at: float = field(default_factory=time.perf_counter)
    durations_ms: dict[str, float] = field(default_factory=dict)
    errors_by_component: dict[str, int] = field(default_factory=dict)
    sql_attempts: int = 0
    sql_rejections: int = 0
    sql_rows: int = 0
    sql_truncated: bool = False
    llm_calls: int = 0
    llm_errors: int = 0
    llm_models: list[str] = field(default_factory=list)
    llm_call_records: list[_LLMCallRecord] = field(default_factory=list)

    def record_error(self, component: str) -> None:
        self.errors_by_component[component] = (
            self.errors_by_component.get(component, 0) + 1
        )

    def add_duration(self, component: str, elapsed_ms: float) -> None:
        self.durations_ms[component] = (
            self.durations_ms.get(component, 0.0) + elapsed_ms
        )

    def snapshot(self) -> RequestMetrics:
        elapsed_ms = (time.perf_counter() - self.started_at) * 1000
        component_metrics = {
            component: _aggregate_llm_calls(
                [call for call in self.llm_call_records if call.component == component]
            )
            for component in ("sql_agent", "response_analyzer")
        }
        all_calls = self.llm_call_records
        request_aggregate = _aggregate_llm_calls(all_calls)
        return RequestMetrics(
            request_id=self.request_id,
            total_ms=round(elapsed_ms, 3),
            rag_ms=_optional_duration(self.durations_ms, "rag"),
            sql_agent_ms=_optional_duration(self.durations_ms, "sql_agent"),
            sql_execution_ms=_optional_duration(self.durations_ms, "sql_execution"),
            analyzer_ms=_optional_duration(self.durations_ms, "analyzer"),
            charts_ms=_optional_duration(self.durations_ms, "charts"),
            sql_attempts=self.sql_attempts,
            sql_rejections=self.sql_rejections,
            sql_rows=self.sql_rows,
            sql_truncated=self.sql_truncated,
            llm_calls=self.llm_calls,
            llm_errors=self.llm_errors,
            llm_models=list(dict.fromkeys(self.llm_models)),
            input_tokens=request_aggregate.input_tokens,
            output_tokens=request_aggregate.output_tokens,
            total_tokens=request_aggregate.total_tokens,
            llm_by_component=component_metrics,
            llm_call_details=[
                LLMCallMetrics(
                    component=call.component,
                    provider=call.provider,
                    model=call.model,
                    input_tokens=call.input_tokens,
                    output_tokens=call.output_tokens,
                    total_tokens=call.total_tokens,
                    cached_input_tokens=call.cached_input_tokens,
                    reasoning_tokens=call.reasoning_tokens,
                    usage_available=call.usage_available,
                    estimated_cost_usd=call.estimated_cost_usd,
                )
                for call in all_calls
            ],
            estimated_cost_usd=request_aggregate.estimated_cost_usd,
            errors_by_component=dict(self.errors_by_component),
        )


def _optional_duration(durations: dict[str, float], component: str) -> float | None:
    value = durations.get(component)
    return round(value, 3) if value is not None else None


def _aggregate_llm_calls(calls: list[_LLMCallRecord]) -> LLMComponentMetrics:
    has_complete_usage = bool(calls) and all(
        call.input_tokens is not None and call.output_tokens is not None
        for call in calls
    )
    has_complete_totals = bool(calls) and all(
        call.total_tokens is not None for call in calls
    )
    has_complete_cost = bool(calls) and all(
        call.estimated_cost_usd is not None for call in calls
    )
    return LLMComponentMetrics(
        calls=len(calls),
        errors=sum(call.error for call in calls),
        input_tokens=(
            sum(call.input_tokens or 0 for call in calls)
            if has_complete_usage
            else None
        ),
        output_tokens=(
            sum(call.output_tokens or 0 for call in calls)
            if has_complete_usage
            else None
        ),
        total_tokens=(
            sum(call.total_tokens or 0 for call in calls)
            if has_complete_totals
            else None
        ),
        usage_available=has_complete_usage,
        estimated_cost_usd=(
            sum(call.estimated_cost_usd or 0 for call in calls)
            if has_complete_cost
            else None
        ),
    )


_request_observation: ContextVar[RequestObservation | None] = ContextVar(
    "techstore_request_observation", default=None
)


def bind_request(observation: RequestObservation) -> Token:
    return _request_observation.set(observation)


def reset_request(token: Token) -> None:
    _request_observation.reset(token)


def current_observation() -> RequestObservation | None:
    return _request_observation.get()


def current_request_id() -> str:
    observation = current_observation()
    return observation.request_id if observation else "-"


def request_log_context() -> dict[str, str]:
    return {"request_id": current_request_id()}


def record_error(component: str) -> None:
    observation = current_observation()
    if observation is not None:
        observation.record_error(component)


@contextmanager
def measure(component: str) -> Iterator[None]:
    started = time.perf_counter()
    try:
        yield
    except Exception:
        record_error(component)
        raise
    finally:
        observation = current_observation()
        if observation is not None:
            observation.add_duration(component, (time.perf_counter() - started) * 1000)


def record_sql_attempt() -> None:
    observation = current_observation()
    if observation is None:
        return
    observation.sql_attempts += 1


def record_sql_rejection() -> None:
    observation = current_observation()
    if observation is not None:
        observation.sql_rejections += 1


def record_sql_result(row_count: int, truncated: bool) -> None:
    observation = current_observation()
    if observation is None:
        return
    observation.sql_rows += row_count
    observation.sql_truncated = observation.sql_truncated or truncated


def record_llm_start(
    component: str, provider: str | None, model: str | None
) -> int | None:
    observation = current_observation()
    if observation is None:
        return None
    observation.llm_calls += 1
    if provider and model:
        label = f"{provider}:{model}"
        observation.llm_models.append(label)
    else:
        label = model
        if label:
            observation.llm_models.append(label)
    observation.llm_call_records.append(
        _LLMCallRecord(component=component, provider=provider, model=model)
    )
    return len(observation.llm_call_records) - 1


def record_llm_error(call_index: int | None = None) -> None:
    observation = current_observation()
    if observation is not None:
        observation.llm_errors += 1
        if call_index is not None and call_index < len(observation.llm_call_records):
            observation.llm_call_records[call_index].error = True


def record_token_usage(
    call_index: int | None,
    input_tokens: int | None,
    output_tokens: int | None,
    total_tokens: int | None = None,
    cached_input_tokens: int | None = None,
    reasoning_tokens: int | None = None,
    provider: str | None = None,
    model: str | None = None,
) -> None:
    observation = current_observation()
    if (
        observation is None
        or call_index is None
        or call_index >= len(observation.llm_call_records)
    ):
        return
    values = {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": total_tokens,
        "cached_input_tokens": cached_input_tokens,
        "reasoning_tokens": reasoning_tokens,
    }
    normalized = {key: _token_count(value) for key, value in values.items()}
    call = observation.llm_call_records[call_index]
    if provider:
        call.provider = provider
    if model:
        call.model = model
    call.input_tokens = normalized["input_tokens"]
    call.output_tokens = normalized["output_tokens"]
    call.total_tokens = normalized["total_tokens"]
    if (
        call.total_tokens is None
        and call.input_tokens is not None
        and call.output_tokens is not None
    ):
        call.total_tokens = call.input_tokens + call.output_tokens
    call.cached_input_tokens = normalized["cached_input_tokens"]
    call.reasoning_tokens = normalized["reasoning_tokens"]
    call.usage_available = (
        call.input_tokens is not None and call.output_tokens is not None
    )
    call.estimated_cost_usd = _estimate_call_cost(call)


def _token_count(value: int | None) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, float) and not value.is_integer():
        return None
    if isinstance(value, Decimal) and value != value.to_integral_value():
        return None
    try:
        result = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return result if result >= 0 else None


def _estimate_call_cost(call: _LLMCallRecord) -> float | None:
    if not call.usage_available or not call.provider or not call.model:
        return None
    key = f"{call.provider}/{call.model}".lower()
    pricing = settings.llm_token_pricing.get(key)
    if pricing is None:
        return None

    cached = call.cached_input_tokens or 0
    reasoning = call.reasoning_tokens or 0
    if cached > (call.input_tokens or 0) or reasoning > (call.output_tokens or 0):
        return None
    if cached and pricing.cached_input_usd_per_million is None:
        return None
    if reasoning and pricing.reasoning_usd_per_million is None:
        return None

    normal_input = (call.input_tokens or 0) - cached
    normal_output = (call.output_tokens or 0) - reasoning
    cost = (
        Decimal(normal_input) * pricing.input_usd_per_million
        + Decimal(normal_output) * pricing.output_usd_per_million
    ) / Decimal(1_000_000)
    if cached:
        cost += (
            Decimal(cached) * pricing.cached_input_usd_per_million / Decimal(1_000_000)
        )
    if reasoning:
        cost += (
            Decimal(reasoning) * pricing.reasoning_usd_per_million / Decimal(1_000_000)
        )
    return float(cost)


def log_request_completion(status_code: int, elapsed_ms: float) -> None:
    logger.info(
        "HTTP request completed status=%s duration_ms=%.3f request_id=%s",
        status_code,
        elapsed_ms,
        current_request_id(),
        extra=request_log_context(),
    )
