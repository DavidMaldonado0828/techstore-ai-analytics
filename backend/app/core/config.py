from decimal import Decimal

from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class LLMTokenPricing(BaseModel):
    input_usd_per_million: Decimal = Field(ge=0)
    output_usd_per_million: Decimal = Field(ge=0)
    cached_input_usd_per_million: Decimal | None = Field(default=None, ge=0)
    reasoning_usd_per_million: Decimal | None = Field(default=None, ge=0)


class Settings(BaseSettings):
    APP_NAME: str = "TechStore AI Analytics"
    APP_ENV: str = "development"

    DATABASE_URL: str | None = None
    DATABASE_ADMIN_URL: str | None = None
    DB_SCHEMA: str = "gold"

    LLM_PROVIDER: str = "groq"
    LLM_MODEL: str = "openai/gpt-oss-120b"
    LLM_FALLBACK_PROVIDER: str | None = "gemini"
    LLM_FALLBACK_MODEL: str | None = "gemini-3.5-flash-lite"
    LLM_TEMPERATURE: float = 0.0
    LLM_TOKEN_PRICING: dict[str, LLMTokenPricing] = Field(default_factory=dict)

    EMBEDDING_MODEL: str = "gemini-embedding-001"
    RAG_COLLECTION_NAME: str = "techstore_rag"
    RAG_TOP_K: int = 2

    SQL_MAX_ROWS: int = 500
    SQL_STATEMENT_TIMEOUT_MS: int = 10000
    SQL_MAX_REJECTED_ATTEMPTS: int = 3
    SQL_AGENT_MAX_ITERATIONS: int = 10
    SQL_AGENT_MAX_EXECUTION_TIME_SECONDS: int = 120
    RESPONSE_ANALYZER_MAX_ROWS: int = 100

    GROQ_API_KEY: str | None = None
    GEMINI_API_KEY: str | None = None
    LLM_API_KEY: str | None = None  # retrocompatibilidad opcional

    def get_api_key(self, provider: str) -> str | None:
        provider = provider.lower().strip()
        if provider == "groq":
            return self.GROQ_API_KEY or self.LLM_API_KEY
        if provider == "gemini":
            return self.GEMINI_API_KEY
        return self.LLM_API_KEY

    model_config = SettingsConfigDict(
        env_file=(".env", "backend/.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
