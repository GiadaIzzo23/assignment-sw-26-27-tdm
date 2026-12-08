"""Connection pool and request-scoped transactions.

The API is SQL-first: integrity rules live in the database (constraints,
composite foreign keys, triggers) and the Python layer only maps them to
HTTP responses. Each request runs in exactly one transaction.
"""
from collections.abc import Iterator

import psycopg
from fastapi import HTTPException
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from .config import settings

pool = ConnectionPool(
    settings.database_url,
    min_size=1,
    max_size=10,
    open=False,
    kwargs={"row_factory": dict_row, "options": "-c search_path=tdm"},
)


def get_conn() -> Iterator[psycopg.Connection]:
    with pool.connection() as conn:
        try:
            with conn.transaction():
                yield conn
        except psycopg.errors.UniqueViolation as e:
            raise HTTPException(409, _detail(e, "duplicate value")) from e
        except psycopg.errors.ForeignKeyViolation as e:
            raise HTTPException(422, _detail(e, "inconsistent reference")) from e
        except psycopg.errors.CheckViolation as e:
            raise HTTPException(422, _detail(e, "value outside the allowed range")) from e
        except psycopg.errors.NotNullViolation as e:
            raise HTTPException(422, _detail(e, "missing required value")) from e
        except psycopg.errors.RaiseException as e:
            raise HTTPException(409, {"error": "rule violated", "message": e.diag.message_primary}) from e


def _detail(e: psycopg.Error, error: str) -> dict:
    return {
        "error": error,
        "constraint": e.diag.constraint_name,
        "table": e.diag.table_name,
        "message": e.diag.message_primary,
    }
