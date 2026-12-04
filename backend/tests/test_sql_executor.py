import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

from langchain_community.agent_toolkits.sql.toolkit import SQLDatabaseToolkit

import app.agents.charts as charts_module
from app.agents.charts import generate_chart_for_query
from app.agents.sql_agent import (
    SQLDatabaseToolkitWithControlledQuery,
    run_techstore_agent,
)
from app.contracts.context import RetrievedContext, StableBusinessContext
from app.contracts.query import SQLPlan
from app.contracts.results import QueryColumn, QueryResult, QueryResultMetadata
from app.database import sql_executor
from app.database.sql_executor import (
    QueryExecutionTrace,
    SQLValidationError,
    bind_query_trace,
    execute_agent_sql,
    execute_sql_plan,
    reset_query_trace,
    validate_sql_plan,
)


class SQLValidationTests(unittest.TestCase):
    def test_accepts_authorized_select_and_cte_aliases(self):
        sql = (
            "WITH sales AS (SELECT product_id FROM gold.fact_sales) "
            "SELECT product_id FROM sales s"
        )
        self.assertEqual(validate_sql_plan(SQLPlan(proposed_sql=sql)), sql)

    def test_accepts_authorized_tables_in_nested_subqueries(self):
        sql = "SELECT f.product_id FROM gold.fact_sales f WHERE EXISTS "
        sql += "(SELECT 1 FROM gold.dim_product p WHERE p.product_id=f.product_id)"
        self.assertEqual(validate_sql_plan(SQLPlan(proposed_sql=sql)), sql)

    def test_rejects_invalid_syntax_and_multiple_statements(self):
        for sql in (
            "SELECT FROM",
            "SELECT 1; SELECT 2",
            "SELECT 1; DROP TABLE gold.fact_sales",
        ):
            with self.subTest(sql=sql), self.assertRaises(SQLValidationError):
                validate_sql_plan(SQLPlan(proposed_sql=sql))

    def test_rejects_write_operations_and_side_effects_inside_ctes(self):
        for sql in (
            "DELETE FROM gold.fact_sales RETURNING *",
            "WITH removed AS (DELETE FROM gold.fact_sales RETURNING *) "
            "SELECT * FROM removed",
            "WITH changed AS (UPDATE gold.fact_sales SET product_id=1 RETURNING *) "
            "SELECT * FROM changed",
            "SELECT nextval('sequence_name')",
            "SELECT * FROM gold.fact_sales FOR UPDATE",
        ):
            with self.subTest(sql=sql), self.assertRaises(SQLValidationError):
                validate_sql_plan(SQLPlan(proposed_sql=sql))

    def test_rejects_unauthorized_tables_in_ctes_subqueries_and_schemas(self):
        for sql in (
            "SELECT * FROM private.customers",
            "SELECT * FROM gold.secret_table",
            "WITH x AS (SELECT * FROM gold.secret_table) SELECT * FROM x",
            "SELECT * FROM gold.fact_sales WHERE EXISTS (SELECT 1 FROM public.users)",
        ):
            with self.subTest(sql=sql), self.assertRaises(SQLValidationError):
                validate_sql_plan(SQLPlan(proposed_sql=sql))

    def test_rejects_unknown_user_functions_but_allows_analytics_functions(self):
        with self.assertRaises(SQLValidationError):
            validate_sql_plan(SQLPlan(proposed_sql="SELECT custom_function(1)"))
        validate_sql_plan(
            SQLPlan(
                proposed_sql=(
                    "SELECT date_trunc('month', CURRENT_DATE), "
                    "COUNT(*), COALESCE(SUM(1), 0)"
                )
            )
        )


