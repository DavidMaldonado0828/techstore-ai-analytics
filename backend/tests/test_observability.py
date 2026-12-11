import asyncio
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4

from fastapi.testclient import TestClient

from app.agents.callbacks import AgentTelemetryCallback
from app.agents.sql_agent import run_techstore_agent
from app.contracts.context import RetrievedContext, StableBusinessContext
from app.core.config import LLMTokenPricing, settings
from app.core.observability import (
    RequestObservation,
    bind_request,
    current_observation,
    measure,
    record_sql_attempt,
    record_sql_rejection,
    record_sql_result,
    reset_request,
)
from app.main import app
from app.schema.query import QueryResponse


class RequestObservationTests(unittest.TestCase):
    def test_measurement_and_llm_callback_record_metrics(self):
        observation = RequestObservation(request_id="req-measured")
        token = bind_request(observation)
        try:
            with measure("rag"):
                pass
            callback = AgentTelemetryCallback(component="sql_agent")
            run_id = uuid4()
            callback.on_llm_start(
                {"name": "provider-model"},
                [],
                invocation_params={"model": "m1"},
                run_id=run_id,
            )
            callback.on_llm_end(
                SimpleNamespace(
                    llm_output={
                        "token_usage": {"prompt_tokens": 12, "completion_tokens": 5}
                    },
                    generations=[],
                ),
                run_id=run_id,
            )
            record_sql_attempt()
            record_sql_attempt()
            record_sql_rejection()
            record_sql_result(row_count=4, truncated=True)
            metrics = observation.snapshot()
        finally:
            reset_request(token)

        self.assertEqual(metrics.request_id, "req-measured")
        self.assertIsNotNone(metrics.rag_ms)
        self.assertGreaterEqual(metrics.rag_ms, 0)
        self.assertEqual(metrics.llm_calls, 1)
        self.assertEqual(metrics.llm_models, ["m1"])
        self.assertEqual(metrics.input_tokens, 12)
        self.assertEqual(metrics.output_tokens, 5)
        self.assertEqual(metrics.total_tokens, 17)
        self.assertEqual(metrics.llm_by_component["sql_agent"].calls, 1)
        self.assertEqual(metrics.llm_by_component["sql_agent"].input_tokens, 12)
        self.assertTrue(metrics.llm_call_details[0].usage_available)
        self.assertEqual(metrics.sql_attempts, 2)
        self.assertEqual(metrics.sql_rejections, 1)
        self.assertEqual(metrics.sql_rows, 4)
        self.assertTrue(metrics.sql_truncated)

    def test_llm_provider_failures_are_counted_by_component(self):
        observation = RequestObservation(request_id="req-llm-error")
        token = bind_request(observation)
        try:
            callback = AgentTelemetryCallback(component="response_analyzer")
            callback.on_llm_start(
                {"id": ["langchain_google_genai", "ChatGoogleGenerativeAI"]},
                [],
                invocation_params={"model": "gemini-3.5-flash-lite"},
                run_id="failed-call",
            )
            callback.on_llm_error(RuntimeError("private error"), run_id="failed-call")
            metrics = observation.snapshot()
        finally:
            reset_request(token)

        self.assertEqual(metrics.llm_errors, 1)
        self.assertEqual(metrics.errors_by_component, {"llm_provider": 1})
        self.assertEqual(metrics.llm_by_component["response_analyzer"].errors, 1)
        self.assertEqual(metrics.llm_call_details[0].provider, "gemini")
        self.assertFalse(metrics.llm_call_details[0].usage_available)
        self.assertIsNone(metrics.llm_call_details[0].input_tokens)

    def test_estimated_cost_requires_model_specific_pricing_and_reliable_usage(self):
        observation = RequestObservation(request_id="req-cost")
        token = bind_request(observation)
        pricing = LLMTokenPricing(
            input_usd_per_million=Decimal("0.10"),
            output_usd_per_million=Decimal("0.20"),
        )
        try:
            with patch.object(
                settings,
                "LLM_TOKEN_PRICING",
                {"groq/openai/gpt-oss-120b": pricing},
            ):
                callback = AgentTelemetryCallback(component="sql_agent")
                callback.on_llm_start(
                    {"id": ["langchain_groq", "ChatGroq"]},
                    [],
                    invocation_params={"model": "openai/gpt-oss-120b"},
                    run_id="priced-call",
                )
                callback.on_llm_end(
                    SimpleNamespace(
                        llm_output={
                            "token_usage": {
                                "prompt_tokens": 1_000_000,
                                "completion_tokens": 1_000_000,
                                "total_tokens": 2_000_000,
                            }
                        },
                        generations=[],
                    ),
                    run_id="priced-call",
                )
                metrics = observation.snapshot()
        finally:
            reset_request(token)

        self.assertEqual(metrics.llm_call_details[0].provider, "groq")
        self.assertEqual(metrics.llm_call_details[0].model, "openai/gpt-oss-120b")
        self.assertAlmostEqual(metrics.llm_call_details[0].estimated_cost_usd, 0.3)
        self.assertAlmostEqual(metrics.estimated_cost_usd, 0.3)

    def test_missing_usage_metadata_does_not_become_zero_token_consumption(self):
        observation = RequestObservation(request_id="req-no-usage")
        token = bind_request(observation)
        try:
            callback = AgentTelemetryCallback(component="sql_agent")
            callback.on_llm_start(
                {"id": ["langchain_groq", "ChatGroq"]},
                [],
                invocation_params={"model": "openai/gpt-oss-120b"},
                run_id="no-usage",
            )
            callback.on_llm_end(
                SimpleNamespace(llm_output={}, generations=[]), run_id="no-usage"
            )
            metrics = observation.snapshot()
        finally:
            reset_request(token)

        self.assertEqual(metrics.llm_calls, 1)
        self.assertIsNone(metrics.input_tokens)
        self.assertIsNone(metrics.output_tokens)
        self.assertIsNone(metrics.total_tokens)
        self.assertFalse(metrics.llm_call_details[0].usage_available)
        self.assertIsNone(metrics.estimated_cost_usd)

    def test_cost_uses_configured_cached_and_reasoning_rates(self):
        observation = RequestObservation(request_id="req-cache-cost")
        token = bind_request(observation)
        pricing = LLMTokenPricing(
            input_usd_per_million=Decimal("1"),
            output_usd_per_million=Decimal("2"),
            cached_input_usd_per_million=Decimal("0.5"),
            reasoning_usd_per_million=Decimal("3"),
        )
        try:
            with patch.object(
                settings, "LLM_TOKEN_PRICING", {"gemini/model-x": pricing}
            ):
                callback = AgentTelemetryCallback(component="response_analyzer")
                callback.on_llm_start(
                    {"id": ["langchain_google_genai", "ChatGoogleGenerativeAI"]},
                    [],
                    invocation_params={"model": "model-x"},
                    run_id="cached-reasoning-call",
                )
                callback.on_llm_end(
                    SimpleNamespace(
                        llm_output={},
                        generations=[
                            [
                                SimpleNamespace(
                                    message=SimpleNamespace(
                                        usage_metadata={
                                            "input_tokens": 100,
                                            "output_tokens": 100,
                                            "total_tokens": 200,
                                            "input_token_details": {"cache_read": 20},
                                            "output_token_details": {"reasoning": 10},
                                        }
                                    )
                                )
                            ]
                        ],
                    ),
                    run_id="cached-reasoning-call",
                )
                metrics = observation.snapshot()
        finally:
            reset_request(token)

        self.assertEqual(metrics.llm_call_details[0].cached_input_tokens, 20)
        self.assertEqual(metrics.llm_call_details[0].reasoning_tokens, 10)
        self.assertAlmostEqual(metrics.estimated_cost_usd, 0.0003)

    def test_cost_is_unavailable_when_reliable_tokens_have_no_configured_rate(self):
        observation = RequestObservation(request_id="req-unpriced")
        token = bind_request(observation)
        try:
            with patch.object(settings, "LLM_TOKEN_PRICING", {}):
                callback = AgentTelemetryCallback(component="sql_agent")
                callback.on_llm_start(
                    {"id": ["langchain_groq", "ChatGroq"]},
                    [],
                    invocation_params={"model": "openai/gpt-oss-120b"},
                    run_id="unpriced-call",
                )
                callback.on_llm_end(
                    SimpleNamespace(
                        llm_output={
                            "token_usage": {"prompt_tokens": 20, "completion_tokens": 4}
                        },
                        generations=[],
                    ),
                    run_id="unpriced-call",
                )
                metrics = observation.snapshot()
        finally:
            reset_request(token)

        self.assertTrue(metrics.llm_call_details[0].usage_available)
        self.assertEqual(metrics.input_tokens, 20)
        self.assertEqual(metrics.output_tokens, 4)
        self.assertIsNone(metrics.llm_call_details[0].estimated_cost_usd)
        self.assertIsNone(metrics.estimated_cost_usd)

    def test_component_errors_are_counted_without_cross_request_leakage(self):
        def run(request_id):
            observation = RequestObservation(request_id=request_id)
            token = bind_request(observation)
            try:
                try:
                    with measure("analyzer"):
                        raise RuntimeError("private provider response")
                except RuntimeError:
                    pass
                return observation.snapshot()
            finally:
                reset_request(token)

        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = list(pool.map(run, ["req-a", "req-b"]))

        self.assertEqual(first.errors_by_component, {"analyzer": 1})
        self.assertEqual(second.errors_by_component, {"analyzer": 1})
        self.assertNotEqual(first.request_id, second.request_id)

    def test_context_is_isolated_between_async_tasks(self):
        async def run(request_id):
            observation = RequestObservation(request_id=request_id)
            token = bind_request(observation)
            try:
                await asyncio.sleep(0)
                return current_observation().request_id
            finally:
                reset_request(token)

        async def gather_ids():
            return await asyncio.gather(run("async-a"), run("async-b"))

        self.assertEqual(asyncio.run(gather_ids()), ["async-a", "async-b"])


