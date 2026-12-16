"""`schemamap` command. One subcommand per pipeline stage, added milestone by milestone
(docs/specs/offline_map_build_spec.md, section 7).

This module is also the composition root (decisions D-008): it reads config, builds adapters and
hands them to the stages in schemamap.offline. It holds no pipeline logic.
"""

import argparse
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from dotenv import load_dotenv

from schemamap import __version__
from schemamap.adapters.sources.sqlalchemy_source import SqlAlchemySource
from schemamap.core.config import ConfigError, OfflineConfig, SourcesConfig, load_config
from schemamap.offline import inspect_sources
from schemamap.ports.source_inspector import SourceError

DEFAULT_SOURCES = Path("configs/sources.yaml")
DEFAULT_OFFLINE = Path("configs/offline.yaml")


def _source_url(source_id: str, url_env: str) -> str:
    url = os.environ.get(url_env)
    if not url:
        raise ConfigError(
            f"source {source_id!r}: environment variable {url_env} is not set "
            "(add it to .env, see .env.example)"
        )
    return url


def _cmd_inspect_sources(args: argparse.Namespace) -> int:
    sources_cfg = load_config(args.sources, SourcesConfig)
    offline_cfg = load_config(args.offline, OfflineConfig)
    inspectors = {
        sid: SqlAlchemySource(cfg.engine, _source_url(sid, cfg.url_env))
        for sid, cfg in sources_cfg.sources.items()
    }

    def open_reference(schema: str) -> SqlAlchemySource | None:
        path = offline_cfg.inspect.reference_path(schema, Path.cwd())
        return SqlAlchemySource.from_sqlite_file(path) if path.is_file() else None

    try:
        _, run_dir, markdown = inspect_sources.run(
            inspectors,
            {sid: cfg.include_schemas for sid, cfg in sources_cfg.sources.items()},
            open_reference,
            offline_cfg.paths.artifacts,
            [args.sources, args.offline],
        )
    finally:
        for inspector in inspectors.values():
            inspector.close()
    print(markdown)
    print(f"Written to {run_dir}/")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="schemamap",
        description="Build the offline schema map of the source databases (thesis, Part 1).",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", metavar="COMMAND")

    inspect_cmd = commands.add_parser(
        "inspect-sources",
        help="read-only data checks: schemas, tables, rows, foreign keys vs. the SQLite originals",
    )
    inspect_cmd.add_argument("--sources", type=Path, default=DEFAULT_SOURCES)
    inspect_cmd.add_argument("--offline", type=Path, default=DEFAULT_OFFLINE)
    inspect_cmd.set_defaults(handler=_cmd_inspect_sources)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 0
    load_dotenv(Path(".env"), override=False)  # working directory; real env variables win
    try:
        return args.handler(args)
    except ConfigError as exc:
        print(f"configuration error: {exc}", file=sys.stderr)
        return 2
    except SourceError as exc:
        print(f"source error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
