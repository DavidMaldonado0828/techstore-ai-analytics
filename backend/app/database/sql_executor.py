"""Validación y ejecución controlada de consultas analíticas PostgreSQL."""

from __future__ import annotations

import logging
from contextvars import ContextVar
from dataclasses import dataclass, field
from time import perf_counter
from typing import Any

import sqlglot
from sqlalchemy import text
from sqlglot import exp
from sqlglot.errors import ParseError
from sqlglot.optimizer.scope import traverse_scope

from app.contracts.query import SQLPlan
from app.contracts.results import QueryColumn, QueryResult, QueryResultMetadata
from app.core.config import settings
from app.core.observability import (
    current_request_id,
    measure,
    record_sql_attempt,
    record_sql_rejection,
    record_sql_result,
    request_log_context,
)
from app.database.connection import get_engine
from app.database.tables import GOLD_TABLES

logger = logging.getLogger(__name__)

_ALLOWED_SCHEMA = "gold"
_REQUIRED_DATABASE_ROLE = "techstore_agent"
_ALLOWED_TABLES = frozenset(GOLD_TABLES)
_FORBIDDEN_NODE_NAMES = {
    "alter",
    "command",
    "copy",
    "create",
    "delete",
    "drop",
    "grant",
    "insert",
    "into",
    "lock",
    "merge",
    "pragma",
    "revoke",
    "set",
    "transaction",
    "update",
}
_FORBIDDEN_FUNCTIONS = {
    "dblink_connect",
    "dblink_exec",
    "dblink_send_query",
    "lo_create",
    "lo_export",
    "lo_import",
    "lo_unlink",
    "pg_advisory_unlock",
    "pg_advisory_unlock_all",
    "pg_advisory_lock",
    "pg_advisory_lock_shared",
    "pg_advisory_xact_lock",
    "pg_advisory_xact_lock_shared",
    "pg_cancel_backend",
    "pg_log_backend_memory_contexts",
    "pg_notify",
    "pg_read_binary_file",
    "pg_read_file",
    "pg_reload_conf",
    "pg_rotate_logfile",
    "pg_sleep",
    "pg_stat_file",
    "pg_terminate_backend",
    "set_config",
    "setval",
    "nextval",
}
_FORBIDDEN_FUNCTION_CLASSES = {"nextvalue", "setvalue"}
_SAFE_ANONYMOUS_FUNCTIONS = {
    "date_trunc",
    "nullif",
    "to_char",
    "to_date",
    "to_timestamp",
}


class SQLValidationError(ValueError):
    """La consulta propuesta no cumple la política de lectura del agente."""


@dataclass
class QueryExecutionTrace:
    """Planes y resultados pertenecientes a una sola invocación del agente."""

    plans: list[SQLPlan] = field(default_factory=list)
    results: list[QueryResult] = field(default_factory=list)
    rejected_attempts: int = 0

    @property
    def latest_result(self) -> QueryResult | None:
        return self.results[-1] if self.results else None


_current_trace: ContextVar[QueryExecutionTrace | None] = ContextVar(
    "sql_query_execution_trace", default=None
)


def validate_sql_plan(plan: SQLPlan) -> str:
    """Valida sintaxis, tipo de sentencia, funciones y tablas autorizadas."""
    try:
        statements = sqlglot.parse(plan.proposed_sql, read="postgres")
    except ParseError as exc:
        raise SQLValidationError(f"sintaxis PostgreSQL inválida: {exc}") from exc

    if len(statements) != 1 or statements[0] is None:
        raise SQLValidationError("se permite exactamente una sentencia SQL")

    statement = statements[0]
    if not isinstance(statement, (exp.Select, exp.Union, exp.Intersect, exp.Except)):
        raise SQLValidationError("solo se permiten consultas SELECT de lectura")

    for node in statement.walk():
        if node.__class__.__name__.lower() in _FORBIDDEN_NODE_NAMES:
            raise SQLValidationError(
                f"la consulta contiene una operación prohibida ({node.key})"
            )
        if isinstance(node, exp.Lock):
            raise SQLValidationError("no se permiten cláusulas de bloqueo")
        if isinstance(node, exp.Func):
            function_name = str(getattr(node, "name", "")).lower()
            function_class = node.__class__.__name__.lower()
            if (
                function_name in _FORBIDDEN_FUNCTIONS
                or function_name.startswith("pg_advisory_")
                or function_class in _FORBIDDEN_FUNCTION_CLASSES
            ):
                raise SQLValidationError(
                    f"no se permite la función con efectos secundarios {function_name}"
                )
            if isinstance(node, exp.Anonymous) and function_name not in (
                _SAFE_ANONYMOUS_FUNCTIONS | {"coalesce", "greatest", "least"}
            ):
                raise SQLValidationError(
                    f"no se permite la función no reconocida {function_name}"
                )

    # En cada scope, las fuentes CTE/subconsulta son Scope y las tablas físicas
    # son Table. Así los alias de CTE no se confunden con tablas autorizadas.
    for scope in traverse_scope(statement):
        for source in scope.sources.values():
            if isinstance(source, exp.Table):
                table_name = source.name.lower()
                schema_name = source.db.lower() if source.db else None
                catalog_name = source.catalog.lower() if source.catalog else None
                if schema_name not in (None, _ALLOWED_SCHEMA):
                    raise SQLValidationError(f"esquema no autorizado: {schema_name}")
                if catalog_name:
                    raise SQLValidationError("no se permiten referencias con catálogo")
                if table_name not in _ALLOWED_TABLES:
                    raise SQLValidationError(f"tabla no autorizada: {table_name}")
            elif not hasattr(source, "sources"):
                raise SQLValidationError(
                    "solo se permiten tablas autorizadas, CTE y subconsultas"
                )

    return plan.proposed_sql.strip().rstrip(";")


