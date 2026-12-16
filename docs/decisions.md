# Decisions

One entry per decision: ID, date, decision, why, alternatives, evidence. Newest at the bottom.
A decision that is later changed gets a new entry that names the one it replaces.

---

### D-001 · Files are the source of truth; the graph is a projection
- **Date:** 2026-12-16 (M0)
- **Decision:** every pipeline stage reads files and writes files. Neo4j only receives a finished
  map and can be wiped and rebuilt at any time. Nothing is fixed in the graph by hand.
- **Why:** reproducibility. The map for each condition (L0–L3) must be rebuildable from the
  databases plus the curated decisions in git, and diffable between runs.
- **Alternatives:** edit the graph directly and export it (not reproducible, hard to review).
- **Evidence:** spec principle P1. `.gitignore` excludes `artifacts/` (generated) but not
  `curation/` (human decisions).

### D-002 · The core is technology-free
- **Date:** 2026-12-16 (M0)
- **Decision:** `schemamap.core` imports no database driver, no Neo4j, no graph library and no
  model client. `ports` depend only on `core`; `offline` on `ports` and `core`; only `adapters`
  touch the outside world.
- **Why:** swapping a database, model or graph store must need a new adapter or config only, and
  most tests must run without Docker.
- **Alternatives:** none considered; this is spec principle P3.
- **Evidence:** `tests/unit/test_architecture.py` parses every module and fails on a forbidden
  import. Verified by planting `import sqlalchemy` in `core`: the test failed as expected.

### D-003 · Logical source names in IDs
- **Date:** 2026-12-16 (M0)
- **Decision:** IDs are `source.schema.table` and `source.schema.table.column`, where `source` is a
  logical name from config (for example `bird_pg`, `bird_my`), never a host name. IDs are
  lower-case; the physical name with its original case is stored separately.
- **Why:** the same map must work when sources move (localhost, Docker service names, the split
  benchmark databases) without changing any ID.
- **Alternatives:** host- or URL-based IDs (break when the connection changes).
- **Evidence:** spec principle P4. Implemented and tested in M2.

### D-004 · Packaging with uv: `pyproject.toml` + `uv.lock`
- **Date:** 2026-12-16 (M0)
- **Decision:**
  - Dependencies are declared in `pyproject.toml` and pinned in `uv.lock`. `requirements.txt` is
    an export of the lock (`make lock`), kept for pip users and the `Dockerfile`.
  - Runtime dependencies are added in the milestone that first needs them. M0 has SQLAlchemy,
    PyMySQL and psycopg 3, because `scripts/split_bird.py` uses them and M1 needs them.
  - `datasets` is an optional extra (`bench`), only for `scripts/retrieve_bird_hf.py`.
  - psycopg 3 replaces psycopg2, as the spec asks; the splitter's docstring already used
    `postgresql+psycopg://`, which needs psycopg 3.
  - `requires-python = ">=3.11"`. No `.python-version` file, because pyenv would read it and switch
    the interpreter away from the `.thesis` virtualenv. uv picked CPython 3.12.12.
- **Why:** one source of truth for versions, and one command from a fresh clone (`make check`).
- **Alternatives:** keep the old `pip freeze` file (no separation between direct and indirect
  dependencies; it contained the unrelated `huggingface==0.0.1` package); pip-tools (needs an
  extra tool, and uv was already installed).
- **Evidence:** fresh-clone simulation: `make check` installs from the lock, lint passes, 14 tests
  pass.
- **Note:** `uv run` uses the project's `.venv`. To install into the active pyenv env instead, use
  `uv sync --active`.

### D-005 · CLI built on argparse
- **Date:** 2026-12-16 (M0)
- **Decision:** the `schemamap` command uses the standard library's argparse, with one
  subcommand per stage, added milestone by milestone.
- **Why:** the CLI is thin by rule (no logic), so a framework adds a dependency without much gain.
- **Alternatives:** click, typer.
- **Evidence:** `tests/unit/test_cli.py`.

### D-006 · What happens to the existing code
- **Date:** 2026-12-16 (M0)
- **Decision:**
  - `src/bird_data_splitter.py` → `scripts/split_bird.py`: the name the specs use. Code
    unchanged except formatting.
  - `src/retrieve.py` → `scripts/retrieve_bird_hf.py`: a one-off data script (benchmark track).
  - `src/adapters/{psql,mysql,neo4j}_adapter.py` stay where they are until they are refactored:
    PG and MySQL into one SQLAlchemy-Inspector source adapter in M4; Neo4j into the graph store
    adapter in M7. They are excluded from lint until then. psycopg2, which `psql_adapter.py` imports,
    is no longer installed (D-004); that is fine because nothing imports this file.
  - Removed from `neo4j_adapter.py`: an unused module-level driver with the password `"password"`
    written in the code.
  - `compose.yml` stays in the repository root until E0 (adding Trino), when it moves to `docker/`
    as in the spec layout. Moving it changes the compose project name and so the volume names;
    that is better done once, together with the Trino work.
- **Why:** the spec asks to reuse and refactor, not rewrite. Moving the adapters now and rewriting
  them later would only add churn.