class RequestMiddlewareTests(unittest.TestCase):
    @contextmanager
    def _client(self, process_query):
        stable_context = object()
        with (
            patch("app.main.load_stable_business_context", return_value=stable_context),
            patch("app.api.routes.queries.process_query", side_effect=process_query),
        ):
            client = TestClient(app)
            with client:
                yield client

    def test_request_id_is_returned_and_attached_to_query_metrics(self):
        def process(question, _context):
            return QueryResponse(question=question, answer="Respuesta")

        with (
            self._client(process) as client,
        ):
            response = client.post("/api/v1/queries", json={"question": "ventas"})

        self.assertEqual(response.status_code, 200)
        request_id = response.headers["X-Request-ID"]
        self.assertTrue(request_id)
        self.assertEqual(response.json()["metrics"]["request_id"], request_id)

    def test_sql_unavailable_maps_to_503_without_internal_details(self):
        def process(question, _context):
            return QueryResponse(
                question=question,
                answer="No fue posible consultar la base de datos en este momento.",
                success=False,
                error="La base de datos no está disponible.",
                error_code="sql_unavailable",
            )

        with (
            self._client(process) as client,
        ):
            response = client.post("/api/v1/queries", json={"question": "ventas"})

        self.assertEqual(response.status_code, 503)
        self.assertNotIn("postgres://", response.text)
        self.assertNotIn("traceback", response.text.lower())
        self.assertEqual(
            response.json()["metrics"]["request_id"], response.headers["X-Request-ID"]
        )

    def test_agent_error_maps_to_500_without_internal_details(self):
        def process(question, _context):
            return QueryResponse(
                question=question,
                answer="No fue posible completar la consulta en este momento.",
                success=False,
                error="El agente no pudo completar la consulta.",
                error_code="agent_error",
            )

        with self._client(process) as client:
            response = client.post("/api/v1/queries", json={"question": "ventas"})

        self.assertEqual(response.status_code, 500)
        self.assertNotIn("API key", response.text)
        self.assertNotIn("traceback", response.text.lower())

    def test_cors_exposes_request_id_header(self):
        with self._client(
            lambda *_: QueryResponse(question="ventas", answer="ok")
        ) as client:
            response = client.get(
                "/",
                headers={"Origin": "http://localhost:3000"},
            )

        self.assertEqual(response.status_code, 200)
        exposed = response.headers.get("access-control-expose-headers", "")
        self.assertIn("X-Request-ID", exposed)
        self.assertTrue(response.headers.get("X-Request-ID"))

    def test_health_database_failure_is_503_and_does_not_leak_error(self):
        with self._client(
            lambda *_: QueryResponse(question="ventas", answer="ok")
        ) as client:
            with patch(
                "app.api.routes.health.test_connection",
                side_effect=RuntimeError("postgres://user:secret@neon/db"),
            ):
                response = client.get("/api/v1/health")

        self.assertEqual(response.status_code, 503)
        self.assertNotIn("secret", response.text)
        self.assertNotIn("postgres://", response.text)
        self.assertTrue(response.headers.get("X-Request-ID"))
        self.assertEqual(
            response.json()["database"]["error"], "Database check unavailable"
        )

    def test_agent_producer_distinguishes_neon_errors_from_other_failures(self):
        from sqlalchemy.exc import OperationalError

        context = StableBusinessContext(
            content="Reglas de negocio.", version="v1", source="business_rules.md"
        )
        retrieved = RetrievedContext()
        sql_error = OperationalError(
            "SELECT 1", {}, RuntimeError("postgres://user:secret@neon/db")
        )
        with patch("app.agents.sql_agent.get_agent_executor", side_effect=sql_error):
            database_failure = run_techstore_agent("ventas", context, retrieved)
        with patch(
            "app.agents.sql_agent.get_agent_executor",
            side_effect=RuntimeError("provider failure with private details"),
        ):
            agent_failure = run_techstore_agent("ventas", context, retrieved)
        executor = Mock()
        executor.invoke.return_value = {
            "output": "No se obtuvo información.",
            "intermediate_steps": [
                (
                    SimpleNamespace(tool="sql_db_query"),
                    "Error de ejecución SQL (OperationalError). Revisa la consulta.",
                )
            ],
        }
        with patch("app.agents.sql_agent.get_agent_executor", return_value=executor):
            tool_database_failure = run_techstore_agent("ventas", context, retrieved)

        self.assertEqual(database_failure.response.error_code, "sql_unavailable")
        self.assertEqual(agent_failure.response.error_code, "agent_error")
        self.assertEqual(tool_database_failure.response.error_code, "sql_unavailable")
        for response in (
            database_failure.response,
            agent_failure.response,
            tool_database_failure.response,
        ):
            self.assertNotIn("secret", response.error or "")
            self.assertNotIn("private details", response.error or "")

    def test_unhandled_error_returns_safe_response_with_request_id(self):
        def process(_question, _context):
            raise RuntimeError("postgres://user:secret@host/db")

        with (
            self._client(process) as client,
            self.assertLogs("app.main", level="ERROR") as captured,
        ):
            response = client.post("/api/v1/queries", json={"question": "ventas"})

        self.assertEqual(response.status_code, 500)
        self.assertNotIn("secret", response.text)
        self.assertNotIn("postgres://", response.text)
        self.assertNotIn("secret", "\n".join(captured.output))
        self.assertEqual(
            captured.records[0].request_id, response.headers["X-Request-ID"]
        )
        self.assertIn(response.headers["X-Request-ID"], "\n".join(captured.output))
        self.assertEqual(
            response.json()["request_id"], response.headers["X-Request-ID"]
        )


if __name__ == "__main__":
    unittest.main()
