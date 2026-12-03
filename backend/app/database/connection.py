from functools import lru_cache

from langchain_community.utilities import SQLDatabase
from sqlalchemy import Engine, create_engine, event, text

from app.core.config import settings
from app.database.tables import GOLD_TABLES


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    if not settings.database_url:
        raise RuntimeError("DATABASE_URL no está configurada")

    schema = settings.db_schema.strip()
    if not schema.isidentifier():
        raise ValueError(f"Nombre de esquema inválido: {schema}")

    url = settings.database_url.replace("postgresql://", "postgresql+psycopg://", 1)
    engine = create_engine(url, pool_pre_ping=True, pool_size=5, max_overflow=2)

    @event.listens_for(engine, "connect")
    def set_search_path(dbapi_connection, _connection_record):
        with dbapi_connection.cursor() as cursor:
            cursor.execute(f"SET search_path TO {schema}, public")
        dbapi_connection.commit()

    return engine


@lru_cache(maxsize=1)
def get_db() -> SQLDatabase:
    return SQLDatabase(
        get_engine(),
        include_tables=list(GOLD_TABLES),
        sample_rows_in_table_info=2,
    )


def test_connection() -> dict:
    engine = get_engine()
    with engine.connect() as connection:
        result = connection.execute(
            text(
                "SELECT current_user, current_database(), current_schema(), version();"
            )
        ).fetchone()
        return {
            "status": "connected",
            "user": result[0],
            "database": result[1],
            "schema": result[2],
            "version": result[3],
        }
