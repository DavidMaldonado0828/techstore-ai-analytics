from functools import lru_cache

from langchain_community.utilities import SQLDatabase
from sqlalchemy import Engine, create_engine, text

from app.core.config import settings
from app.database.tables import GOLD_TABLES


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    if not settings.database_url:
        raise RuntimeError("DATABASE_URL no está configurada")
    url = settings.database_url.replace("postgresql://", "postgresql+psycopg://", 1)
    return create_engine(url, pool_pre_ping=True, pool_size=5, max_overflow=2)


@lru_cache(maxsize=1)
def get_db() -> SQLDatabase:
    return SQLDatabase(
        get_engine(),
        # schema=settings.db_schema,
        include_tables=list(GOLD_TABLES),
        sample_rows_in_table_info=2,
    )


def test_connection() -> dict:
    engine = get_engine()
    with engine.connect() as connection:
        result = connection.execute(
            text("SELECT current_user, current_database(), version();")
        ).fetchone()
        return {
            "status": "connected",
            "user": result[0],
            "database": result[1],
            "version": result[2],
        }
