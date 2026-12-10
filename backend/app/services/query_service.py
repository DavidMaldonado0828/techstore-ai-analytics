import logging

from app.agents.charts import render_chart
from app.agents.response_analyzer import analyze_query_result
from app.agents.sql_agent import run_techstore_agent
from app.contracts.context import StableBusinessContext
from app.core.observability import (
    current_observation,
    current_request_id,
    measure,
    request_log_context,
)
from app.rag.retriever import retrieve_context
from app.schema.query import QueryResponse, QueryTableData

logger = logging.getLogger(__name__)


def process_query(
    question: str,
    stable_context: StableBusinessContext,
) -> QueryResponse:
    with measure("rag"):
        retrieved_context = retrieve_context(question)
    agent_run = run_techstore_agent(question, stable_context, retrieved_context)
    response = agent_run.response
    if not response.success or agent_run.query_result is None:
        _attach_metrics(response)
        return response

    query_result = agent_run.query_result
    response.table_data = QueryTableData(
        columns=query_result.columns,
        rows=query_result.rows,
    )

    try:
        with measure("analyzer"):
            analysis = analyze_query_result(
                question,
                query_result,
                stable_context,
                retrieved_context,
            )
    except Exception as exc:
        logger.error(
            "Response Analyzer failed; preserving the agent answer error_type=%s request_id=%s",
            type(exc).__name__,
            current_request_id(),
            extra=request_log_context(),
        )
        response.analysis_error = (
            "No fue posible generar el análisis detallado; "
            "se conserva la respuesta del agente."
        )
        _attach_metrics(response)
        return response

    response.answer = analysis.answer
    response.chart_spec = analysis.chart_spec
    if analysis.limitations:
        response.answer += "\n\nLimitaciones:\n" + "\n".join(
            f"- {limitation}" for limitation in analysis.limitations
        )
    response.analysis_error = None
    if analysis.chart_spec is not None:
        try:
            with measure("charts"):
                response.chart_url = render_chart(query_result, analysis.chart_spec)
        except Exception as exc:
            logger.error(
                "Charts failed; preserving the text answer error_type=%s request_id=%s",
                type(exc).__name__,
                current_request_id(),
                extra=request_log_context(),
            )
    _attach_metrics(response)
    return response


def _attach_metrics(response: QueryResponse) -> None:
    observation = current_observation()
    if observation is not None:
        response.metrics = observation.snapshot()
