"""M1 data checks (`schemamap inspect-sources`): read-only.

For each configured source: schemas, tables, row counts and foreign keys. Each listed schema is
compared with its reference copy (the SQLite original) and with the other sources. Foreign keys
that the reference declares but a source lacks get a proposal for how to add them, which is
written to a file and never applied.
"""

from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import get_args

from schemamap.core.inventory import (
    ForeignKey,
    ForeignKeyProposal,
    ForeignKeyRow,
    InspectReport,
    ProposalAction,
    SchemaComparison,
    SchemaInventory,
    SourceInventory,
    compare_schema,
)
from schemamap.offline.run import new_run_dir, write_manifest
from schemamap.ports.source_inspector import SourceError, SourceInspector

REFERENCE = "reference"
STAGE = "inspect-sources"


def _source_inventory(
    source_id: str, inspector: SourceInspector, include: Sequence[str]
) -> SourceInventory:
    found = {name.lower(): name for name in inspector.schema_names()}
    wanted = {name.lower() for name in include}
    schemas = tuple(inspector.inventory(found[s.lower()]) for s in include if s.lower() in found)
    other = {
        name: len(inspector.table_names(name))
        for key, name in sorted(found.items())
        if key not in wanted
    }
    return SourceInventory(
        source_id=source_id,
        engine=inspector.engine,
        schemas=schemas,
        missing_schemas=tuple(s for s in include if s.lower() not in found),
        other_schemas={name: n for name, n in other.items() if n > 0},
    )


def _reference_inventory(
    schema: str, open_reference: Callable[[str], SourceInspector | None], warnings: list[str]
) -> SchemaInventory | None:
    inspector = open_reference(schema)
    if inspector is None:
        warnings.append(f"{schema}: no reference copy found; compared between sources only")
        return None
    try:
        names = inspector.schema_names()
        if len(names) != 1:
            warnings.append(f"{schema}: reference copy has schemas {names}, expected exactly one")
            return None
        return inspector.inventory(names[0]).model_copy(update={"name": schema})
    finally:
        inspector.close()


def _constraint_name(table: str, columns: Sequence[str]) -> str:
    return f"{table}_{'_'.join(columns)}_fkey".lower()[:60]


def _propose(
    source_id: str,
    inspector: SourceInspector,
    schema: SchemaInventory,
    row: ForeignKeyRow,
) -> ForeignKeyProposal:
    base = {
        "source_id": source_id,
        "schema_name": schema.name,
        "table": row.table,
        "columns": row.columns,
        "ref_table": row.ref_table,
        "ref_columns": row.ref_columns,
    }
    child, parent = schema.table(row.table), schema.table(row.ref_table)
    if child is None or parent is None:
        missing = row.table if child is None else row.ref_table
        return ForeignKeyProposal(
            **base, action="blocked_missing", reason=f"table {missing} missing"
        )
    columns = [child.column(c) for c in row.columns]
    ref_columns = [parent.column(c) for c in row.ref_columns]
    if None in columns or None in ref_columns:
        return ForeignKeyProposal(**base, action="blocked_missing", reason="column missing")
    fk = ForeignKey(columns=tuple(columns), ref_table=parent.name, ref_columns=tuple(ref_columns))
    base.update(
        table=child.name, columns=fk.columns, ref_table=parent.name, ref_columns=fk.ref_columns
    )
    if not parent.has_unique_key(fk.ref_columns):
        return ForeignKeyProposal(
            **base,
            action="blocked_not_unique",
            reason=(
                f"{parent.name}({', '.join(fk.ref_columns)}) is not a primary or unique key here; "
                "PostgreSQL and MySQL require one before a foreign key can point to it"
            ),
        )
    try:
        orphans = inspector.count_orphans(schema.name, child.name, fk)
    except SourceError as exc:
        return ForeignKeyProposal(**base, action="check_failed", reason=str(exc))
    ddl = inspector.foreign_key_ddl(
        schema.name, child.name, fk, _constraint_name(child.name, fk.columns)
    )
    if orphans:
        return ForeignKeyProposal(
            **base,
            action="blocked_orphans",
            reason=f"{orphans} rows of {child.name} point to values missing from {parent.name}",
            orphan_rows=orphans,
            ddl=ddl,
        )
    return ForeignKeyProposal(
        **base, action="add", reason="key is unique, no orphan rows", orphan_rows=0, ddl=ddl
    )


def _comparison_warnings(comparison: SchemaComparison) -> list[str]:
    warnings = []
    for row in comparison.tables:
        if not row.rows_match:
            counts = ", ".join(
                f"{label}={'missing' if n is None else n}" for label, n in row.row_counts.items()
            )
            warnings.append(f"{comparison.schema_name}.{row.table}: row counts differ ({counts})")
    for have in comparison.labels:
        for lack in comparison.labels:
            missing = comparison.missing_foreign_keys(have, lack) if have != lack else []
            if missing:
                warnings.append(
                    f"{comparison.schema_name}: {len(missing)} foreign key(s) in {have} "
                    f"are missing from {lack}"
                )
    return warnings


