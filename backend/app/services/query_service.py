import logging

from app.agents.charts import render_chart
from app.agents.response_analyzer import analyze_query_result
from app.agents.sql_agent import run_techstore_agent
from app.contracts.context import StableBusinessContext
from app.rag.retriever import retrieve_context
from app.schema.query import QueryResponse

logger = logging.getLogger(__name__)


def process_query(
    question: str,
    stable_context: StableBusinessContext,
) -> QueryResponse:
    retrieved_context = retrieve_context(question)
    agent_run = run_techstore_agent(question, stable_context, retrieved_context)
    response = agent_run.response
    if not response.success or agent_run.query_result is None:
        return response

    try:
        analysis = analyze_query_result(
            question,
            agent_run.query_result,
            stable_context,
            retrieved_context,
        )
    except Exception as exc:
        logger.exception("Response Analyzer falló; se conserva la respuesta del agente")
        response.analysis_error = f"Response Analyzer: {exc}"
        return response

    response.answer = analysis.answer
    if analysis.limitations:
        response.answer += "\n\nLimitaciones:\n" + "\n".join(
            f"- {limitation}" for limitation in analysis.limitations
        )
    response.analysis_error = None
    if analysis.chart_spec is not None:
        try:
            response.chart_url = render_chart(
                agent_run.query_result, analysis.chart_spec
            )
        except Exception:
            logger.exception("Charts no pudo renderizar la visualización")
    return response
