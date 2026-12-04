"""Interpreta resultados SQL ya ejecutados sin consultar ni modificar datos."""

import json
import logging
from functools import lru_cache
from pathlib import Path

import yaml

from app.agents.callbacks import AgentTelemetryCallback
from app.agents.llm import build_llm
from app.agents.prompts import format_retrieved_context
from app.contracts.context import RetrievedContext, StableBusinessContext
from app.contracts.results import AnalysisResult, QueryResult
from app.contracts.visualization import ChartSpec
from app.core.config import settings
from app.core.observability import current_request_id, request_log_context

logger = logging.getLogger(__name__)
RESPONSE_CONFIG_PATH = Path(__file__).resolve().parent / "response_config.yaml"


class ResponseAnalyzerError(RuntimeError):
    """No se pudo obtener una interpretación válida de los resultados."""


@lru_cache(maxsize=1)
def load_response_config() -> dict:
    if not RESPONSE_CONFIG_PATH.exists():
        return {}
    return yaml.safe_load(RESPONSE_CONFIG_PATH.read_text(encoding="utf-8")) or {}


def _visualization_config() -> dict:
    return load_response_config().get("response", {}).get("visualization", {})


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
- Decide si los datos justifican una gráfica y, si es así, devuelve chart_spec con una ChartSpec válida.
- Usa únicamente nombres exactos de columnas. Si no hay datos o no se cumplen los requisitos del tipo, devuelve chart_spec=null.
- Tipos: bar/line/pie requieren categoría o eje X y métrica numérica; scatter requiere dos columnas numéricas; histogram/boxplot requieren una métrica numérica.
- No describas la gráfica en el texto: Charts solo la renderiza.
- Devuelve una respuesta breve en español y limitaciones concretas.

Pregunta original:
{question}

Contexto estable del negocio (CAG):
{stable_context.content}

Referencias recuperadas (RAG):
{format_retrieved_context(retrieved_context)}

QueryResult recibido (JSON):
{json.dumps(result_data, ensure_ascii=False, default=str)}
"""
    visualization = _visualization_config()
    if visualization.get("enabled", True):
        supported_types = visualization.get(
            "supported_types",
            ["bar", "line", "pie", "histogram", "boxplot", "scatter"],
        )
        prompt += (
            f"\nTipos de gráfica habilitados por configuración: {supported_types}."
        )
    else:
        prompt += "\nLa visualización está deshabilitada; devuelve chart_spec=null."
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


def _number(value) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _chart_spec_problem(
    chart_spec: ChartSpec, query_result: QueryResult, visualization: dict
) -> str | None:
    supported_types = visualization.get(
        "supported_types", ["bar", "line", "pie", "histogram", "boxplot", "scatter"]
    )
    if not visualization.get("enabled", True):
        return "La visualización está deshabilitada en la configuración."
    if chart_spec.chart_type not in supported_types:
        return f"Tipo de gráfica no habilitado: {chart_spec.chart_type}."
    columns = [column.name for column in query_result.columns]
    required = [chart_spec.y_column]
    if chart_spec.chart_type in {"bar", "line", "pie", "scatter"}:
        required.append(chart_spec.x_column)
    missing = [column for column in required if column not in columns]
    if missing:
        return f"ChartSpec refiere columnas inexistentes: {', '.join(missing)}."

    y_values = [_number(row.get(chart_spec.y_column)) for row in query_result.rows]
    numeric_y = [value for value in y_values if value is not None]
    if chart_spec.chart_type == "scatter":
        x_values = [_number(row.get(chart_spec.x_column)) for row in query_result.rows]
        if sum(x is not None and y is not None for x, y in zip(x_values, y_values)) < 2:
            return "scatter requiere al menos dos pares de valores numéricos."
    elif chart_spec.chart_type in {"line", "pie", "histogram", "boxplot"}:
        if len(numeric_y) < 2:
            return f"{chart_spec.chart_type} requiere al menos dos valores numéricos."
    elif chart_spec.chart_type == "bar" and len(numeric_y) < 2:
        return "bar requiere al menos dos valores numéricos."
    return None


def _validate_analysis(
    output, query_result: QueryResult, visualization: dict
) -> AnalysisResult:
    analysis = (
        output
        if isinstance(output, AnalysisResult)
        else AnalysisResult.model_validate(output)
    )
    if not analysis.answer.strip():
        raise ValueError("el Analyzer devolvió una respuesta vacía")
    if analysis.chart_spec is not None:
        problem = _chart_spec_problem(analysis.chart_spec, query_result, visualization)
        if problem:
            analysis = analysis.model_copy(
                update={
                    "chart_spec": None,
                    "limitations": analysis.limitations
                    + [f"No se generó gráfica: {problem}"],
                }
            )
    return analysis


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
    visualization = _visualization_config()
    failures: list[str] = []
    for provider, model in _configured_providers():
        try:
            llm = build_llm(provider, model)
            if llm is None:
                continue
            structured_llm = llm.with_structured_output(AnalysisResult)
            callback = AgentTelemetryCallback(component="response_analyzer")
            analysis = _validate_analysis(
                structured_llm.invoke(prompt, config={"callbacks": [callback]}),
                query_result,
                visualization,
            )
            analysis.limitations = list(
                dict.fromkeys(analysis.limitations + known_limitations)
            )
            return analysis
        except Exception as exc:
            logger.warning(
                "Response Analyzer falló con proveedor=%s modelo=%s error_type=%s request_id=%s",
                provider,
                model,
                type(exc).__name__,
                current_request_id(),
                extra=request_log_context(),
            )
            failures.append(f"{provider}/{model}: {type(exc).__name__}")

    detail = "; ".join(failures) if failures else "no hay proveedor LLM disponible"
    raise ResponseAnalyzerError(f"No se pudo analizar el resultado SQL ({detail})")
