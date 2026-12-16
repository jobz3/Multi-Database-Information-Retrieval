"""Contract every source adapter must pass: it never sees system schemas, and its sessions are
read-only, so not even a bug can write to the loaded data.

The write probe is `UPDATE t SET c = c WHERE 1 = 0` and is never committed: even if the guard were
missing, nothing would change. SQLite runs always; PostgreSQL and MySQL run when their URL is set
(.env) and the server answers, and are skipped otherwise.
"""

import os
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from sqlalchemy import column, false, table, update
from sqlalchemy.exc import DBAPIError

from schemamap.adapters.sources.sqlalchemy_source import SqlAlchemySource
from schemamap.ports.source_inspector import SourceError

LIVE = {"postgresql": "BIRD_PG_URL", "mysql": "BIRD_MY_URL"}
SYSTEM = {"information_schema", "pg_catalog", "mysql", "sys", "performance_schema"}


def read_only_error(engine: str, exc: DBAPIError) -> bool:
    orig = exc.orig
    if engine == "postgresql":
        return getattr(orig, "sqlstate", None) == "25006"  # read_only_sql_transaction
    if engine == "mysql":
        return orig.args[0] == 1792  # ER_CANT_EXECUTE_IN_READ_ONLY_TRANSACTION
    return "readonly" in str(orig)  # sqlite: attempt to write a readonly database


@pytest.fixture(params=["sqlite", "postgresql", "mysql"])
def source(request, shop_sqlite: Callable[..., Path]) -> Iterator[SqlAlchemySource]:
    engine = request.param
    if engine == "sqlite":
        src = SqlAlchemySource.from_sqlite_file(shop_sqlite())
    else:
        url = os.environ.get(LIVE[engine])
        if not url:
            pytest.skip(f"{LIVE[engine]} not set")
        src = SqlAlchemySource(engine, url)
        try:
            src.schema_names()
        except SourceError as exc:
            pytest.skip(f"{engine} not reachable: {exc}")
    yield src
    src.close()


def first_table(src: SqlAlchemySource) -> tuple[str, str, str]:
    for schema in src.schema_names():
        names = src.table_names(schema)
        if names:
            inv = src.inventory(schema)
            t = next(t for t in inv.tables if t.name == names[0])
            return schema, t.name, t.columns[0]
    pytest.skip("no table to probe")


def test_system_schemas_are_hidden(source: SqlAlchemySource):
    assert not SYSTEM & {s.lower() for s in source.schema_names()}


def test_sessions_are_read_only(source: SqlAlchemySource):
    schema, name, col = first_table(source)
    probe = update(table(name, column(col), schema=schema)).values({col: column(col)})
    with source._engine.connect() as conn, pytest.raises(DBAPIError) as caught:
        conn.execute(probe.where(false()))
    assert read_only_error(source.engine, caught.value), caught.value
