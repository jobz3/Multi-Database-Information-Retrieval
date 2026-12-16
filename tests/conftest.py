"""Shared fixtures. `shop_sqlite` builds a tiny database with the cases the checks must handle:
a mixed-case table, a foreign key without explicit columns, a composite key, and orphan rows."""

import sqlite3
from collections.abc import Callable
from pathlib import Path

import pytest

SHOP_TABLES = {
    "district": "CREATE TABLE district (district_id INTEGER PRIMARY KEY, name TEXT)",
    "Account": (
        'CREATE TABLE "Account" (account_id INTEGER PRIMARY KEY, '
        'district_id INTEGER {fk_district}, "Code" TEXT)'
    ),
    "line": (
        "CREATE TABLE line (order_id INTEGER, line_no INTEGER, account_id INTEGER, "
        "PRIMARY KEY (order_id, line_no){fk_account})"
    ),
    "note": (
        "CREATE TABLE note (id INTEGER PRIMARY KEY, order_id INTEGER, line_no INTEGER{fk_line})"
    ),
}

SHOP_FOREIGN_KEYS = {
    "fk_district": "REFERENCES district(district_id)",
    "fk_account": ', FOREIGN KEY (account_id) REFERENCES "Account"',  # no columns: primary key
    "fk_line": ", FOREIGN KEY (order_id, line_no) REFERENCES line(order_id, line_no)",
}

SHOP_ROWS = {
    "district": [(1, "A"), (2, "B")],
    "Account": [(10, 1, "x"), (11, 2, "y"), (12, 3, "z")],  # district 3 does not exist
    "line": [(100, 1, 10), (100, 2, 11)],
    "note": [(1, 100, 1), (2, 100, 9)],  # line (100, 9) does not exist
}


def build_shop(path: Path, *, foreign_keys: bool = True, skip_rows: dict | None = None) -> Path:
    """Write the shop database to `path`. `skip_rows` maps a table to how many of its last rows
    to leave out."""
    fks = SHOP_FOREIGN_KEYS if foreign_keys else dict.fromkeys(SHOP_FOREIGN_KEYS, "")
    con = sqlite3.connect(path)
    try:
        for name, ddl in SHOP_TABLES.items():
            con.execute(ddl.format(**fks))
            rows = SHOP_ROWS[name][: len(SHOP_ROWS[name]) - (skip_rows or {}).get(name, 0)]
            marks = ", ".join("?" * len(rows[0]))
            con.executemany(f'INSERT INTO "{name}" VALUES ({marks})', rows)
        con.commit()
    finally:
        con.close()
    return path


@pytest.fixture
def shop_sqlite(tmp_path: Path) -> Callable[..., Path]:
    def make(name: str = "shop.sqlite", **options) -> Path:
        return build_shop(tmp_path / name, **options)

    return make