def _source_warnings(inventory: SourceInventory) -> list[str]:
    sid = inventory.source_id
    warnings = [
        f"{sid}: schema {s!r} is listed in config but not found" for s in inventory.missing_schemas
    ]
    warnings += [
        f"{sid}: schema {name!r} has {n} tables but is not listed in include_schemas"
        for name, n in inventory.other_schemas.items()
    ]
    for schema in inventory.schemas:
        if schema.foreign_key_count == 0:
            warnings.append(
                f"{sid}.{schema.name}: NO foreign keys declared; routes inside this database "
                "cannot come from foreign keys"
            )
        for table in schema.tables:
            for fk in table.foreign_keys:
                if fk.ref_schema is not None:
                    warnings.append(
                        f"{sid}.{schema.name}.{table.name}: foreign key points to another schema "
                        f"({fk.ref_schema}.{fk.ref_table})"
                    )
    return warnings


def inspect_sources(
    sources: Mapping[str, SourceInspector],
    include: Mapping[str, Sequence[str]],
    open_reference: Callable[[str], SourceInspector | None],
) -> InspectReport:
    """Build the report. `open_reference(schema)` returns an inspector on the reference copy of
    that schema, or None if there is none."""
    inventories = {sid: _source_inventory(sid, ins, include[sid]) for sid, ins in sources.items()}
    warnings = [w for inv in inventories.values() for w in _source_warnings(inv)]

    schema_names: dict[str, str] = {}
    for names in include.values():
        for name in names:
            schema_names.setdefault(name.lower(), name)

    references, comparisons, proposals = [], [], []
    for key in sorted(schema_names):
        schema = schema_names[key]
        reference = _reference_inventory(schema, open_reference, warnings)
        if reference is not None:
            references.append(reference)
        copies = {REFERENCE: reference} | {
            sid: inv.schema(schema) for sid, inv in inventories.items()
        }
        comparison = compare_schema(schema, copies)
        comparisons.append(comparison)
        warnings += _comparison_warnings(comparison)
        if reference is None:
            continue
        for sid, inspector in sources.items():
            target = inventories[sid].schema(schema)
            if target is not None:
                proposals += [
                    _propose(sid, inspector, target, row)
                    for row in comparison.missing_foreign_keys(REFERENCE, sid)
                ]

    return InspectReport(
        reference_label=REFERENCE,
        reference=tuple(references),
        sources=tuple(inventories.values()),
        comparisons=tuple(comparisons),
        proposals=tuple(proposals),
        warnings=tuple(warnings),
    )


def _fk_text(
    table: str,
    columns: Sequence[str],
    ref_table: str,
    ref_columns: Sequence[str],
    ref_schema: str | None = None,
) -> str:
    target = f"{ref_schema}.{ref_table}" if ref_schema else ref_table
    return f"{table}({', '.join(columns)}) → {target}({', '.join(ref_columns)})"


def _fmt(values: Mapping[str, object]) -> str:
    return " / ".join("–" if v is None else str(v) for v in values.values())


