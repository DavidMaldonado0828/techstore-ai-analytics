import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock, patch

from app.agents.response_analyzer import (
    ResponseAnalyzerError,
    analyze_query_result,
)
from app.agents.sql_agent import AgentRunResult
from app.contracts.context import (
    RetrievedContext,
    RetrievedContextItem,
    StableBusinessContext,
)
from app.contracts.results import AnalysisResult, QueryColumn, QueryResult
from app.contracts.visualization import ChartSpec
from app.core.config import settings
from app.schema.query import QueryResponse
from app.services.query_service import process_query


def sample_result(rows=None):
    return QueryResult(
        executed_sql="SELECT category, total FROM gold.fact_sales",
        columns=[QueryColumn(name="category"), QueryColumn(name="total")],
        rows=rows if rows is not None else [{"category": "Accesorios", "total": 12}],
    )


def sample_contexts():
    return (
        StableBusinessContext(
            content="Las ventas se miden por importe.",
            version="context-v1",
            source="docs/business_rules.md",
        ),
        RetrievedContext(
            items=[
                RetrievedContextItem(
                    content="El importe total se agrega por categoría.",
                    source="docs/glossary.md",
                    metadata={"type": "definition"},
                )
            ]
        ),
    )


def mock_llm(output):
    llm = Mock()
    structured = Mock()
    structured.invoke.return_value = output
    llm.with_structured_output.return_value = structured
    return llm, structured


class ResponseAnalyzerTests(unittest.TestCase):
    def test_interprets_result_and_emits_chart_spec_in_one_provider_call(self):
        stable, retrieved = sample_contexts()
        chart_spec = ChartSpec(chart_type="bar", x_column="category", y_column="total")
        llm, structured = mock_llm(
            AnalysisResult(
                answer="Accesorios registra 12 unidades.",
                limitations=[],
                chart_spec=chart_spec,
            )
        )
        with patch("app.agents.response_analyzer.build_llm", return_value=llm):
            analysis = analyze_query_result(
                "Ventas por categoría",
                sample_result(
                    [
                        {"category": "Accesorios", "total": 12},
                        {"category": "Audio", "total": 9},
                    ]
                ),
                stable,
                retrieved,
            )

        self.assertEqual(analysis.answer, "Accesorios registra 12 unidades.")
        self.assertEqual(analysis.chart_spec, chart_spec)
        structured.invoke.assert_called_once()
        prompt = structured.invoke.call_args.args[0]
        self.assertIn("Ventas por categoría", prompt)
        self.assertIn(stable.content, prompt)
        self.assertIn("docs/glossary.md", prompt)
        self.assertIn('"total": 12', prompt)

    def test_empty_result_returns_clear_answer_without_calling_provider(self):
        stable, retrieved = sample_contexts()
        with patch("app.agents.response_analyzer.build_llm") as build_llm:
            analysis = analyze_query_result(
                "Ventas por categoría", sample_result([]), stable, retrieved
            )
        build_llm.assert_not_called()
        self.assertIn("no devolvió filas", analysis.answer)
        self.assertTrue(analysis.limitations)

    def test_single_row_is_marked_insufficient_for_trends(self):
        stable, retrieved = sample_contexts()
        llm, structured = mock_llm(AnalysisResult(answer="La fila muestra 12 ventas."))
        with patch("app.agents.response_analyzer.build_llm", return_value=llm):
            analysis = analyze_query_result(
                "Ventas por categoría", sample_result(), stable, retrieved
            )
        self.assertTrue(
            any("una fila" in item.lower() for item in analysis.limitations)
        )
        self.assertIn("No inventes", structured.invoke.call_args.args[0])

    def test_analyzer_rejects_chart_spec_with_missing_columns(self):
        stable, retrieved = sample_contexts()
        llm, _ = mock_llm(
            AnalysisResult(
                answer="No hay datos para ese gráfico.",
                chart_spec=ChartSpec(
                    chart_type="bar", x_column="missing", y_column="total"
                ),
            )
        )
        with patch("app.agents.response_analyzer.build_llm", return_value=llm):
            analysis = analyze_query_result(
                "Ventas", sample_result(), stable, retrieved
            )
        self.assertIsNone(analysis.chart_spec)
        self.assertTrue(
            any("columnas inexistentes" in item for item in analysis.limitations)
        )

    def test_truncated_and_bounded_inputs_are_reported_as_limitations(self):
        stable, retrieved = sample_contexts()
        result = sample_result(
            [{"category": f"Categoria {index}", "total": index} for index in range(3)]
        )
        result.metadata.truncated = True
        llm, structured = mock_llm(AnalysisResult(answer="Resumen de los datos."))
        with (
            patch("app.agents.response_analyzer.build_llm", return_value=llm),
            patch.object(settings, "response_analyzer_max_rows", 2),
        ):
            analysis = analyze_query_result("Resumen", result, stable, retrieved)
        self.assertTrue(any("truncó" in item for item in analysis.limitations))
        self.assertTrue(any("primeras 2" in item for item in analysis.limitations))
        self.assertEqual(len(result.rows), 3)
        self.assertIn('"rows_included": 2', structured.invoke.call_args.args[0])

    def test_provider_failure_falls_back_to_configured_provider(self):
        stable, retrieved = sample_contexts()
        failing_llm, _ = mock_llm(None)
        failing_llm.with_structured_output.return_value.invoke.side_effect = (
            RuntimeError("provider unavailable")
        )
        fallback_llm, _ = mock_llm(AnalysisResult(answer="Análisis de respaldo."))
        with (
            patch.object(settings, "llm_provider", "groq"),
            patch.object(settings, "llm_model", "primary"),
            patch.object(settings, "llm_fallback_provider", "gemini"),
            patch.object(settings, "llm_fallback_model", "fallback"),
            patch(
                "app.agents.response_analyzer.build_llm",
                side_effect=[failing_llm, fallback_llm],
            ) as build_llm,
        ):
            result = analyze_query_result("Ventas", sample_result(), stable, retrieved)
        self.assertEqual(result.answer, "Análisis de respaldo.")
        self.assertEqual(build_llm.call_count, 2)

    def test_invalid_or_blank_provider_output_raises_analyzer_error(self):
        stable, retrieved = sample_contexts()
        llm, _ = mock_llm({"answer": "   ", "limitations": []})
        with (
            patch.object(settings, "llm_provider", "groq"),
            patch.object(settings, "llm_model", "primary"),
            patch.object(settings, "llm_fallback_provider", None),
            patch.object(settings, "llm_fallback_model", None),
            patch("app.agents.response_analyzer.build_llm", return_value=llm),
            self.assertRaises(ResponseAnalyzerError),
        ):
            analyze_query_result("Ventas", sample_result(), stable, retrieved)

    def test_provider_output_must_match_analysis_result_contract(self):
        stable, retrieved = sample_contexts()
        llm, _ = mock_llm({"answer": "Resumen", "limitations": "not a list"})
        with (
            patch.object(settings, "llm_provider", "groq"),
            patch.object(settings, "llm_model", "primary"),
            patch.object(settings, "llm_fallback_provider", None),
            patch.object(settings, "llm_fallback_model", None),
            patch("app.agents.response_analyzer.build_llm", return_value=llm),
            self.assertRaises(ResponseAnalyzerError),
        ):
            analyze_query_result("Ventas", sample_result(), stable, retrieved)


class QueryServiceAnalyzerIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.stable, self.retrieved = sample_contexts()
        self.query_result = sample_result(
            [
                {"category": "Accesorios", "total": 12},
                {"category": "Audio", "total": 9},
            ]
        )

    def _agent_run(self, answer="Respuesta previa del agente."):
        return AgentRunResult(
            response=QueryResponse(
                question="Ventas",
                answer=answer,
                sql_query=self.query_result.executed_sql,
                success=True,
            ),
            query_result=self.query_result,
        )

    def test_service_uses_analyzer_as_the_single_final_answer(self):
        with (
            patch(
                "app.services.query_service.retrieve_context",
                return_value=self.retrieved,
            ),
            patch(
                "app.services.query_service.run_techstore_agent",
                return_value=self._agent_run(),
            ),
            patch(
                "app.services.query_service.analyze_query_result",
                return_value=AnalysisResult(
                    chart_spec=ChartSpec(
                        chart_type="bar", x_column="category", y_column="total"
                    ),
                    answer="El análisis final.",
                    limitations=["Se analizaron dos filas."],
                ),
            ) as analyze,
            patch(
                "app.services.query_service.render_chart", return_value="/charts/a.png"
            ) as render,
        ):
            response = process_query("Ventas", self.stable)

        self.assertEqual(
            response.answer,
            "El análisis final.\n\nLimitaciones:\n- Se analizaron dos filas.",
        )
        self.assertEqual(response.sql_query, self.query_result.executed_sql)
        self.assertEqual(response.chart_url, "/charts/a.png")
        self.assertEqual(
            response.chart_spec,
            ChartSpec(chart_type="bar", x_column="category", y_column="total"),
        )
        self.assertEqual(response.table_data.columns, self.query_result.columns)
        self.assertEqual(response.table_data.rows, self.query_result.rows)
        self.assertIsNone(response.analysis_error)
        analyze.assert_called_once_with(
            "Ventas", self.query_result, self.stable, self.retrieved
        )
        render.assert_called_once_with(
            self.query_result,
            ChartSpec(chart_type="bar", x_column="category", y_column="total"),
        )

    def test_renderer_failure_keeps_text_answer_and_sql_success(self):
        with (
            patch(
                "app.services.query_service.retrieve_context",
                return_value=self.retrieved,
            ),
            patch(
                "app.services.query_service.run_techstore_agent",
                return_value=self._agent_run(),
            ),
            patch(
                "app.services.query_service.analyze_query_result",
                return_value=AnalysisResult(
                    answer="Análisis válido.",
                    chart_spec=ChartSpec(
                        chart_type="bar", x_column="category", y_column="total"
                    ),
                ),
            ),
            patch(
                "app.services.query_service.render_chart",
                side_effect=RuntimeError("fallo del renderer"),
            ),
            self.assertLogs("app.services.query_service", level="ERROR"),
        ):
            response = process_query("Ventas", self.stable)

        self.assertEqual(response.answer, "Análisis válido.")
        self.assertTrue(response.success)
        self.assertIsNone(response.error)
        self.assertIsNone(response.analysis_error)
        self.assertIsNone(response.chart_url)

    def test_analyzer_error_keeps_agent_answer_and_is_not_sql_error(self):
        agent_run = self._agent_run()
        with (
            patch(
                "app.services.query_service.retrieve_context",
                return_value=self.retrieved,
            ),
            patch(
                "app.services.query_service.run_techstore_agent",
                return_value=agent_run,
            ),
            patch(
                "app.services.query_service.analyze_query_result",
                side_effect=ResponseAnalyzerError("proveedor no disponible"),
            ),
            self.assertLogs("app.services.query_service", level="ERROR"),
        ):
            response = process_query("Ventas", self.stable)

        self.assertEqual(response.answer, "Respuesta previa del agente.")
        self.assertTrue(response.success)
        self.assertIsNone(response.error)
        self.assertIn("análisis detallado", response.analysis_error)
        self.assertNotIn("proveedor no disponible", response.analysis_error)

    def test_service_skips_analyzer_when_agent_did_not_execute_sql(self):
        agent_run = AgentRunResult(
            response=QueryResponse(question="Ventas", answer="Necesito aclaración.")
        )
        with (
            patch(
                "app.services.query_service.retrieve_context",
                return_value=self.retrieved,
            ),
            patch(
                "app.services.query_service.run_techstore_agent",
                return_value=agent_run,
            ),
            patch("app.services.query_service.analyze_query_result") as analyze,
        ):
            response = process_query("Ventas", self.stable)
        self.assertEqual(response.answer, "Necesito aclaración.")
        analyze.assert_not_called()

    def test_parallel_service_calls_keep_analyzer_inputs_isolated(self):
        def run_agent(question, _stable, _retrieved):
            result = QueryResult(
                executed_sql="SELECT 1",
                columns=[QueryColumn(name="request")],
                rows=[{"request": question}],
            )
            return AgentRunResult(
                response=QueryResponse(question=question, answer="Agent"),
                query_result=result,
            )

        def analyze(question, result, _stable, _retrieved):
            self.assertEqual(question, result.rows[0]["request"])
            return AnalysisResult(answer=question)

        with (
            patch(
                "app.services.query_service.retrieve_context",
                return_value=self.retrieved,
            ),
            patch(
                "app.services.query_service.run_techstore_agent",
                side_effect=run_agent,
            ),
            patch(
                "app.services.query_service.analyze_query_result",
                side_effect=analyze,
            ),
            ThreadPoolExecutor(max_workers=4) as pool,
        ):
            responses = list(
                pool.map(
                    lambda question: process_query(question, self.stable),
                    ["consulta-a", "consulta-b", "consulta-c", "consulta-d"],
                )
            )
        self.assertEqual(
            [response.answer for response in responses],
            ["consulta-a", "consulta-b", "consulta-c", "consulta-d"],
        )


if __name__ == "__main__":
    unittest.main()
