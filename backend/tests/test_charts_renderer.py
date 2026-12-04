import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app.agents.charts as charts
from app.contracts.results import QueryColumn, QueryResult
from app.contracts.visualization import ChartSpec


def chart_result(rows=None):
    return QueryResult(
        executed_sql="SELECT category, total, score, count FROM gold.fact_sales",
        columns=[
            QueryColumn(name="category"),
            QueryColumn(name="total"),
            QueryColumn(name="score"),
            QueryColumn(name="count"),
        ],
        rows=rows
        if rows is not None
        else [
            {"category": "A", "total": 4, "score": 1, "count": 3},
            {"category": "B", "total": 2, "score": 2, "count": 6},
            {"category": "C", "total": 3, "score": 3, "count": 5},
        ],
    )


class ChartRendererTests(unittest.TestCase):
    def test_renders_every_supported_chart_type_from_validated_spec(self):
        result = chart_result()
        original_data = result.model_dump(mode="json")
        specs = [
            ChartSpec(chart_type="bar", x_column="category", y_column="total"),
            ChartSpec(chart_type="line", x_column="category", y_column="total"),
            ChartSpec(chart_type="pie", x_column="category", y_column="total"),
            ChartSpec(chart_type="scatter", x_column="score", y_column="count"),
            ChartSpec(chart_type="histogram", y_column="total"),
            ChartSpec(chart_type="boxplot", y_column="total"),
        ]

        with tempfile.TemporaryDirectory() as directory:
            with patch.object(charts, "CHARTS_DIR", Path(directory)):
                for spec in specs:
                    with self.subTest(chart_type=spec.chart_type):
                        chart_url = charts.render_chart(result, spec)
                        self.assertIsNotNone(chart_url)
                        image_path = Path(directory) / chart_url.rsplit("/", 1)[1]
                        self.assertTrue(image_path.is_file())

        self.assertEqual(result.model_dump(mode="json"), original_data)

    def test_empty_results_missing_columns_and_incompatible_values_return_none(self):
        spec = ChartSpec(chart_type="bar", x_column="category", y_column="total")
        self.assertIsNone(charts.render_chart(chart_result([]), spec))

        missing_column_result = QueryResult(
            executed_sql="SELECT category FROM gold.fact_sales",
            columns=[QueryColumn(name="category")],
            rows=[{"category": "A"}, {"category": "B"}],
        )
        self.assertIsNone(charts.render_chart(missing_column_result, spec))

        incompatible_result = chart_result(
            [
                {"category": "A", "total": "high", "score": 1, "count": 3},
                {"category": "B", "total": "low", "score": 2, "count": 6},
            ]
        )
        self.assertIsNone(charts.render_chart(incompatible_result, spec))

    def test_absent_or_invalid_chart_decision_does_not_render(self):
        result = chart_result()
        self.assertIsNone(charts.render_chart(result, None))
        self.assertIsNone(
            charts.render_chart(
                result,
                {"chart_type": "bar", "x_column": "missing", "y_column": "total"},
            )
        )

    def test_renderer_error_is_logged_and_returns_no_chart(self):
        spec = ChartSpec(chart_type="bar", x_column="category", y_column="total")
        with (
            patch(
                "app.agents.charts.plt.subplots",
                side_effect=RuntimeError("render error"),
            ),
            self.assertLogs("app.agents.charts", level="ERROR"),
        ):
            result = charts.render_chart(chart_result(), spec)
        self.assertIsNone(result)

    def test_renderer_has_no_llm_or_database_dependencies(self):
        self.assertFalse(hasattr(charts, "build_llm"))
        self.assertFalse(hasattr(charts, "get_engine"))


if __name__ == "__main__":
    unittest.main()
