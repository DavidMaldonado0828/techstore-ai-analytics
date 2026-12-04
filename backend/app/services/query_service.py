from app.agents.sql_agent import run_techstore_agent
from app.contracts.context import StableBusinessContext
from app.rag.retriever import retrieve_context
from app.schema.query import QueryResponse


def process_query(
    question: str,
    stable_context: StableBusinessContext,
) -> QueryResponse:
    retrieved_context = retrieve_context(question)
    return run_techstore_agent(question, stable_context, retrieved_context)
