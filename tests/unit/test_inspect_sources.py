"""The inspect-sources stage end to end on SQLite files: a reference copy with foreign keys, one
copy without foreign keys, one copy with a missing row."""

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from schemamap.adapters.sources.sqlalchemy_source import SqlAlchemySource
from schemamap.core.inventory import ForeignKey, InspectReport
from schemamap.offline import inspect_sources


class SqliteWithDdl(SqlAlchemySource):
    """SQLite cannot render ALTER TABLE ... ADD CONSTRAINT; the stage only needs some text."""

    def foreign_key_ddl(self, schema: str, table: str, fk: ForeignKey, name: str) -> str:
        return f"ADD {name}"


@pytest.fixture
def setup(shop_sqlite: Callable[..., Path]):
    reference = shop_sqlite("reference.sqlite")
    sources = {
        "no_fks": SqliteWithDdl.from_sqlite_file(shop_sqlite("a.sqlite", foreign_keys=False)),
        "short": SqliteWithDdl.from_sqlite_file(shop_sqlite("b.sqlite", skip_rows={"district": 1})),
    }
    include = {"no_fks": ["main"], "short": ["main", "ghost"]}

    def open_reference(schema: str):
        return SqlAlchemySource.from_sqlite_file(reference) if schema == "main" else None

    yield sources, include, open_reference
    for source in sources.values():
        source.close()


def test_report_finds_every_difference(setup):
    report = inspect_sources.inspect_sources(*setup)
    main = next(c for c in report.comparisons if c.schema_name == "main")
    district = next(r for r in main.tables if r.table == "district")
    assert district.row_counts == {"reference": 2, "no_fks": 2, "short": 1}

    warnings = "\n".join(report.warnings)
    assert "short: schema 'ghost' is listed in config but not found" in warnings
    assert "ghost: no reference copy found" in warnings
    assert "no_fks.main: NO foreign keys declared" in warnings
    assert "main.district: row counts differ (reference=2, no_fks=2, short=1)" in warnings
    assert "main: 3 foreign key(s) in reference are missing from no_fks" in warnings


def test_missing_foreign_keys_get_a_proposal(setup):
    report = inspect_sources.inspect_sources(*setup)
    actions = {(p.source_id, p.table): p.action for p in report.proposals}
    assert actions == {
        ("no_fks", "Account"): "blocked_orphans",  # district 3 does not exist
        ("no_fks", "line"): "add",
        ("no_fks", "note"): "blocked_orphans",  # composite key with one orphan
    }
    add = next(p for p in report.proposals if p.action == "add")
    assert add.ddl == "ADD line_account_id_fkey" and add.orphan_rows == 0


def test_run_writes_report_files_and_manifest(setup, tmp_path: Path):
    config = tmp_path / "sources.yaml"
    config.write_text("x: 1\n")
    report, run_dir, markdown = inspect_sources.run(*setup, tmp_path / "artifacts", [config])

    assert sorted(p.name for p in run_dir.iterdir()) == [
        "fk_proposal_no_fks.sql",
        "fk_proposal_short.sql",
        "inspect_sources.json",
        "inspect_sources.md",
        "manifest.json",
    ]
    loaded = InspectReport.model_validate_json((run_dir / "inspect_sources.json").read_text())
    assert loaded == report
    manifest = json.loads((run_dir / "manifest.json").read_text())
    assert manifest["stage"] == "inspect-sources"
    assert manifest["counts"]["fk_proposals"] == 3
    assert str(config) in manifest["config_files"]
    assert "| main | 4 / 4 / 4 |" in markdown
    sql = (run_dir / "fk_proposal_no_fks.sql").read_text()
    assert "ADD line_account_id_fkey" in sql
    assert "-- ADD account_district_id_fkey" in sql  # blocked: commented out
