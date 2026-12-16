"""`schemamap` command. One subcommand per pipeline stage, added milestone by milestone
(docs/specs/offline_map_build_spec.md, section 7)."""

import argparse
from collections.abc import Sequence

from schemamap import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="schemamap",
        description="Build the offline schema map of the source databases (thesis, Part 1).",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_subparsers(dest="command", metavar="COMMAND")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    parser.parse_args(argv)
    # No stage commands yet (M0). Later milestones dispatch on the parsed command here.
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
