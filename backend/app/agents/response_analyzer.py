"""Interpreta resultados SQL ya ejecutados sin consultar ni modificar datos."""

import json
import logging

from app.agents.llm import build_llm
from app.agents.prompts import format_retrieved_context
from app.contracts.context import RetrievedContext, StableBusinessContext
from app.contracts.results import AnalysisResult, QueryResult
from app.core.config import settings

logger = logging.getLogger(__name__)


class ResponseAnalyzerError(RuntimeError):
    """No se pudo obtener una interpretación válida de los resultados."""


def _prepare_input(
    question: str,
    query_result: QueryResult,
    stable_context: StableBusinessContext,
    retrieved_context: RetrievedContext,
) -> tuple[str, list[str]]:
    row_limit = max(1, int(settings.response_analyzer_max_rows))
    result_data = query_result.model_dump(mode="json")
    all_rows = result_data["rows"]
    result_data["rows"] = all_rows[:row_limit]
    input_truncated = len(all_rows) > row_limit
    result_data["analysis_metadata"] = {
        "rows_included": len(result_data["rows"]),
        "rows_available_from_query": len(all_rows),
        "input_truncated_for_analysis": input_truncated,
    }

    limitations: list[str] = []
    if query_result.metadata.truncated:
        limitations.append(
            "El SQL Executor truncó el resultado; podrían faltar filas relevantes."
        )
    if input_truncated:
        limitations.append(
            f"El Analyzer recibió solo las primeras {row_limit} de "
            f"{len(all_rows)} filas disponibles."
        )
    if len(all_rows) == 1:
        limitations.append(
            "Solo hay una fila; no permite establecer tendencias ni comparaciones "
            "entre observaciones."
        )

    prompt = f"""Interpreta resultados analíticos de TechStore.

Reglas obligatorias:
- Basa cada cifra y conclusión únicamente en la pregunta, los contextos y las filas recibidas.
- No inventes valores, períodos, causas, tendencias ni comparaciones.
- Cuando los datos lo permitan, identifica máximos, mínimos, variaciones y patrones; no infieras tendencias temporales sin fechas comparables.
- Distingue observaciones directas de inferencias y señala cuando los datos no bastan.
- No generes ni propongas SQL; la consulta ya fue ejecutada por otra herramienta.
- No decidas ni describas gráficas: Charts se encarga de la visualización.
- Devuelve una respuesta breve en español y limitaciones concretas.
- chart_spec debe ser null.

Pregunta original:
{question}

Contexto estable del negocio (CAG):
{stable_context.content}

Referencias recuperadas (RAG):
{format_retrieved_context(retrieved_context)}

QueryResult recibido (JSON):
{json.dumps(result_data, ensure_ascii=False, default=str)}
"""
    return prompt, limitations


def _configured_providers() -> list[tuple[str, str]]:
    configured = [
        (settings.llm_provider, settings.llm_model),
        (settings.llm_fallback_provider, settings.llm_fallback_model),
    ]
    unique: list[tuple[str, str]] = []
    for provider, model in configured:
        if provider and model and (provider, model) not in unique:
            unique.append((provider, model))
    return unique


def _validate_analysis(output) -> AnalysisResult:
    analysis = (
        output
        if isinstance(output, AnalysisResult)
        else AnalysisResult.model_validate(output)
    )
    if not analysis.answer.strip():
        raise ValueError("el Analyzer devolvió una respuesta vacía")
    # La selección de visualizaciones permanece a cargo de charts.py.
    return analysis.model_copy(update={"chart_spec": None})


def analyze_query_result(
    question: str,
    query_result: QueryResult,
    stable_context: StableBusinessContext,
    retrieved_context: RetrievedContext,
) -> AnalysisResult:
    """Interpreta un QueryResult y conserva las limitaciones de sus datos."""
    if not query_result.rows:
        return AnalysisResult(
            answer="La consulta se ejecutó correctamente, pero no devolvió filas.",
            limitations=[
                "No hay filas para identificar hallazgos, tendencias o comparaciones."
            ],
        )

    prompt, known_limitations = _prepare_input(
        question, query_result, stable_context, retrieved_context
    )
    failures: list[str] = []
    for provider, model in _configured_providers():
        try:
            llm = build_llm(provider, model)
            if llm is None:
                continue
            structured_llm = llm.with_structured_output(AnalysisResult)
            analysis = _validate_analysis(structured_llm.invoke(prompt))
            analysis.limitations = list(
                dict.fromkeys(analysis.limitations + known_limitations)
            )
            return analysis
        except Exception as exc:
            logger.warning(
                "Response Analyzer falló con %s/%s: %s",
                provider,
                model,
                exc,
            )
            failures.append(f"{provider}/{model}: {type(exc).__name__}")

    detail = "; ".join(failures) if failures else "no hay proveedor LLM disponible"
    raise ResponseAnalyzerError(f"No se pudo analizar el resultado SQL ({detail})")
