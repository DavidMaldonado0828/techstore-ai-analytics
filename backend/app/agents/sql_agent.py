import logging
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from langchain_community.agent_toolkits.sql.base import create_sql_agent
from langchain_community.agent_toolkits.sql.toolkit import SQLDatabaseToolkit
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.tools import StructuredTool
from sqlalchemy.exc import (
    DisconnectionError,
    InterfaceError,
    OperationalError,
    TimeoutError,
)

from app.agents.callbacks import AgentTelemetryCallback
from app.agents.llm import build_llm as _build_llm
from app.agents.prompts import TECHSTORE_SYSTEM_PROMPT, format_retrieved_context
from app.contracts.context import RetrievedContext, StableBusinessContext
from app.contracts.results import QueryResult
from app.core.config import settings
from app.core.observability import current_request_id, measure, request_log_context
from app.database.connection import get_db
from app.database.sql_executor import (
    QueryExecutionTrace,
    bind_query_trace,
    execute_agent_sql,
    reset_query_trace,
)
from app.schema.query import AgentStep, QueryResponse

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AgentRunResult:
    """Respuesta técnica del agente y último resultado SQL exitoso de la petición."""

    response: QueryResponse
    query_result: QueryResult | None = None


class SQLDatabaseToolkitWithControlledQuery(SQLDatabaseToolkit):
    """Conserva herramientas de catálogo y reemplaza la ejecución estándar."""

    def get_tools(self):
        tools = [
            tool
            for tool in super().get_tools()
            if tool.name not in {"sql_db_query", "sql_db_query_checker"}
        ]
        tools.append(
            StructuredTool.from_function(
                func=execute_agent_sql,
                name="sql_db_query",
                description=(
                    "Ejecuta una única consulta SELECT después de validar sus tablas "
                    "y operaciones permitidas. Devuelve filas JSON y avisa si se "
                    "truncaron. Usa query para el SQL y parameters para valores "
                    "enlazados."
                ),
            )
        )
        return tools


def _build_single_agent(llm, db):
    prompt = ChatPromptTemplate.from_messages(
        [
            ("system", TECHSTORE_SYSTEM_PROMPT),
            ("human", "{input}"),
            MessagesPlaceholder(variable_name="agent_scratchpad"),
        ]
    )
    return create_sql_agent(
        llm=llm,
        toolkit=SQLDatabaseToolkitWithControlledQuery(db=db, llm=llm),
        verbose=True,
        agent_type="tool-calling",
        prompt=prompt,
        agent_executor_kwargs={"return_intermediate_steps": True},
        max_iterations=settings.SQL_AGENT_MAX_ITERATIONS,
        max_execution_time=settings.SQL_AGENT_MAX_EXECUTION_TIME_SECONDS,
    )


@lru_cache(maxsize=1)
def get_agent_executor():
    db = get_db()
    executors = []

    primary_llm = _build_llm(settings.LLM_PROVIDER, settings.LLM_MODEL)
    if primary_llm is not None:
        executors.append(_build_single_agent(primary_llm, db))

    if settings.LLM_FALLBACK_PROVIDER and settings.LLM_FALLBACK_MODEL:
        fallback_llm = _build_llm(
            settings.LLM_FALLBACK_PROVIDER,
            settings.LLM_FALLBACK_MODEL,
        )
        if fallback_llm is not None:
            executors.append(_build_single_agent(fallback_llm, db))

    if not executors:
        raise ValueError(
            "No hay ningún proveedor LLM configurado con API key válida "
            "(revisa GROQ_API_KEY o GEMINI_API_KEY)."
        )

    if len(executors) == 1:
        return executors[0]

    return executors[0].with_fallbacks(executors[1:])


def _extract_answer_text(output: Any) -> str:
    if isinstance(output, str):
        return output
    if isinstance(output, list):
        parts: list[str] = []
        for item in output:
            if isinstance(item, dict) and "text" in item:
                parts.append(str(item["text"]))
            else:
                parts.append(str(item))
        return "\n".join(parts).strip()
    return str(output) if output is not None else ""


_DATABASE_UNAVAILABLE_ERROR_TYPES = {
    "OperationalError",
    "InterfaceError",
    "DisconnectionError",
    "TimeoutError",
}


def _has_database_unavailable_step(steps: list[tuple[Any, Any]]) -> bool:
    for action, observation in steps:
        if getattr(action, "tool", None) != "sql_db_query":
            continue
        if not isinstance(observation, str):
            continue
        prefix = "Error de ejecución SQL ("
        if not observation.startswith(prefix):
            continue
        error_type = observation[len(prefix) :].partition(")")[0]
        if error_type in _DATABASE_UNAVAILABLE_ERROR_TYPES:
            return True
    return False


def _is_database_unavailable_error(error: Exception) -> bool:
    return isinstance(
        error,
        (OperationalError, InterfaceError, DisconnectionError, TimeoutError),
    )


def run_techstore_agent(
    question: str,
    stable_context: StableBusinessContext,
    retrieved_context: RetrievedContext,
) -> AgentRunResult:
    callback = AgentTelemetryCallback(component="sql_agent")
    execution_trace = QueryExecutionTrace()
    trace_token = bind_query_trace(execution_trace)
    try:
        with measure("sql_agent"):
            agent_executor = get_agent_executor()
            result = agent_executor.invoke(
                {
                    "input": question,
                    "cag_version": stable_context.version,
                    "cag_source": stable_context.source or "no especificada",
                    "stable_business_context": stable_context.content,
                    "rag_context": format_retrieved_context(retrieved_context),
                },
                config={"callbacks": [callback]},
            )

        answer = _extract_answer_text(result.get("output", ""))
        raw_steps = result.get("intermediate_steps", [])

        formatted_steps: list[AgentStep] = []
        for i, (action, obs) in enumerate(raw_steps, 1):
            formatted_steps.append(
                AgentStep(
                    step_number=i,
                    action=getattr(action, "tool", "Thought/Action"),
                    action_input=getattr(action, "tool_input", None),
                    observation=str(obs)[:500] if obs is not None else None,
                )
            )

        query_result = execution_trace.latest_result
        sql_query = query_result.executed_sql if query_result else None

        if query_result is None and _has_database_unavailable_step(raw_steps):
            return AgentRunResult(
                response=QueryResponse(
                    question=question,
                    answer="No fue posible consultar la base de datos en este momento.",
                    success=False,
                    error="La base de datos no está disponible.",
                    error_code="sql_unavailable",
                    steps=formatted_steps,
                )
            )

        return AgentRunResult(
            response=QueryResponse(
                question=question,
                answer=answer,
                sql_query=sql_query,
                steps=formatted_steps,
                success=True,
            ),
            query_result=query_result,
        )
    except Exception as exc:
        database_unavailable = _is_database_unavailable_error(exc)
        logger.error(
            "SQL Agent failed error_type=%s classification=%s request_id=%s",
            type(exc).__name__,
            "sql_unavailable" if database_unavailable else "agent_error",
            current_request_id(),
            extra=request_log_context(),
        )
        return AgentRunResult(
            response=QueryResponse(
                question=question,
                answer=(
                    "No fue posible consultar la base de datos en este momento."
                    if database_unavailable
                    else "No fue posible completar la consulta en este momento."
                ),
                sql_query=None,
                steps=[],
                success=False,
                error=(
                    "La base de datos no está disponible."
                    if database_unavailable
                    else "El agente no pudo completar la consulta."
                ),
                error_code=(
                    "sql_unavailable" if database_unavailable else "agent_error"
                ),
            )
        )
    finally:
        reset_query_trace(trace_token)
