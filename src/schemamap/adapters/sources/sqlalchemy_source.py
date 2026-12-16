"""Source adapter built on SQLAlchemy's Inspector. One class for every engine; the differences
live in `engines.py`. Sessions are read-only; the adapter only reads catalog data and counts rows.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import (
    Column,
    Connection,
    ForeignKeyConstraint,
    MetaData,
    Table,
    and_,
    column,
    create_engine,
    func,
    inspect,
    select,
    table,
)
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.schema import AddConstraint

from schemamap.adapters.sources.engines import SETTINGS
from schemamap.core.inventory import ForeignKey, SchemaInventory, TableInventory
from schemamap.ports.source_inspector import SourceError


class SqlAlchemySource:
    def __init__(self, engine: str, url: str):
        if engine not in SETTINGS:
            raise ValueError(f"unsupported engine {engine!r}; supported: {sorted(SETTINGS)}")
        parsed = make_url(url)
        if parsed.get_backend_name() != engine:
            raise ValueError(
                f"engine is {engine!r} but the URL is for {parsed.get_backend_name()!r}"
            )
        if engine == "sqlite" and parsed.query.get("mode") != "ro":
            raise ValueError("SQLite sources must be opened read-only (?mode=ro&uri=true)")
        self.engine = engine
        self._settings = SETTINGS[engine]
        self._display = parsed.render_as_string(hide_password=True)
        self._engine = create_engine(url, connect_args=dict(self._settings.read_only_connect_args))

    @classmethod
    def from_sqlite_file(cls, path: Path) -> "SqlAlchemySource":
        return cls("sqlite", f"sqlite:///file:{path.resolve()}?mode=ro&uri=true")

    def __repr__(self) -> str:
        return f"SqlAlchemySource({self.engine!r}, {self._display!r})"

    @contextmanager
    def _connection(self) -> Iterator[Connection]:
        try:
            conn = self._engine.connect()
        except DBAPIError as exc:
            raise SourceError(f"cannot connect to {self._display}: {exc.orig}") from exc
        with conn:
            yield conn

    def schema_names(self) -> list[str]:
        with self._connection() as conn:
            names = inspect(conn).get_schema_names()
        return sorted(n for n in names if not self._settings.is_system_schema(n))

    def table_names(self, schema: str) -> list[str]:
        with self._connection() as conn:
            return sorted(inspect(conn).get_table_names(schema=schema))

    def inventory(self, schema: str) -> SchemaInventory:
        tables = []
        with self._connection() as conn:
            insp = inspect(conn)
            for name in sorted(insp.get_table_names(schema=schema)):
                columns = tuple(c["name"] for c in insp.get_columns(name, schema=schema))
                pk = insp.get_pk_constraint(name, schema=schema).get("constrained_columns") or []
                unique = {
                    tuple(u["column_names"]) for u in insp.get_unique_constraints(name, schema)
                }
                unique |= {
                    tuple(ix["column_names"])
                    for ix in insp.get_indexes(name, schema=schema)
                    if ix.get("unique") and None not in ix["column_names"]
                }
                fks = [
                    self._foreign_key(fk, schema, insp)
                    for fk in insp.get_foreign_keys(name, schema)
                ]
                rows = conn.execute(select(func.count()).select_from(table(name, schema=schema)))
                tables.append(
                    TableInventory(
                        name=name,
                        columns=columns,
                        row_count=rows.scalar_one(),
                        primary_key=tuple(pk),
                        unique_keys=tuple(sorted(unique)),
                        foreign_keys=tuple(sorted(fks, key=lambda f: (f.columns, f.ref_table))),
                    )
                )
        return SchemaInventory(name=schema, tables=tuple(tables))

    @staticmethod
    def _foreign_key(reflected: dict, schema: str, insp) -> ForeignKey:
        ref_schema = reflected.get("referred_schema")
        if ref_schema is not None and ref_schema.lower() == schema.lower():
            ref_schema = None
        ref_columns = reflected.get("referred_columns") or []
        if not ref_columns:  # "REFERENCES t" without columns means t's primary key
            pk = insp.get_pk_constraint(reflected["referred_table"], schema=ref_schema or schema)
            ref_columns = pk.get("constrained_columns") or []
        return ForeignKey(
            columns=tuple(reflected["constrained_columns"]),
            ref_table=reflected["referred_table"],
            ref_columns=tuple(ref_columns),
            ref_schema=ref_schema,
            name=reflected.get("name"),
        )

    def count_orphans(self, schema: str, table_name: str, fk: ForeignKey) -> int:
        child = table(table_name, *(column(c) for c in fk.columns), schema=schema).alias("child")
        parent = table(
            fk.ref_table, *(column(c) for c in fk.ref_columns), schema=fk.ref_schema or schema
        ).alias("parent")
        join_on = and_(
            *(child.c[c] == parent.c[r] for c, r in zip(fk.columns, fk.ref_columns, strict=True))
        )
        stmt = (
            select(func.count())
            .select_from(child.outerjoin(parent, join_on))
            .where(*(child.c[c].is_not(None) for c in fk.columns))
            .where(parent.c[fk.ref_columns[0]].is_(None))
        )
        with self._connection() as conn:
            try:
                return conn.execute(stmt).scalar_one()
            except DBAPIError as exc:
                raise SourceError(
                    f"orphan check on {schema}.{table_name} failed: {exc.orig}"
                ) from exc

    def foreign_key_ddl(self, schema: str, table_name: str, fk: ForeignKey, name: str) -> str:
        if self.engine == "sqlite":
            raise NotImplementedError("SQLite cannot add a constraint to an existing table")
        metadata = MetaData()
        ref_schema = fk.ref_schema or schema
        if (fk.ref_table, ref_schema) == (table_name, schema):  # self-reference
            names = dict.fromkeys((*fk.columns, *fk.ref_columns))
            child = parent = Table(table_name, metadata, *(Column(c) for c in names), schema=schema)
        else:
            parent = Table(
                fk.ref_table, metadata, *(Column(c) for c in fk.ref_columns), schema=ref_schema
            )
            child = Table(table_name, metadata, *(Column(c) for c in fk.columns), schema=schema)
        constraint = ForeignKeyConstraint(
            list(fk.columns), [parent.c[c] for c in fk.ref_columns], name=name
        )
        child.append_constraint(constraint)
        return str(AddConstraint(constraint).compile(dialect=self._engine.dialect)).strip() + ";"

    def close(self) -> None:
        self._engine.dispose()