def execute_sql_plan(plan: SQLPlan) -> QueryResult:
    """Valida y ejecuta una consulta en una transacción PostgreSQL de solo lectura."""
    sql = validate_sql_plan(plan)
    max_rows = max(1, int(settings.SQL_MAX_ROWS))
    timeout_ms = max(1, int(settings.SQL_STATEMENT_TIMEOUT_MS))
    started = perf_counter()

    try:
        with measure("sql_execution"):
            with get_engine().connect() as connection:
                transaction = connection.begin()
                try:
                    # Debe ser la primera instrucción de la transacción PostgreSQL.
                    connection.exec_driver_sql("SET TRANSACTION READ ONLY")
                    connection.exec_driver_sql(
                        f"SET LOCAL statement_timeout = '{timeout_ms}ms'"
                    )
                    connection.exec_driver_sql(
                        "SET LOCAL search_path TO pg_catalog, gold"
                    )
                    database_role = connection.scalar(text("SELECT current_user"))
                    if database_role != _REQUIRED_DATABASE_ROLE:
                        raise PermissionError(
                            f"DATABASE_URL debe autenticar como {_REQUIRED_DATABASE_ROLE}"
                        )
                    statement = text(sql).execution_options(
                        stream_results=True,
                        max_row_buffer=max_rows + 1,
                    )
                    result = connection.execute(statement, plan.parameters or {})
                    columns = [QueryColumn(name=column) for column in result.keys()]
                    fetched = result.mappings().fetchmany(max_rows + 1)
                    truncated = len(fetched) > max_rows
                    rows = [dict(row) for row in fetched[:max_rows]]
                    transaction.commit()
                except Exception:
                    transaction.rollback()
                    raise
    except Exception as exc:
        logger.error(
            "Controlled SQL execution failed error_type=%s request_id=%s",
            type(exc).__name__,
            current_request_id(),
            extra=request_log_context(),
        )
        raise

    query_result = QueryResult(
        executed_sql=sql,
        columns=columns,
        rows=rows,
        metadata=QueryResultMetadata(
            row_count=len(rows),
            duration_ms=(perf_counter() - started) * 1000,
            truncated=truncated,
        ),
    )
    record_sql_result(query_result.metadata.row_count or 0, truncated)
    return query_result


def execute_agent_sql(query: str, parameters: dict[str, Any] | None = None) -> str:
    """Herramienta que recibe las propuestas del agente y devuelve filas legibles."""
    trace = _current_trace.get()
    if trace is None:
        return "Error de seguridad: herramienta SQL fuera del contexto de peticion."

    try:
        record_sql_attempt()
        plan = SQLPlan(proposed_sql=query, parameters=parameters)
        trace.plans.append(plan)
        if trace.rejected_attempts >= settings.SQL_MAX_REJECTED_ATTEMPTS:
            record_sql_rejection()
            return (
                "Consulta rechazada: se alcanzo el limite de intentos SQL invalidos. "
                "Responde indicando que no fue posible completar la consulta."
            )
        query_result = execute_sql_plan(plan)
    except SQLValidationError as exc:
        record_sql_rejection()
        trace.rejected_attempts += 1
        return (
            f"Consulta rechazada por la política SQL: {exc}. Corrige la consulta "
            "y vuelve a intentarlo respetando las tablas y operaciones permitidas."
        )
    except Exception as exc:
        trace.rejected_attempts += 1
        return f"Error de ejecución SQL ({type(exc).__name__}). Revisa la consulta."

    trace.results.append(query_result)
    payload = query_result.model_dump_json()
    if query_result.metadata.truncated:
        payload += (
            f"\nAVISO: resultado truncado a {len(query_result.rows)} filas; "
            "considera agregar filtros o agregaciones antes de responder."
        )
    return payload


def bind_query_trace(trace: QueryExecutionTrace):
    """Activa el registro aislado mientras se ejecuta una petición del agente."""
    return _current_trace.set(trace)


def reset_query_trace(token) -> None:
    """Restaura el contexto previo al terminar la petición."""
    _current_trace.reset(token)
