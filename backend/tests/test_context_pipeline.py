import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from pydantic import ValidationError

from app.agents.prompts import TECHSTORE_SYSTEM_PROMPT, format_retrieved_context
from app.agents.sql_agent import AgentRunResult, run_techstore_agent
from app.context.business_context import (
    STABLE_RULE_IDS,
    load_stable_business_context,
)
from app.contracts.context import (
    RetrievedContext,
    RetrievedContextItem,
    StableBusinessContext,
)
from app.rag.ingest import build_documents
from app.rag.retriever import retrieve_context
from app.schema.query import QueryResponse
from app.services.query_service import process_query


class StableBusinessContextTests(unittest.TestCase):
    def test_loader_builds_versioned_context_from_selected_source_sections(self):
        context = load_stable_business_context()
        self.assertEqual(context.source, "docs/business_rules.md")
        self.assertEqual(len(context.version), 16)
        for rule_id in STABLE_RULE_IDS:
            self.assertIn(rule_id, context.content)
        self.assertNotIn("BR-090", context.content)

    def test_invalid_or_empty_source_fails_explicitly(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "business_rules.md"
            with self.assertRaisesRegex(RuntimeError, "(?i)no existe"):
                load_stable_business_context(source)

            source.write_text("  ", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "está vacía"):
                load_stable_business_context(source)

            source.write_text("# Sin reglas seleccionadas\n", encoding="utf-8")
            with self.assertRaisesRegex(RuntimeError, "no contiene"):
                load_stable_business_context(source)

    def test_context_is_immutable_for_shared_requests(self):
        context = StableBusinessContext(content="Reglas estables", version="v1")
        with self.assertRaises(ValidationError):
            context.content = "reglas alteradas"
        self.assertEqual(context.content, "Reglas estables")


class RetrievedContextTests(unittest.TestCase):
    def test_retriever_preserves_each_fragment_and_calls_vector_search_per_question(
        self,
    ):
        documents = [
            SimpleNamespace(
                page_content="  Definición de venta  ",
                metadata={"source": "docs/glossary.md", "type": "documentation"},
            ),
            SimpleNamespace(
                page_content="Regla de ejemplo",
                metadata={"source": "sql_example", "topic": "ventas"},
            ),
        ]
        vector_store = Mock()
        vector_store.similarity_search.return_value = documents
        with patch("app.rag.retriever.get_vector_store", return_value=vector_store):
            first = retrieve_context("ventas por mes")
            second = retrieve_context("ventas por sucursal")

        self.assertEqual(vector_store.similarity_search.call_count, 2)
        self.assertEqual(first.items[0].content, "Definición de venta")
        self.assertEqual(first.items[0].source, "docs/glossary.md")
        self.assertEqual(first.items[0].metadata["type"], "documentation")
        self.assertEqual(first.items[1].metadata["topic"], "ventas")
        self.assertEqual(second.items, first.items)

    def test_no_matches_or_missing_configuration_returns_empty_context(self):
        vector_store = Mock()
        vector_store.similarity_search.return_value = []
        with patch("app.rag.retriever.get_vector_store", return_value=vector_store):
            self.assertEqual(retrieve_context("sin coincidencias").items, [])
        with patch("app.rag.retriever.get_vector_store", return_value=None):
            self.assertEqual(retrieve_context("sin configuración").items, [])

    def test_retrieval_failure_is_logged_and_degrades_to_empty_context(self):
        vector_store = Mock()
        vector_store.similarity_search.side_effect = RuntimeError("pgvector down")
        with (
            patch("app.rag.retriever.get_vector_store", return_value=vector_store),
            self.assertLogs("app.rag.retriever", level="ERROR"),
        ):
            context = retrieve_context("consulta")
        self.assertEqual(context, RetrievedContext())

    def test_prompt_formatter_keeps_contexts_separate_and_retains_provenance(self):
        context = RetrievedContext(
            items=[
                RetrievedContextItem(
                    content="Texto recuperado",
                    source="docs/glossary.md",
                    metadata={"type": "documentation"},
                )
            ]
        )
        formatted = format_retrieved_context(context)
        self.assertIn("fuente: docs/glossary.md", formatted)
        self.assertIn("Texto recuperado", formatted)
        self.assertIn('"type": "documentation"', formatted)
        self.assertIn(
            "Sin fragmentos RAG", format_retrieved_context(RetrievedContext())
        )

    def test_rag_ingest_does_not_reindex_the_cag_source_or_rule_paragraphs(self):
        documents = build_documents()
        sources = {document.metadata["source"] for document in documents}
        self.assertNotIn("docs/business_rules.md", sources)
        self.assertIn("docs/database_schema.md", sources)
        self.assertIn("docs/glossary.md", sources)
        self.assertIn("sql_example", sources)
        self.assertTrue(
            all(
                "Regla de negocio:" not in document.page_content
                for document in documents
            )
        )


class ContextIntegrationTests(unittest.TestCase):
    def test_agent_receives_cag_and_rag_as_separate_prompt_variables(self):
        stable = StableBusinessContext(
            content="Regla estable", version="abc123", source="docs/business_rules.md"
        )
        retrieved = RetrievedContext(
            items=[
                RetrievedContextItem(
                    content="Detalle relacionado",
                    source="docs/database_schema.md",
                    metadata={"type": "documentation"},
                )
            ]
        )
        executor = Mock()
        executor.invoke.return_value = {"output": "Respuesta", "intermediate_steps": []}
        with (
            patch("app.agents.sql_agent.get_agent_executor", return_value=executor),
            patch("app.agents.sql_agent.generate_chart_for_query", return_value=None),
        ):
            result = run_techstore_agent("pregunta", stable, retrieved)

        payload = executor.invoke.call_args.args[0]
        self.assertEqual(payload["stable_business_context"], "Regla estable")
        self.assertEqual(payload["cag_version"], "abc123")
        self.assertIn("docs/database_schema.md", payload["rag_context"])
        self.assertEqual(result.response.answer, "Respuesta")

    def test_system_prompt_formats_cag_and_rag_in_distinct_sections(self):
        from langchain_core.prompts import ChatPromptTemplate

        prompt = ChatPromptTemplate.from_messages(
            [("system", TECHSTORE_SYSTEM_PROMPT), ("human", "{input}")]
        )
        messages = prompt.format_messages(
            input="pregunta",
            cag_version="v1",
            cag_source="docs/business_rules.md",
            stable_business_context="Reglas estables",
            rag_context="Referencia recuperada",
        )
        system_content = messages[0].content
        self.assertIn("CONTEXTO ESTABLE (CAG", system_content)
        self.assertIn("Reglas estables", system_content)
        self.assertIn("CONTEXTO RECUPERADO (RAG", system_content)
        self.assertIn("Referencia recuperada", system_content)

    def test_fastapi_lifespan_loads_cag_once_and_reuses_it(self):
        from fastapi.testclient import TestClient

        from app import main
        from app.api.routes import queries

        stable = StableBusinessContext(content="CAG", version="v1", source="test")
        observed_contexts = []

        def fake_process_query(question, stable_context):
            observed_contexts.append(stable_context)
            return QueryResponse(question=question, answer="ok")

        with (
            patch(
                "app.main.load_stable_business_context", return_value=stable
            ) as loader,
            patch.object(queries, "process_query", side_effect=fake_process_query),
            TestClient(main.app) as client,
        ):
            self.assertEqual(
                client.post("/api/v1/queries", json={"question": "q1?"}).status_code,
                200,
            )
            self.assertEqual(
                client.post("/api/v1/queries", json={"question": "q2?"}).status_code,
                200,
            )
            self.assertIs(main.app.state.stable_business_context, stable)

        loader.assert_called_once_with()
        self.assertEqual(observed_contexts, [stable, stable])
        self.assertFalse(hasattr(main.app.state, "stable_business_context"))

    def test_parallel_requests_keep_rag_contexts_isolated(self):
        stable = StableBusinessContext(content="CAG", version="v1")
        seen = {}

        def fake_retrieve(question):
            return RetrievedContext(
                items=[RetrievedContextItem(content=question, source=question)]
            )

        def fake_agent(question, stable_context, retrieved_context):
            seen[question] = (stable_context, retrieved_context.items[0].content)
            return AgentRunResult(
                response=QueryResponse(question=question, answer="ok")
            )

        with (
            patch(
                "app.services.query_service.retrieve_context", side_effect=fake_retrieve
            ),
            patch(
                "app.services.query_service.run_techstore_agent", side_effect=fake_agent
            ),
            ThreadPoolExecutor(max_workers=4) as pool,
        ):
            list(
                pool.map(
                    lambda question: process_query(question, stable),
                    ["a", "b", "c", "d"],
                )
            )

        self.assertEqual(seen, {question: (stable, question) for question in "abcd"})


if __name__ == "__main__":
    unittest.main()
