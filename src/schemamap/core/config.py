"""Configuration models for `configs/*.yaml` (spec P8), validated on load."""

import re
from pathlib import Path
from typing import Literal, TypeVar

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

LOGICAL_ID = r"^[a-z][a-z0-9_]*$"

Engine = Literal["postgresql", "mysql", "sqlite"]


class ConfigError(ValueError):
    """A configuration file is missing, unreadable or invalid."""


class _Config(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class SourceConfig(_Config):
    engine: Engine
    url_env: str = Field(min_length=1)
    trino_catalog: str = Field(pattern=LOGICAL_ID)
    include_schemas: tuple[str, ...] = Field(min_length=1)

    @field_validator("include_schemas")
    @classmethod
    def _no_duplicates(cls, schemas: tuple[str, ...]) -> tuple[str, ...]:
        lowered = [s.lower() for s in schemas]
        duplicates = sorted({s for s in lowered if lowered.count(s) > 1})
        if duplicates:
            raise ValueError(f"listed more than once (case-insensitive): {duplicates}")
        return schemas


class SourcesConfig(_Config):
    sources: dict[str, SourceConfig] = Field(min_length=1)

    @field_validator("sources")
    @classmethod
    def _logical_ids(cls, sources: dict[str, SourceConfig]) -> dict[str, SourceConfig]:
        bad = sorted(name for name in sources if not re.fullmatch(LOGICAL_ID, name))
        if bad:
            raise ValueError(
                f"source names must be lower-case logical names matching {LOGICAL_ID}: {bad}"
            )
        return sources


class PathsConfig(_Config):
    artifacts: Path


class InspectConfig(_Config):
    reference_sqlite: str

    @field_validator("reference_sqlite")
    @classmethod
    def _has_placeholder(cls, pattern: str) -> str:
        if "{schema}" not in pattern:
            raise ValueError("must contain the placeholder {schema}")
        return pattern

    def reference_path(self, schema: str, base: Path) -> Path:
        return base / self.reference_sqlite.format(schema=schema)


class OfflineConfig(_Config):
    paths: PathsConfig
    inspect: InspectConfig


ModelT = TypeVar("ModelT", bound=BaseModel)


def load_config(path: Path, model: type[ModelT]) -> ModelT:
    """Read a YAML file into `model`. Every problem is raised as ConfigError naming the file."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ConfigError(f"{path}: cannot read ({exc.strerror})") from exc
    except yaml.YAMLError as exc:
        raise ConfigError(f"{path}: not valid YAML: {exc}") from exc
    try:
        return model.model_validate(data if data is not None else {})
    except ValidationError as exc:
        lines = [f"{path}: invalid configuration"]
        for err in exc.errors():
            where = ".".join(str(part) for part in err["loc"]) or "(top level)"
            lines.append(f"  {where}: {err['msg']}")
        raise ConfigError("\n".join(lines)) from exc
