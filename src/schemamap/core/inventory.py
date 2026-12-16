"""Inventory of databases for the M1 data checks, and the comparison of several copies of the same
database (for example the SQLite original against its PostgreSQL and MySQL copies).

Names are physical (original case). Matching across copies is case-insensitive.
Derived values (row match, key counts) are plain properties: computed, never stored, so a written
report always loads back into the same model.
"""

from collections.abc import Iterable, Mapping
from typing import Literal

from pydantic import BaseModel, ConfigDict

FORMAT_VERSION = "0.1"


class _Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


def _lower(names: Iterable[str]) -> tuple[str, ...]:
    return tuple(name.lower() for name in names)


class ForeignKey(_Record):
    columns: tuple[str, ...]
    ref_table: str
    ref_columns: tuple[str, ...]
    ref_schema: str | None = None  # set only when the referenced table is in another schema
    name: str | None = None

    def signature(self, table: str) -> tuple[str, tuple[str, ...], str, str, tuple[str, ...]]:
        """Case-insensitive identity, used to match the same key across copies. A key that points
        into another schema is a different key from one that stays inside the schema."""
        return (
            table.lower(),
            _lower(self.columns),
            (self.ref_schema or "").lower(),
            self.ref_table.lower(),
            _lower(self.ref_columns),
        )


class TableInventory(_Record):
    name: str
    columns: tuple[str, ...]
    row_count: int
    primary_key: tuple[str, ...] = ()
    unique_keys: tuple[tuple[str, ...], ...] = ()
    foreign_keys: tuple[ForeignKey, ...] = ()

    def column(self, name: str) -> str | None:
        """Physical name of a column, looked up case-insensitively."""
        return next((c for c in self.columns if c.lower() == name.lower()), None)

    def has_unique_key(self, columns: Iterable[str]) -> bool:
        """True if `columns` (in any order) are exactly the primary key or a unique key."""
        wanted = set(_lower(columns))
        return any(
            key and set(_lower(key)) == wanted for key in (self.primary_key, *self.unique_keys)
        )


class SchemaInventory(_Record):
    name: str
    tables: tuple[TableInventory, ...]

    def table(self, name: str) -> TableInventory | None:
        return next((t for t in self.tables if t.name.lower() == name.lower()), None)

    @property
    def foreign_key_count(self) -> int:
        return sum(len(t.foreign_keys) for t in self.tables)


class SourceInventory(_Record):
    source_id: str
    engine: str
    schemas: tuple[SchemaInventory, ...]
    missing_schemas: tuple[str, ...] = ()  # listed in config, not found in the source
    other_schemas: dict[str, int] = {}  # found but not listed in config -> number of tables

    def schema(self, name: str) -> SchemaInventory | None:
        return next((s for s in self.schemas if s.name.lower() == name.lower()), None)


class TableRow(_Record):
    """One table across all copies. None means the table is missing in that copy."""

    table: str
    row_counts: dict[str, int | None]
    foreign_key_counts: dict[str, int | None]

    @property
    def rows_match(self) -> bool:
        counts = list(self.row_counts.values())
        return None not in counts and len(set(counts)) == 1


class ForeignKeyRow(_Record):
    """One foreign key (by case-insensitive signature) and the copies that declare it."""

    table: str
    columns: tuple[str, ...]
    ref_schema: str | None = None  # set only when the key points into another schema
    ref_table: str
    ref_columns: tuple[str, ...]
    present_in: dict[str, bool]

    @property
    def everywhere(self) -> bool:
        return all(self.present_in.values())


class SchemaComparison(_Record):
    schema_name: str
    labels: tuple[str, ...]
    tables: tuple[TableRow, ...]
    foreign_keys: tuple[ForeignKeyRow, ...]

    def missing_foreign_keys(self, have: str, lack: str) -> list[ForeignKeyRow]:
        """Foreign keys declared in copy `have` but not in copy `lack`."""
        return [fk for fk in self.foreign_keys if fk.present_in[have] and not fk.present_in[lack]]


def _tables_by_key(inventory: SchemaInventory | None, label: str) -> dict[str, TableInventory]:
    if inventory is None:
        return {}
    tables: dict[str, TableInventory] = {}
    for table in inventory.tables:
        key = table.name.lower()
        if key in tables:
            raise ValueError(
                f"{label}: schema {inventory.name!r} has tables {tables[key].name!r} and "
                f"{table.name!r}, which differ only in case; they cannot be matched to other copies"
            )
        tables[key] = table
    return tables


def compare_schema(schema: str, copies: Mapping[str, SchemaInventory | None]) -> SchemaComparison:
    """Compare copies of one database. `copies` maps a label (e.g. a source id) to its inventory,
    or to None when that copy does not have the schema at all."""
    labels = tuple(copies)
    tables = {label: _tables_by_key(inv, label) for label, inv in copies.items()}

    table_rows = []
    for key in sorted({k for by_key in tables.values() for k in by_key}):
        found = {label: tables[label].get(key) for label in labels}
        display = next(t.name for t in found.values() if t is not None)
        table_rows.append(
            TableRow(
                table=display,
                row_counts={lb: (t.row_count if t else None) for lb, t in found.items()},
                foreign_key_counts={
                    lb: (len(t.foreign_keys) if t else None) for lb, t in found.items()
                },
            )
        )

    signatures: dict[tuple, dict[str, bool]] = {}
    for label in labels:
        for table in tables[label].values():
            for fk in table.foreign_keys:
                present = signatures.setdefault(
                    fk.signature(table.name), dict.fromkeys(labels, False)
                )
                present[label] = True
    fk_rows = [
        ForeignKeyRow(
            table=sig[0],
            columns=sig[1],
            ref_schema=sig[2] or None,
            ref_table=sig[3],
            ref_columns=sig[4],
            present_in=present,
        )
        for sig, present in sorted(signatures.items())
    ]
    return SchemaComparison(
        schema_name=schema, labels=labels, tables=tuple(table_rows), foreign_keys=tuple(fk_rows)
    )


ProposalAction = Literal[
    "add",  # can be added as is
    "blocked_orphans",  # some rows reference values that do not exist; adding would fail
    "blocked_not_unique",  # referenced columns are not a primary/unique key in this engine
    "blocked_missing",  # table or column missing in this copy
    "check_failed",  # the orphan check itself failed (for example, a type mismatch)
]


class ForeignKeyProposal(_Record):
    """A foreign key that the reference declares but a source lacks, and whether it could be
    added. Proposals are never applied by the code."""

    source_id: str
    schema_name: str
    table: str
    columns: tuple[str, ...]
    ref_table: str
    ref_columns: tuple[str, ...]
    action: ProposalAction
    reason: str
    orphan_rows: int | None = None
    ddl: str | None = None


class InspectReport(_Record):
    format_version: str = FORMAT_VERSION
    reference_label: str
    reference: tuple[SchemaInventory, ...]
    sources: tuple[SourceInventory, ...]
    comparisons: tuple[SchemaComparison, ...]
    proposals: tuple[ForeignKeyProposal, ...]
    warnings: tuple[str, ...]
