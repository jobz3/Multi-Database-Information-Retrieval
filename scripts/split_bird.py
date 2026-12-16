"""Split the BIRD Mini-Dev dumps into one schema (PostgreSQL) / one database (MySQL)
per BIRD database.

Which table belongs to which BIRD database is read from the original SQLite files
(dev_databases/<db_name>/<db_name>.sqlite), so nothing is hard-coded.

Dry run by default: it only prints what it would do. Add --apply to really do it.

Examples:
  python scripts/split_bird.py --sqlite-dir data/raw/bird_minidev_raw \
      --pg-url postgresql+psycopg://user:PASS@localhost:5432/bird_mini

  python scripts/split_bird.py --sqlite-dir data/raw/bird_minidev_raw \
      --mysql-url mysql+pymysql://root:PASS@localhost:3306/BIRD --apply
"""

import argparse
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path

from sqlalchemy import create_engine, inspect, text


def table_map_from_sqlite(sqlite_dir: Path) -> dict[str, str]:
    """Return {lowercase table name: bird database name}."""
    files = sorted(p for p in sqlite_dir.rglob("*.sqlite") if not p.name.startswith("."))
    if not files:
        sys.exit(f"No .sqlite files found under {sqlite_dir}")
    owners = defaultdict(set)
    for f in files:
        db_name = f.stem.lower()
        con = sqlite3.connect(f"file:{f}?mode=ro", uri=True)
        try:
            rows = con.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        finally:
            con.close()
        for (name,) in rows:
            owners[name.lower()].add(db_name)
    clashes = {t: dbs for t, dbs in owners.items() if len(dbs) > 1}
    if clashes:
        print(
            "WARNING: these table names exist in more than one BIRD database;"
            " they will be skipped and need a manual decision:"
        )
        for t, dbs in sorted(clashes.items()):
            print(f"  {t}: {sorted(dbs)}")
    print(f"Found {len(files)} SQLite databases: {sorted({f.stem.lower() for f in files})}")
    return {t: next(iter(dbs)) for t, dbs in owners.items() if len(dbs) == 1}


def plan(actual_tables, mapping):
    moves, unknown = [], []
    for t in sorted(actual_tables):
        target = mapping.get(t.lower())
        if target:
            moves.append((t, target))
        else:
            unknown.append(t)
    return moves, unknown


DQ = '"'


def q(name, quote):
    return quote + name.replace(quote, quote * 2) + quote


def split_postgres(url, source_schema, mapping, apply):
    engine = create_engine(url)
    tables = inspect(engine).get_table_names(schema=source_schema)
    moves, unknown = plan(tables, mapping)
    stmts = [f"CREATE SCHEMA IF NOT EXISTS {q(db, DQ)};" for db in sorted({d for _, d in moves})]
    stmts += [
        f"ALTER TABLE {q(source_schema, DQ)}.{q(t, DQ)} SET SCHEMA {q(db, DQ)};" for t, db in moves
    ]
    run("PostgreSQL", engine, stmts, unknown, apply)


def split_mysql(url, source_db, mapping, apply):
    engine = create_engine(url)
    tables = inspect(engine).get_table_names(schema=source_db)
    moves, unknown = plan(tables, mapping)
    stmts = [f"CREATE DATABASE IF NOT EXISTS {q(db, '`')};" for db in sorted({d for _, d in moves})]
    stmts += [
        f"RENAME TABLE {q(source_db, '`')}.{q(t, '`')} TO {q(db, '`')}.{q(t, '`')};"
        for t, db in moves
    ]
    run("MySQL", engine, stmts, unknown, apply)


def run(label, engine, stmts, unknown, apply):
    print(f"\n=== {label}: {len(stmts)} statements ===")
    for s in stmts:
        print(s)
    if unknown:
        print(f"\n{label}: tables not found in any SQLite file (left where they are): {unknown}")
    if not apply:
        print(f"\n{label}: dry run, nothing changed. Re-run with --apply to do it.")
        return
    with engine.begin() as conn:  # PostgreSQL: all-or-nothing. MySQL: DDL commits per statement.
        for s in stmts:
            conn.execute(text(s))
    print(f"{label}: done.")


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "--sqlite-dir",
        required=True,
        type=Path,
        help="Folder that contains the BIRD dev_databases/*/*.sqlite files (searched recursively)",
    )
    ap.add_argument("--pg-url")
    ap.add_argument("--pg-source-schema", default="public")
    ap.add_argument("--mysql-url")
    ap.add_argument("--mysql-source-db", default="BIRD")
    ap.add_argument("--apply", action="store_true", help="Actually move the tables")
    args = ap.parse_args()
    if not (args.pg_url or args.mysql_url):
        ap.error("give --pg-url and/or --mysql-url")
    mapping = table_map_from_sqlite(args.sqlite_dir)
    if args.pg_url:
        split_postgres(args.pg_url, args.pg_source_schema, mapping, args.apply)
    if args.mysql_url:
        split_mysql(args.mysql_url, args.mysql_source_db, mapping, args.apply)


if __name__ == "__main__":
    main()
