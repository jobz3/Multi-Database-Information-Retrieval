"""Per-engine settings for the SQLAlchemy source adapter."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType


@dataclass(frozen=True)
class EngineSettings:
    system_schemas: frozenset[str]
    system_schema_prefixes: tuple[str, ...] = ()
    # DBAPI connect arguments that make every session read-only (sources are never written to).
    read_only_connect_args: Mapping[str, str] = field(default_factory=dict)

    def is_system_schema(self, name: str) -> bool:
        lowered = name.lower()
        return lowered in self.system_schemas or lowered.startswith(self.system_schema_prefixes)


POSTGRESQL = EngineSettings(
    system_schemas=frozenset({"pg_catalog", "information_schema"}),
    system_schema_prefixes=("pg_toast", "pg_temp"),
    read_only_connect_args=MappingProxyType({"options": "-c default_transaction_read_only=on"}),
)

MYSQL = EngineSettings(
    system_schemas=frozenset({"mysql", "sys", "performance_schema", "information_schema"}),
    read_only_connect_args=MappingProxyType({"init_command": "SET SESSION TRANSACTION READ ONLY"}),
)

# SQLite is opened read-only through the URL (?mode=ro&uri=true), see SqlAlchemySource.
SQLITE = EngineSettings(system_schemas=frozenset({"temp"}))

SETTINGS: Mapping[str, EngineSettings] = MappingProxyType(
    {"postgresql": POSTGRESQL, "mysql": MYSQL, "sqlite": SQLITE}
)
