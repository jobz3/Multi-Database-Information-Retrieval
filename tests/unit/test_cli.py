import pytest

from schemamap import __version__
from schemamap.cli.main import main


def test_version_flag(capsys: pytest.CaptureFixture[str]):
    with pytest.raises(SystemExit) as exit_info:
        main(["--version"])
    assert exit_info.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_no_command_prints_help(capsys: pytest.CaptureFixture[str]):
    assert main([]) == 0
    assert "usage: schemamap" in capsys.readouterr().out


SOURCES = """
sources:
  src:
    engine: postgresql
    url_env: SCHEMAMAP_TEST_UNSET_URL
    trino_catalog: src
    include_schemas: [a]
"""
OFFLINE = "paths: {artifacts: out}\ninspect: {reference_sqlite: 'ref/{schema}.sqlite'}\n"


def test_inspect_sources_reports_missing_env_variable(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)  # no .env here
    monkeypatch.delenv("SCHEMAMAP_TEST_UNSET_URL", raising=False)
    (tmp_path / "s.yaml").write_text(SOURCES)
    (tmp_path / "o.yaml").write_text(OFFLINE)
    code = main(["inspect-sources", "--sources", "s.yaml", "--offline", "o.yaml"])
    assert code == 2
    assert "SCHEMAMAP_TEST_UNSET_URL is not set" in capsys.readouterr().err


def test_inspect_sources_reports_invalid_config(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "s.yaml").write_text(SOURCES.replace("postgresql", "oracle"))
    code = main(["inspect-sources", "--sources", "s.yaml", "--offline", "o.yaml"])
    assert code == 2
    assert "sources.src.engine" in capsys.readouterr().err
