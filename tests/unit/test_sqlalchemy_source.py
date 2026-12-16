"""The SQLAlchemy source adapter on SQLite files (no Docker), plus DDL rendering for PostgreSQL and
MySQL, which needs the dialect only, not a server."""

from collections.abc import Callable
from pathlib import Path

import pytest

from schemamap.adapters.sources.sqlalchemy_source import SqlAlchemySource
from schemamap.core.inventory import ForeignKey

PG_URL = "postgresql+psycopg://u:secret@localhost:1/db"  # never connected to
MY_URL = "mysql+pymysql://u:secret@localhost:1/"


@pytest.fixture
def shop(shop_sqlite: Callable[..., Path]):
    source = SqlAlchemySource.from_sqlite_file(shop_sqlite())
    yield source
    source.close()


def test_inventory_reads_tables_rows_and_keys(shop: SqlAlchemySource):
    assert shop.schema_names() == ["main"]
    inv = shop.inventory("main")
    tables = {t.name: t for t in inv.tables}
    assert sorted(tables) == ["Account", "district", "line", "note"]

    account = tables["Account"]
    assert account.columns == ("account_id", "district_id", "Code")
    assert account.row_count == 3
    assert account.primary_key == ("account_id",)
    assert account.foreign_keys == (
        ForeignKey(columns=("district_id",), ref_table="district", ref_columns=("district_id",)),
    )
    assert tables["line"].primary_key == ("order_id", "line_no")
    # "REFERENCES Account" without columns resolves to Account's primary key
    assert tables["line"].foreign_keys[0].ref_columns == ("account_id",)
    assert tables["note"].foreign_keys[0].columns == ("order_id", "line_no")
    assert inv.foreign_key_count == 3


def test_orphan_rows_are_counted(shop: SqlAlchemySource):
    tables = {t.name: t for t in shop.inventory("main").tables}
    assert shop.count_orphans("main", "Account", tables["Account"].foreign_keys[0]) == 1
    assert shop.count_orphans("main", "line", tables["line"].foreign_keys[0]) == 0
    assert shop.count_orphans("main", "note", tables["note"].foreign_keys[0]) == 1  # composite


def test_ddl_is_rendered_in_each_dialect_with_quoting():
    fk = ForeignKey(columns=("account_id",), ref_table="order", ref_columns=("id",))
    pg = SqlAlchemySource("postgresql", PG_URL).foreign_key_ddl("shop", "Account", fk, "x_fkey")
    my = SqlAlchemySource("mysql", MY_URL).foreign_key_ddl("shop", "Account", fk, "x_fkey")
    assert pg.startswith('ALTER TABLE shop."Account" ADD CONSTRAINT x_fkey FOREIGN KEY')
    assert 'REFERENCES shop."order" (id)' in pg
    assert my.startswith("ALTER TABLE shop.`Account` ADD CONSTRAINT x_fkey FOREIGN KEY")
    assert "REFERENCES shop.`order` (id)" in my


def test_self_reference_ddl():
    fk = ForeignKey(columns=("parentid",), ref_table="posts", ref_columns=("id",))
    ddl = SqlAlchemySource("postgresql", PG_URL).foreign_key_ddl("c", "posts", fk, "p_fkey")
    assert "FOREIGN KEY(parentid) REFERENCES c.posts (id)" in ddl


def test_password_never_shown():
    assert "secret" not in repr(SqlAlchemySource("postgresql", PG_URL))


@pytest.mark.parametrize(
    ("engine", "url", "message"),
    [
        ("postgresql", MY_URL, "URL is for 'mysql'"),
        ("sqlite", "sqlite:///x.sqlite", "read-only"),
        ("oracle", "oracle://u@h/db", "unsupported engine"),
    ],
)
def test_misconfiguration_is_refused(engine: str, url: str, message: str):
    with pytest.raises(ValueError, match=message):
        SqlAlchemySource(engine, url)
