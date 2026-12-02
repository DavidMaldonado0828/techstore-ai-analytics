import logging
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.outputs import LLMResult

logger = logging.getLogger(__name__)


class AgentTelemetryCallback(BaseCallbackHandler):
    """Registra eventos de ejecución, errores y modelo utilizado por el agente."""

    def __init__(self) -> None:
        self.models_tried: list[str] = []
        self.errors: list[str] = []

    def on_llm_start(
        self,
        serialized: dict[str, Any],
        prompts: list[str],
        **kwargs: Any,
    ) -> None:
        invocation_params = kwargs.get("invocation_params") or {}
        model = (
            invocation_params.get("model")
            or invocation_params.get("model_name")
            or serialized.get("name")
            or "unknown"
        )
        if not self.models_tried or self.models_tried[-1] != model:
            self.models_tried.append(str(model))
        logger.info("[LLM START] Modelo=%s", model)

    def on_llm_error(self, error: BaseException, **kwargs: Any) -> None:
        msg = str(error)
        self.errors.append(msg)
        logger.warning(
            "[LLM ERROR] Falló llamada al LLM (se intentará fallback si existe): %s",
            msg,
        )

    def on_llm_end(self, response: LLMResult, **kwargs: Any) -> None:
        llm_output = response.llm_output or {}
        model_name = llm_output.get("model_name") or (
            self.models_tried[-1] if self.models_tried else "unknown"
        )
        logger.info("[LLM END] Respuesta completada con modelo=%s", model_name)
