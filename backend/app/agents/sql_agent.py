import logging
from functools import lru_cache
from typing import Any

from langchain_community.agent_toolkits.sql.base import create_sql_agent
from langchain_community.agent_toolkits.sql.toolkit import SQLDatabaseToolkit
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain_core.tools import StructuredTool
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_groq import ChatGroq

from app.agents.callbacks import AgentTelemetryCallback
from app.agents.charts import generate_chart_for_query
from app.agents.prompts import TECHSTORE_SYSTEM_PROMPT, format_retrieved_context
from app.contracts.context import RetrievedContext, StableBusinessContext
from app.core.config import settings
from app.database.connection import get_db
from app.database.sql_executor import (
    QueryExecutionTrace,
    bind_query_trace,
    execute_agent_sql,
    reset_query_trace,
)
from app.schema.query import AgentStep, QueryResponse

logger = logging.getLogger(__name__)


class SQLDatabaseToolkitWithControlledQuery(SQLDatabaseToolkit):
    """Conserva herramientas de catálogo y reemplaza la ejecución estándar."""

    def get_tools(self):
        tools = [tool for tool in super().get_tools() if tool.name != "sql_db_query"]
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


def _build_llm(provider: str, model: str):
    provider = provider.lower().strip()
    api_key = settings.get_api_key(provider)
    if not api_key:
        logger.warning(
            "API key no configurada para el proveedor '%s'; se omite.", provider
        )
        return None

    if provider == "groq":
        return ChatGroq(
            model=model,
            groq_api_key=api_key,
            temperature=settings.llm_temperature,
        )

    if provider == "gemini":
        return ChatGoogleGenerativeAI(
            model=model,
            google_api_key=api_key,
            temperature=settings.llm_temperature,
        )

    raise ValueError(f"Proveedor LLM no soportado: {provider}")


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
        max_iterations=settings.sql_agent_max_iterations,
        max_execution_time=settings.sql_agent_max_execution_time_seconds,
    )


@lru_cache(maxsize=1)
def get_agent_executor():
    db = get_db()
    executors = []

    primary_llm = _build_llm(settings.llm_provider, settings.llm_model)
    if primary_llm is not None:
        executors.append(_build_single_agent(primary_llm, db))

    if settings.llm_fallback_provider and settings.llm_fallback_model:
        fallback_llm = _build_llm(
            settings.llm_fallback_provider,
            settings.llm_fallback_model,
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


def run_techstore_agent(
    question: str,
    stable_context: StableBusinessContext,
    retrieved_context: RetrievedContext,
) -> QueryResponse:
    callback = AgentTelemetryCallback()
    execution_trace = QueryExecutionTrace()
    trace_token = bind_query_trace(execution_trace)
    try:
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
        chart_url = generate_chart_for_query(question, query_result)

        return QueryResponse(
            question=question,
            answer=answer,
            sql_query=sql_query,
            steps=formatted_steps,
            success=True,
            chart_url=chart_url,
        )
    except Exception as e:
        return QueryResponse(
            question=question,
            answer=f"Error al procesar la consulta con el agente: {str(e)}",
            sql_query=None,
            steps=[],
            success=False,
            error=str(e),
        )
    finally:
        reset_query_trace(trace_token)
