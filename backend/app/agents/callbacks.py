import logging
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.outputs import LLMResult

from app.core.observability import (
    current_request_id,
    record_error,
    record_llm_error,
    record_llm_start,
    record_token_usage,
    request_log_context,
)

logger = logging.getLogger(__name__)


class AgentTelemetryCallback(BaseCallbackHandler):
    """Registra eventos de ejecución, errores y modelo utilizado por el agente."""

    def __init__(self, component: str = "sql_agent") -> None:
        self.component = component
        self.models_tried: list[str] = []
        self.errors: list[str] = []
        self._call_indexes: dict[str, int | None] = {}
        self._call_identities: dict[str, tuple[str | None, str]] = {}

    @staticmethod
    def _run_key(kwargs: dict[str, Any]) -> str:
        return str(kwargs.get("run_id", "__single_call__"))

    def on_llm_start(
        self,
        serialized: dict[str, Any],
        prompts: list[str],
        **kwargs: Any,
    ) -> None:
        invocation_params = kwargs.get("invocation_params") or {}
        serialized_id = serialized.get("id") or []
        serialized_name = (
            ".".join(serialized_id)
            if isinstance(serialized_id, (list, tuple))
            else str(serialized_id)
        ).lower()
        provider = None
        if "groq" in serialized_name:
            provider = "groq"
        elif "google_genai" in serialized_name or "gemini" in serialized_name:
            provider = "gemini"
        model = (
            invocation_params.get("model")
            or invocation_params.get("model_name")
            or serialized.get("name")
            or "unknown"
        )
        model_label = f"{provider}:{model}" if provider else str(model)
        if not self.models_tried or self.models_tried[-1] != model_label:
            self.models_tried.append(model_label)
        run_key = self._run_key(kwargs)
        self._call_indexes[run_key] = record_llm_start(
            self.component, provider, str(model)
        )
        self._call_identities[run_key] = (provider, str(model))
        logger.info(
            "LLM call started provider=%s model=%s request_id=%s",
            provider or "unknown",
            model,
            current_request_id(),
            extra=request_log_context(),
        )

    def on_llm_error(self, error: BaseException, **kwargs: Any) -> None:
        self.errors.append(type(error).__name__)
        run_key = self._run_key(kwargs)
        call_index = self._call_indexes.pop(run_key, None)
        self._call_identities.pop(run_key, None)
        record_llm_error(call_index)
        record_error("llm_provider")
        logger.warning(
            "LLM call failed error_type=%s; fallback may be attempted request_id=%s",
            type(error).__name__,
            current_request_id(),
            extra=request_log_context(),
        )

    def on_llm_end(self, response: LLMResult, **kwargs: Any) -> None:
        run_key = self._run_key(kwargs)
        call_index = self._call_indexes.pop(run_key, None)
        provider, started_model = self._call_identities.pop(run_key, (None, "unknown"))
        llm_output = response.llm_output or {}
        model_name = llm_output.get("model_name") or started_model
        usage = (
            llm_output.get("token_usage")
            or llm_output.get("usage")
            or llm_output.get("usage_metadata")
            or {}
        )
        if not usage and response.generations and response.generations[0]:
            generation = response.generations[0][0]
            message = getattr(generation, "message", None)
            usage = getattr(message, "usage_metadata", None) or {}
        if not isinstance(usage, dict):
            usage = dict(usage)
        input_details = (
            usage.get("input_token_details") or usage.get("prompt_tokens_details") or {}
        )
        output_details = (
            usage.get("output_token_details")
            or usage.get("completion_tokens_details")
            or {}
        )
        input_tokens = usage.get(
            "prompt_tokens",
            usage.get("input_tokens", usage.get("promptTokenCount")),
        )
        output_tokens = usage.get(
            "completion_tokens",
            usage.get(
                "output_tokens",
                usage.get("candidatesTokenCount"),
            ),
        )
        total_tokens = usage.get("total_tokens", usage.get("totalTokenCount"))
        cached_input_tokens = usage.get("cachedContentTokenCount")
        if cached_input_tokens is None:
            cached_input_tokens = input_details.get(
                "cache_read", input_details.get("cached_tokens")
            )
        reasoning_tokens = usage.get("thoughtsTokenCount")
        if reasoning_tokens is None:
            reasoning_tokens = output_details.get(
                "reasoning", output_details.get("reasoning_tokens")
            )
        record_token_usage(
            call_index,
            input_tokens,
            output_tokens,
            total_tokens,
            cached_input_tokens,
            reasoning_tokens,
            provider,
            str(model_name),
        )
        logger.info(
            "LLM call completed model=%s token_usage_available=%s request_id=%s",
            model_name,
            input_tokens is not None or output_tokens is not None,
            current_request_id(),
            extra=request_log_context(),
        )
