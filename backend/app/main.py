from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.agents.charts import CHARTS_DIR
from app.api.router import router as api_router
from app.context.business_context import load_stable_business_context
from app.core.config import settings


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
)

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
