from fastapi import APIRouter, Request

from app.schema.query import QueryRequest, QueryResponse
from app.services.query_service import process_query

router = APIRouter()


@router.post(
    "/queries",
    response_model=QueryResponse,
    summary="Consultar el modelo Gold de TechStore en lenguaje natural",
)
def query(request: QueryRequest, http_request: Request) -> QueryResponse:
    stable_context = http_request.app.state.stable_business_context
    return process_query(request.question, stable_context)
