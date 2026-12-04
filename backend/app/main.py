import logging
import time
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.responses import JSONResponse

from app.agents.charts import CHARTS_DIR
from app.api.router import router as api_router
from app.context.business_context import load_stable_business_context
from app.core.config import settings
from app.core.observability import (
    RequestObservation,
    bind_request,
    current_request_id,
    log_request_completion,
    request_log_context,
    reset_request,
)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.stable_business_context = load_stable_business_context()
    try:
        yield
    finally:
        del app.state.stable_business_context


app = FastAPI(
    title=settings.app_name,
    description="""
## TechStore AI Analytics API

API con agente de inteligencia artificial (LangChain + Groq) para consultar el modelo Gold en Neon PostgreSQL.
    """,
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID"],
)


@app.middleware("http")
async def request_observability_middleware(request: Request, call_next):
    observation = RequestObservation()
    token = bind_request(observation)
    started = time.perf_counter()
    try:
        try:
            response = await call_next(request)
        except Exception as exc:
            logger.error(
                "Unhandled request error error_type=%s request_id=%s",
                type(exc).__name__,
                current_request_id(),
                extra=request_log_context(),
            )
            response = JSONResponse(
                status_code=500,
                content={
                    "detail": "Internal server error",
                    "request_id": observation.request_id,
                },
            )
        response.headers["X-Request-ID"] = observation.request_id
        elapsed_ms = (time.perf_counter() - started) * 1000
        log_request_completion(response.status_code, elapsed_ms)
        return response
    finally:
        reset_request(token)


app.include_router(api_router, prefix="/api/v1")

CHARTS_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/charts", StaticFiles(directory=str(CHARTS_DIR)), name="charts")


@app.get("/", tags=["Root"])
def root():
    return {
        "app": settings.app_name,
        "docs": "/docs",
        "health": "/api/v1/health",
        "queries": "/api/v1/queries",
    }
