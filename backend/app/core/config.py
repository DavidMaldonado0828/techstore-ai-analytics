from decimal import Decimal

from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class LLMTokenPricing(BaseModel):
    input_usd_per_million: Decimal = Field(ge=0)
    output_usd_per_million: Decimal = Field(ge=0)
    cached_input_usd_per_million: Decimal | None = Field(default=None, ge=0)
    reasoning_usd_per_million: Decimal | None = Field(default=None, ge=0)


class Settings(BaseSettings):
    app_name: str = "TechStore AI Analytics"
    app_env: str = "development"

    database_url: str | None = None
    database_admin_url: str | None = None
    db_schema: str = "gold"

    llm_provider: str = "groq"
    llm_model: str = "openai/gpt-oss-120b"
    llm_fallback_provider: str | None = "gemini"
    llm_fallback_model: str | None = "gemini-3.5-flash-lite"
    llm_temperature: float = 0.0
    llm_token_pricing: dict[str, LLMTokenPricing] = Field(default_factory=dict)

    embedding_model: str = "gemini-embedding-001"
    rag_collection_name: str = "techstore_rag"
    rag_top_k: int = 4

    sql_max_rows: int = 500
    sql_statement_timeout_ms: int = 10000
    sql_max_rejected_attempts: int = 3
    sql_agent_max_iterations: int = 10
    sql_agent_max_execution_time_seconds: int = 120
    response_analyzer_max_rows: int = 100

    groq_api_key: str | None = None
    gemini_api_key: str | None = None
    llm_api_key: str | None = None  # retrocompatibilidad opcional

    def get_api_key(self, provider: str) -> str | None:
        provider = provider.lower().strip()
        if provider == "groq":
            return self.groq_api_key or self.llm_api_key
        if provider == "gemini":
            return self.gemini_api_key
        return self.llm_api_key

    model_config = SettingsConfigDict(
        env_file=(".env", "backend/.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