- **Alternatives:** move the adapters into `src/schemamap/adapters/legacy/` now.
- **Evidence:** `docs/changelog.md`, 2026-12-16 17:56.

### D-007 · The build specs live in the repository
- **Date:** 2026-12-16 (M0)
- **Decision:** both build specs are kept in `docs/specs/`, unchanged.
- **Why:** they refer to each other by file name, and every later session and reviewer should work
  from the same, versioned brief.
- **Alternatives:** keep them outside git.
- **Evidence:** `docs/specs/offline_map_build_spec.md`, `docs/specs/full_project_build_spec.md`.

### D-008 · `offline` never imports `adapters`; the CLI wires them (provisional)
- **Date:** 2026-12-16 (M0)
- **Decision:** the architecture test forbids `schemamap.offline` from importing
  `schemamap.adapters`, following the spec rule "offline uses ports and core". Something must still
  build adapters from config and hand them to the stages; the plan is that `schemamap.cli` does
  this, as the composition root.
- **Why:** keeps every stage testable with fake adapters and no Docker.
- **Alternatives:** a small factory module inside `adapters/` that `cli` calls. To be settled in M4,
  when the first real adapter is wired.
- **Evidence:** `tests/unit/test_architecture.py` (`FORBIDDEN_LAYERS`).

### D-009 · Sources are opened read-only at the database level
- **Date:** 2026-12-16 (M1)
- **Decision:** every session the source adapter opens is read-only: PostgreSQL through
  `default_transaction_read_only=on`, MySQL through `SET SESSION TRANSACTION READ ONLY`, SQLite
  through `?mode=ro`. A contract test sends a write probe (`UPDATE … WHERE false`, never committed)
  and expects each engine's read-only error code.
- **Why:** the spec forbids writing to the loaded databases. The MySQL source connects as `root`
  (as in the spec's example URL), so the guard must not depend on user permissions.
- **Alternatives:** a dedicated read-only database user (better least privilege; can be added
  later, together with the guard).
- **Evidence:** `tests/contract/test_source_read_only.py` passes on SQLite, PostgreSQL and MySQL.

### D-010 · M1 has its own small port; M4 adds `SchemaSource`
- **Date:** 2026-12-16 (M1)
- **Decision:** the data checks use a port `SourceInspector` (schemas, tables, inventory with row
  counts and keys, orphan count, rendering of FK DDL). The SQLAlchemy adapter implements it. M4 adds
  the `SchemaSource` port for extraction into the catalog; the same adapter class will implement
  both (spec, section 11).
- **Why:** M1 needs only a summary, not the full catalog structure, which is defined in M2.
  Designing `SchemaSource` now would mean guessing the catalog format.
- **Alternatives:** define `SchemaSource` now and reshape it in M4.
- **Evidence:** `src/schemamap/ports/source_inspector.py`.

### D-011 · Connection URLs in `.env` as references; the CLI loads `.env`
- **Date:** 2026-12-16 (M1)
- **Decision:** `BIRD_PG_URL` and `BIRD_MY_URL` are written in `.env` as `${POSTGRES_PASSWORD}`-style
  references to the values compose already uses, and python-dotenv expands them. The CLI loads
  `.env` from the working directory; variables already set in the environment win.
- **Why:** each password is written once; `configs/sources.yaml` names only the variable.
- **Alternatives:** export the variables by hand in every shell.
- **Evidence:** `.env.example`; `tests/unit/test_cli.py` (missing variable gives a clear error).

### D-012 · M1 findings: both dumps are incomplete, in different ways (decision pending)
- **Date:** 2026-12-16 (M1)
- **Finding** (details in `notebook.md` N-004):
  - Same 75 tables in SQLite, PostgreSQL and MySQL.
  - PostgreSQL rows equal SQLite's everywhere. MySQL lacks 971 rows in 3 databases.
  - Foreign keys: SQLite 104, PostgreSQL 87, MySQL 74 (one of them broken).
  - FKs are present in both dumps but not complete: no FKs at all in `bird_pg.debit_card_specializing`
    and in `bird_my.card_games`.
- **Decision so far:** nothing in the source databases is changed. The FK proposal is generated
  (`fk_proposal_*.sql`) but **not applied**.
- **Why it matters:** routes inside a database come from foreign keys (M6). Where keys are
  missing, the map has no route, and the read-contract tests must show that clearly.
- **Open, for the author:**
  1. **Reference copies.** Keep them as loaded (realistic: real databases often lack declared
     keys) or apply the "add" part of the proposal (4 keys in PostgreSQL, 27 in MySQL)? Applying
     them writes to the loaded data, so it needs explicit approval.
  2. **The split benchmark** (full spec, B4) loads from the SQLite originals, not from these dumps.
     So the dumps' row and key defects do not reach the experiments. Recommended: take keys for the
     split from the SQLite declarations and record which could not be kept (orphans,
     non-unique targets).
- **Evidence:** `artifacts/20261216-183254-inspect-sources/` (gitignored; re-create with
  `schemamap inspect-sources`).
