from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.core.observability import current_observation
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
    response = process_query(request.question, stable_context)
    observation = current_observation()
    if observation is not None:
        response.metrics = observation.snapshot()
    status_code = {
        "sql_unavailable": 503,
        "agent_error": 500,
    }.get(response.error_code)
    if status_code is not None:
        return JSONResponse(
            status_code=status_code,
            content=response.model_dump(mode="json"),
        )
    return response