class SQLExecutionTests(unittest.TestCase):
    def test_applies_read_only_timeout_and_fetch_limit_without_rewriting_sql(self):
        rows = [
            {"product_id": 1},
            {"product_id": 2},
            {"product_id": 3},
        ]
        result_proxy = Mock()
        result_proxy.keys.return_value = ["product_id"]
        result_proxy.mappings.return_value.fetchmany.return_value = rows
        connection = Mock()
        connection.begin.return_value = Mock()
        connection.scalar.return_value = "techstore_agent"
        connection.execute.return_value = result_proxy
        engine = Mock()
        connection_context = MagicMock()
        connection_context.__enter__.return_value = connection
        connection_context.__exit__.return_value = False
        engine.connect.return_value = connection_context
        sql = "SELECT product_id FROM gold.dim_product ORDER BY product_id"

        with (
            patch.object(sql_executor, "get_engine", return_value=engine),
            patch.object(sql_executor.settings, "sql_max_rows", 2),
            patch.object(sql_executor.settings, "sql_statement_timeout_ms", 2500),
        ):
            result = execute_sql_plan(SQLPlan(proposed_sql=sql))

        self.assertEqual(result.executed_sql, sql)
        self.assertEqual(result.rows, rows[:2])
        self.assertTrue(result.metadata.truncated)
        result_proxy.mappings.return_value.fetchmany.assert_called_once_with(3)
        self.assertEqual(connection.execute.call_args.args[0].text, sql)
        self.assertEqual(
            [call.args[0] for call in connection.exec_driver_sql.call_args_list],
            [
                "SET TRANSACTION READ ONLY",
                "SET LOCAL statement_timeout = '2500ms'",
                "SET LOCAL search_path TO pg_catalog, gold",
            ],
        )
        connection.begin.return_value.commit.assert_called_once()

    def test_database_error_rolls_back_and_propagates(self):
        connection = Mock()
        transaction = connection.begin.return_value
        connection.scalar.return_value = "techstore_agent"
        connection.execute.side_effect = RuntimeError("db unavailable")
        engine = Mock()
        connection_context = MagicMock()
        connection_context.__enter__.return_value = connection
        connection_context.__exit__.return_value = False
        engine.connect.return_value = connection_context
        with patch.object(sql_executor, "get_engine", return_value=engine):
            with self.assertRaisesRegex(RuntimeError, "db unavailable"):
                execute_sql_plan(SQLPlan(proposed_sql="SELECT * FROM gold.dim_product"))
        transaction.rollback.assert_called_once()

    def test_refuses_database_url_authenticated_as_another_role(self):
        connection = Mock()
        transaction = connection.begin.return_value
        connection.scalar.return_value = "postgres"
        engine = Mock()
        connection_context = MagicMock()
        connection_context.__enter__.return_value = connection
        connection_context.__exit__.return_value = False
        engine.connect.return_value = connection_context
        with patch.object(sql_executor, "get_engine", return_value=engine):
            with self.assertRaisesRegex(PermissionError, "techstore_agent"):
                execute_sql_plan(SQLPlan(proposed_sql="SELECT * FROM gold.dim_product"))
        connection.execute.assert_not_called()
        transaction.rollback.assert_called_once()

    def test_rejected_sql_can_be_retried_only_up_to_configured_limit(self):
        trace = QueryExecutionTrace()
        token = bind_query_trace(trace)
        try:
            with (
                patch.object(sql_executor.settings, "sql_max_rejected_attempts", 2),
                patch.object(
                    sql_executor,
                    "execute_sql_plan",
                    side_effect=SQLValidationError("solo lectura"),
                ) as run_sql,
            ):
                first = execute_agent_sql("SELECT * FROM gold.dim_product")
                second = execute_agent_sql("SELECT * FROM gold.dim_product")
                third = execute_agent_sql("SELECT * FROM gold.dim_product")
            self.assertIn("Corrige", first)
            self.assertIn("Corrige", second)
            self.assertIn("limite", third)
            self.assertEqual(run_sql.call_count, 2)
            self.assertEqual(len(trace.plans), 3)
        finally:
            reset_query_trace(token)

    def test_execution_trace_isolated_between_parallel_requests(self):
        def request(query):
            trace = QueryExecutionTrace()
            token = bind_query_trace(trace)
            try:
                with patch.object(
                    sql_executor,
                    "execute_sql_plan",
                    side_effect=lambda plan: QueryResult(
                        executed_sql=plan.proposed_sql,
                        columns=[QueryColumn(name="answer")],
                        rows=[{"answer": query}],
                    ),
                ):
                    execute_agent_sql(f"SELECT '{query}' AS answer")
                return trace
            finally:
                reset_query_trace(token)

        with ThreadPoolExecutor(max_workers=2) as pool:
            traces = list(pool.map(request, ["uno", "dos"]))
        self.assertEqual(
            [trace.latest_result.rows[0]["answer"] for trace in traces],
            ["uno", "dos"],
        )
        self.assertIsNot(traces[0], traces[1])