def render_markdown(report: InspectReport, run_id: str) -> str:
    labels = (report.reference_label, *(s.source_id for s in report.sources))
    out = [f"# Source inspection `{run_id}`", ""]
    out += [
        f"Copies compared: {', '.join(labels)} (the reference is the SQLite original).",
        "",
        "## Per database",
        "",
        f"| database | tables ({' / '.join(labels)}) | rows ({' / '.join(labels)}) "
        f"| row counts match | foreign keys ({' / '.join(labels)}) |",
        "|---|---|---|---|---|",
    ]
    for comp in report.comparisons:
        tables = {lb: sum(1 for r in comp.tables if r.row_counts[lb] is not None) for lb in labels}
        rows = {lb: sum(r.row_counts[lb] or 0 for r in comp.tables) for lb in labels}
        fks = {lb: sum(1 for f in comp.foreign_keys if f.present_in[lb]) for lb in labels}
        match = "yes" if all(r.rows_match for r in comp.tables) else "**no**"
        out.append(
            f"| {comp.schema_name} | {_fmt(tables)} | {_fmt(rows)} | {match} | {_fmt(fks)} |"
        )

    out += ["", "## Warnings", ""]
    out += [f"- {w}" for w in report.warnings] or ["- none"]

    differing = [(c, [f for f in c.foreign_keys if not f.everywhere]) for c in report.comparisons]
    out += ["", "## Foreign keys that differ between copies", ""]
    if not any(rows for _, rows in differing):
        out.append("None: every copy declares the same foreign keys.")
    for comp, rows in differing:
        if not rows:
            continue
        out += [
            f"### {comp.schema_name}",
            "",
            f"| foreign key | {' | '.join(labels)} |",
            "|---|" + "---|" * len(labels),
        ]
        for f in rows:
            key = _fk_text(f.table, f.columns, f.ref_table, f.ref_columns, f.ref_schema)
            out.append(
                f"| {key} | "
                + " | ".join("yes" if f.present_in[lb] else "**no**" for lb in labels)
                + " |"
            )
        out.append("")

    out += ["", "## Proposal for missing foreign keys (not applied)", ""]
    if not report.proposals:
        out.append("No foreign keys are missing compared with the reference.")
    else:
        actions = get_args(ProposalAction)
        out += [f"| source | {' | '.join(actions)} |", "|---|" + "---|" * len(actions)]
        for source in report.sources:
            mine = [p.action for p in report.proposals if p.source_id == source.source_id]
            out.append(
                f"| {source.source_id} | {' | '.join(str(mine.count(a)) for a in actions)} |"
            )
        out += ["", "| source | foreign key | action | reason |", "|---|---|---|---|"]
        for p in report.proposals:
            key = _fk_text(f"{p.schema_name}.{p.table}", p.columns, p.ref_table, p.ref_columns)
            out.append(f"| {p.source_id} | {key} | {p.action} | {p.reason} |")

    out += ["", "## Sources", ""]
    for source in report.sources:
        out += [
            f"### {source.source_id} ({source.engine})",
            "",
            "| schema | tables | rows | foreign keys |",
            "|---|---|---|---|",
        ]
        for s in source.schemas:
            rows = sum(t.row_count for t in s.tables)
            out.append(f"| {s.name} | {len(s.tables)} | {rows} | {s.foreign_key_count} |")
        for name in source.missing_schemas:
            out.append(f"| {name} | **not found** | | |")
        for name, n in source.other_schemas.items():
            out.append(f"| {name} (not listed) | {n} | | |")
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def render_proposal_sql(report: InspectReport, source_id: str) -> str:
    mine = [p for p in report.proposals if p.source_id == source_id]
    out = [
        f"-- Foreign keys declared in the reference (SQLite) but missing in {source_id}.",
        "-- PROPOSAL ONLY: generated by `schemamap inspect-sources`, never applied by the code.",
        "",
        "-- Can be added as is (referenced key is unique, no orphan rows):",
    ]
    out += [p.ddl for p in mine if p.action == "add" and p.ddl] or ["-- (none)"]
    out += ["", "-- Would fail as is: some rows point to values that do not exist (commented out):"]
    for p in mine:
        if p.action == "blocked_orphans" and p.ddl:
            out += [f"-- {p.reason}", f"-- {p.ddl}"]
    out += ["", "-- Cannot be added (reason only):"]
    out += [
        f"-- {_fk_text(f'{p.schema_name}.{p.table}', p.columns, p.ref_table, p.ref_columns)}: "
        f"{p.action}: {p.reason}"
        for p in mine
        if p.action in ("blocked_not_unique", "blocked_missing", "check_failed")
    ]
    return "\n".join(out) + "\n"


def run(
    sources: Mapping[str, SourceInspector],
    include: Mapping[str, Sequence[str]],
    open_reference: Callable[[str], SourceInspector | None],
    artifacts: Path,
    config_files: list[Path],
) -> tuple[InspectReport, Path, str]:
    """Inspect, then write report JSON + Markdown, one proposal SQL file per source and the
    manifest into a new run folder. Returns the report, the run folder and the Markdown."""
    started_at = datetime.now().astimezone()
    report = inspect_sources(sources, include, open_reference)
    run_id, run_dir = new_run_dir(artifacts, STAGE, started_at)

    markdown = render_markdown(report, run_id)
    files = {
        "inspect_sources.json": report.model_dump_json(indent=2) + "\n",
        "inspect_sources.md": markdown,
    }
    for source in report.sources:
        files[f"fk_proposal_{source.source_id}.sql"] = render_proposal_sql(report, source.source_id)
    for name, content in files.items():
        (run_dir / name).write_text(content, encoding="utf-8")

    write_manifest(
        run_dir,
        run_id=run_id,
        stage=STAGE,
        started_at=started_at,
        finished_at=datetime.now().astimezone(),
        config_files=config_files,
        outputs=sorted(files),
        counts={
            "sources": len(report.sources),
            "schemas": len(report.comparisons),
            "warnings": len(report.warnings),
            "fk_proposals": len(report.proposals),
        },
    )
    return report, run_dir, markdown
