import unittest
from datetime import date, datetime, timezone
from decimal import Decimal

from pydantic import ValidationError

from app.contracts.context import (
    RetrievedContext,
    RetrievedContextItem,
    StableBusinessContext,
)
from app.contracts.query import SQLPlan
from app.contracts.results import AnalysisResult, QueryColumn, QueryResult
from app.contracts.visualization import ChartDecision, ChartSpec
from app.schema.query import AgentStep, QueryRequest, QueryResponse


class ContextContractTests(unittest.TestCase):
    def test_retrieved_context_accepts_items_and_empty_list(self):
        context = RetrievedContext(
            items=[
                RetrievedContextItem(
                    content="Definición de venta",
                    source="docs/glossary.md",
                    metadata={"type": "documentation", "page": 2},
                )
            ]
        )
        self.assertEqual(context.items[0].source, "docs/glossary.md")
        self.assertEqual(RetrievedContext().items, [])

    def test_retrieved_context_item_requires_content_and_source(self):
        with self.assertRaises(ValidationError):
            RetrievedContextItem(metadata={})

    def test_stable_business_context_optional_source(self):
        context = StableBusinessContext(content="Reglas", version="v1")
        self.assertIsNone(context.source)
        with self.assertRaises(ValidationError):
            StableBusinessContext(content="Reglas")


class QueryContractTests(unittest.TestCase):
    def test_sql_plan_separates_proposal_from_results(self):
        plan = SQLPlan(proposed_sql="SELECT 1", parameters={"limit": 1})
        self.assertEqual(plan.proposed_sql, "SELECT 1")
        self.assertIsNone(plan.explanation)
        self.assertFalse(hasattr(plan, "rows"))

    def test_sql_plan_requires_proposed_sql(self):
        with self.assertRaises(ValidationError):
            SQLPlan()


class QueryResultContractTests(unittest.TestCase):
    def test_empty_rows_are_valid(self):
        result = QueryResult(executed_sql="SELECT 1", columns=[])
        self.assertEqual(result.rows, [])
        self.assertEqual(result.metadata.row_count, None)

    def test_database_scalars_become_json_friendly(self):
        result = QueryResult(
            executed_sql="SELECT values",
            columns=[QueryColumn(name="amount"), QueryColumn(name="created_at")],
            rows=[
                {
                    "amount": Decimal("123.4500"),
                    "created_at": datetime(2026, 12, 4, 10, tzinfo=timezone.utc),
                    "business_date": date(2026, 12, 4),
                    "missing": None,
                }
            ],
        )
        serialized = result.model_dump(mode="json")
        self.assertEqual(serialized["rows"][0]["amount"], "123.4500")
        self.assertEqual(
            serialized["rows"][0]["created_at"], "2026-12-04T10:00:00+00:00"
        )
        self.assertEqual(serialized["rows"][0]["business_date"], "2026-12-04")
        self.assertIsNone(serialized["rows"][0]["missing"])

    def test_rows_must_be_structured_mappings(self):
        with self.assertRaises(ValidationError):
            QueryResult(executed_sql="SELECT 1", rows=[(1,)])


class VisualizationContractTests(unittest.TestCase):
    def test_chart_spec_accepts_supported_type_and_public_field_names(self):
        spec = ChartSpec(
            chart_type="bar",
            x_column="category",
            y_column="revenue",
            title="Ingresos",
        )
        self.assertEqual(spec.x_column, "category")
        self.assertEqual(spec.model_dump(by_alias=True)["x_col"], "category")

    def test_chart_spec_rejects_unsupported_type(self):
        with self.assertRaises(ValidationError):
            ChartSpec(chart_type="heatmap")

    def test_chart_spec_requires_columns_appropriate_to_chart_type(self):
        with self.assertRaises(ValidationError):
            ChartSpec(chart_type="bar", y_column="revenue")
        with self.assertRaises(ValidationError):
            ChartSpec(chart_type="histogram")

    def test_chart_decision_remains_compatible_with_existing_renderer(self):
        decision = ChartDecision(
            recommended=True,
            chart_type="line",
            x_col="month",
            y_col="revenue",
        )
        self.assertEqual(decision.x_col, "month")
        self.assertEqual(decision.x_column, "month")

    def test_chart_decision_keeps_current_default_column_fallback(self):
        decision = ChartDecision(recommended=True, chart_type="bar")
        self.assertIsNone(decision.x_column)

    def test_analysis_result_defaults_and_optional_chart(self):
        analysis = AnalysisResult(answer="Resumen")
        self.assertEqual(analysis.limitations, [])
        self.assertIsNone(analysis.chart_spec)


class ExistingApiSchemaCompatibilityTests(unittest.TestCase):
    def test_query_request_keeps_whitespace_normalization_and_limits(self):
        request = QueryRequest(question="  ventas por mes  ")
        self.assertEqual(request.question, "ventas por mes")
        with self.assertRaises(ValidationError):
            QueryRequest(question="ok")

    def test_query_response_and_agent_step_keep_existing_shape(self):
        response = QueryResponse(question="ventas", answer="Resumen")
        step = AgentStep(step_number=1, action="sql_db_query", action_input={})
        self.assertEqual(response.steps, [])
        self.assertTrue(response.success)
        self.assertEqual(step.action, "sql_db_query")


if __name__ == "__main__":
    unittest.main()
