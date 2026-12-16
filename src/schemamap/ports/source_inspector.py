"""Port for the M1 data checks: read-only inspection of one database server or file."""

from typing import Protocol

from schemamap.core.inventory import ForeignKey, SchemaInventory


class SourceError(RuntimeError):
    """A source could not be reached or a query on it failed. The message never contains a
    password."""


class SourceInspector(Protocol):
    engine: str

    def schema_names(self) -> list[str]:
        """Non-system schemas: PostgreSQL schemas, MySQL databases, SQLite's `main`."""
        ...

    def table_names(self, schema: str) -> list[str]: ...

    def inventory(self, schema: str) -> SchemaInventory:
        """Tables with columns, row counts, primary, unique and foreign keys."""
        ...

    def count_orphans(self, schema: str, table: str, fk: ForeignKey) -> int:
        """Rows of `table` whose non-null `fk` values have no match in the referenced table."""
        ...

    def foreign_key_ddl(self, schema: str, table: str, fk: ForeignKey, name: str) -> str:
        """The statement that would add `fk` in this engine's dialect. Rendered, never run."""
        ...

    def close(self) -> None: ...
