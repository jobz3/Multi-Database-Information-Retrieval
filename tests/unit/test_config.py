from pathlib import Path

import pytest

from schemamap.core.config import (
    ConfigError,
    OfflineConfig,
    SourcesConfig,
    load_config,
)

REPO = Path(__file__).resolve().parents[2]


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "config.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_repository_configs_are_valid():
    sources = load_config(REPO / "configs/sources.yaml", SourcesConfig)
    offline = load_config(REPO / "configs/offline.yaml", OfflineConfig)
    assert set(sources.sources) == {"bird_pg", "bird_my"}
    assert len(sources.sources["bird_pg"].include_schemas) == 11
    assert sources.sources["bird_pg"].include_schemas == sources.sources["bird_my"].include_schemas
    assert offline.inspect.reference_path("toxicology", REPO).name == "toxicology.sqlite"


SOURCE = """
sources:
  {name}:
    engine: postgresql
    url_env: SOME_URL
    trino_catalog: cat
    include_schemas: [a]
"""


def test_source_names_must_be_logical_ids(tmp_path: Path):
    with pytest.raises(ConfigError, match="lower-case logical names.*Bird_PG"):
        load_config(write(tmp_path, SOURCE.format(name="Bird_PG")), SourcesConfig)


def test_unknown_keys_are_rejected_with_their_location(tmp_path: Path):
    text = SOURCE.format(name="ok") + "    colour: blue\n"
    with pytest.raises(ConfigError, match=r"sources\.ok\.colour: Extra inputs are not permitted"):
        load_config(write(tmp_path, text), SourcesConfig)


def test_duplicate_schemas_are_rejected(tmp_path: Path):
    text = SOURCE.format(name="ok").replace("[a]", "[a, A]")
    with pytest.raises(ConfigError, match="listed more than once"):
        load_config(write(tmp_path, text), SourcesConfig)


def test_reference_pattern_needs_placeholder(tmp_path: Path):
    text = "paths: {artifacts: out}\ninspect: {reference_sqlite: data/x.sqlite}\n"
    with pytest.raises(ConfigError, match=r"\{schema\}"):
        load_config(write(tmp_path, text), OfflineConfig)


def test_missing_file_is_a_config_error(tmp_path: Path):
    with pytest.raises(ConfigError, match="cannot read"):
        load_config(tmp_path / "nope.yaml", SourcesConfig)