class AgentAndChartsIntegrationTests(unittest.TestCase):
    def test_toolkit_keeps_exploration_checker_and_replaces_execution_tool(self):
        toolkit = SQLDatabaseToolkitWithControlledQuery.model_construct(
            db=Mock(), llm=Mock()
        )
        stock_tools = [
            SimpleNamespace(name=name)
            for name in (
                "sql_db_query",
                "sql_db_list_tables",
                "sql_db_schema",
                "sql_db_query_checker",
            )
        ]
        with patch.object(SQLDatabaseToolkit, "get_tools", return_value=stock_tools):
            tools = toolkit.get_tools()
        names = [tool.name for tool in tools]
        self.assertIn("sql_db_list_tables", names)
        self.assertIn("sql_db_schema", names)
        self.assertIn("sql_db_query_checker", names)
        self.assertEqual(names.count("sql_db_query"), 1)
        self.assertIs(tools[names.index("sql_db_query")].func, execute_agent_sql)

    def test_agent_receives_rejection_retries_and_returns_its_natural_answer(self):
        sql = "SELECT product_id FROM gold.dim_product"
        query_result = QueryResult(
            executed_sql=sql,
            columns=[QueryColumn(name="product_id")],
            rows=[{"product_id": 42}],
        )
        action = Mock(tool="sql_db_query", tool_input={"query": sql})

        class RetryingExecutor:
            def invoke(self, *_args, **_kwargs):
                rejected = execute_agent_sql(sql)
                accepted = execute_agent_sql(sql)
                self.assertion = rejected
                self.observation = accepted
                return {
                    "output": "La respuesta natural del agente.",
                    "intermediate_steps": [(action, rejected), (action, accepted)],
                }

        executor = RetryingExecutor()
        with (
            patch("app.agents.sql_agent.get_agent_executor", return_value=executor),
            patch(
                "app.database.sql_executor.execute_sql_plan",
                side_effect=[SQLValidationError("consulta corregible"), query_result],
            ),
            patch(
                "app.agents.sql_agent.generate_chart_for_query", return_value=None
            ) as chart,
        ):
            response = run_techstore_agent(
                "cuantos productos?",
                StableBusinessContext(content="CAG", version="v1"),
                RetrievedContext(),
            )

        self.assertIn("Corrige", executor.assertion)
        self.assertIn('"product_id":42', executor.observation)
        self.assertEqual(response.response.answer, "La respuesta natural del agente.")
        self.assertEqual(response.response.sql_query, sql)
        chart.assert_called_once_with("cuantos productos?", query_result)

    def test_charts_uses_supplied_result_and_does_not_execute_sql(self):
        query_result = QueryResult(
            executed_sql="SELECT category, total FROM gold.fact_sales",
            columns=[QueryColumn(name="category"), QueryColumn(name="total")],
            rows=[{"category": "A", "total": 2}, {"category": "B", "total": 4}],
            metadata=QueryResultMetadata(row_count=2),
        )
        decision = Mock(recommended=True)
        with (
            patch("app.agents.charts._decide_chart", return_value=decision) as decide,
            patch(
                "app.agents.charts._render_chart", return_value="/charts/a.png"
            ) as render,
            patch("app.database.sql_executor.get_engine", side_effect=AssertionError),
        ):
            chart_url = generate_chart_for_query("ventas", query_result)
        self.assertEqual(chart_url, "/charts/a.png")
        self.assertFalse(hasattr(charts_module, "get_engine"))
        self.assertFalse(hasattr(charts_module, "_fetch_sql_data"))
        decide.assert_called_once_with(
            "ventas",
            ["category", "total"],
            [("A", 2), ("B", 4)],
            ["bar", "line", "pie", "histogram", "boxplot", "scatter"],
        )
        render.assert_called_once_with(
            decision, ["category", "total"], [("A", 2), ("B", 4)]
        )


if __name__ == "__main__":
    unittest.main()
