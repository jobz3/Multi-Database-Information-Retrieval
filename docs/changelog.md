# Changelog

A short, timestamped record of what changed, where and why. It lists changes, not code diffs;
`git log` and `git diff` hold the details. Newest entries at the top. Times are local (CET, UTC+1), taken from the clock or from
file modification times.

Related files: `decisions.md` (why a choice was made), `notebook.md` (observations about data and
environment), `ai_log.md` (what was built with Claude Code, per milestone).

---

## 2026-12-16

### 18:34 · M1 docs
- **Where:** `docs/notebook.md` (N-004, and a correction in N-003), `docs/decisions.md`
  (D-009 to D-012), `docs/ai_log.md`, `README.md`.
- **What:** M1 findings and open decisions. Correction: SQLite declares 104 distinct foreign keys,
  not 105 (`debit_card_specializing` declares one key twice).
- **Why:** M1 asks for the result to be summarised in `decisions.md`.

### 18:32–18:33 · M1 final run
- **Where:** `artifacts/20261216-183254-inspect-sources/` (gitignored).
- **What:** `schemamap inspect-sources` on both engines: report (JSON + Markdown), FK proposal SQL
  per source (not applied), manifest. Removed the earlier run `20261216-182839-…`, which was made
  before the fixes below.
- **Why:** M1 acceptance: a report for all 11 databases in both engines.

### 18:31–18:33 · M1 tests and fixes
- **Where:** `tests/conftest.py` (tiny SQLite "shop" database), `tests/unit/test_config.py`,
  `test_inventory.py`, `test_sqlalchemy_source.py`, `test_inspect_sources.py`, `test_cli.py`;
  `tests/contract/test_source_read_only.py`; `src/schemamap/core/inventory.py`.
- **What:** 54 tests, all passing. Live PostgreSQL/MySQL tests skip with a reason when the servers
  are not configured or not reachable (checked both cases). Two fixes came out of testing:
  - The report JSON could not be loaded back; derived fields are now computed, not stored.
  - A foreign key that points into another schema no longer counts as the same key as the
    reference's (this exposed MySQL's broken `League` key).
- **Why:** contract tests and tests without Docker (spec P9).

### 18:25–18:30 · M1 code: `schemamap inspect-sources`
- **Where:** `configs/sources.yaml`, `configs/offline.yaml`, `src/schemamap/core/config.py`,
  `core/inventory.py`, `ports/source_inspector.py`, `adapters/sources/engines.py`,
  `adapters/sources/sqlalchemy_source.py`, `offline/inspect_sources.py`, `offline/run.py`,
  `cli/main.py`.
- **What:** validated config, one read-only SQLAlchemy adapter for PostgreSQL, MySQL and SQLite,
  the inspection stage (inventory, comparison with SQLite, FK proposals), run folder with
  `manifest.json`, CLI command. First live run at 18:28.
- **Why:** milestone M1.

### 18:24 · Dependencies and connection URLs
- **Where:** `pyproject.toml`, `uv.lock`, `requirements.txt` (re-exported at 18:35), `.env` (2 lines
  added), `.env.example`.
- **What:** added pydantic, PyYAML, python-dotenv. `.env` gets `BIRD_PG_URL` and `BIRD_MY_URL` as
  `${…}` references to the existing passwords, with no password written twice (D-011).
- **Why:** config validation and connections for M1.

### 18:24 · BIRD split into one schema / database per BIRD database
- **Where:** PostgreSQL `bird_mini`, MySQL databases (Docker).
- **What:** `scripts/split_bird.py`, dry run checked, then `--apply`: 11 schemas or databases per
  engine, 75 tables moved in each. `public` (PG) and `BIRD` (MySQL) are now empty.
- **Why:** the layout the spec expects (one schema per BIRD database).

### 18:21–18:23 · Containers started and BIRD dumps loaded
- **Where:** Docker: `psql_data_store`, `mysql_data_store`, new volumes `thesis_psql_data`,
  `thesis_mysql_data`.
- **What:** `docker compose up -d postgres mysql`. PostgreSQL dump into new database `bird_mini`
  (owner lines filtered, 16 s); MySQL dump into new database `BIRD` (55 s). No errors. Neo4j not
  started (not needed before M7).
- **Why:** the databases had been removed before this session; M1 needs them (N-001, N-004).

### 18:07 · Split design: facts gathered (no code changes)
- **Where:** `docs/notebook.md` (N-003); raw SQLite files read only.
- **What:** counted declared FKs and FK-connected table groups per BIRD database, and questions
  that use 2+ tables.
- **Why:** to answer whether to split whole databases or tables between PostgreSQL and MySQL.

### 18:00 · M0 docs written
- **Where:** `docs/decisions.md`, `docs/notebook.md`, `docs/ai_log.md`, `docs/changelog.md` (this
  file), stubs `docs/catalog_format.md` and `docs/graph_model.md`, `README.md`.
- **What:** decisions D-001 to D-008; environment findings in the notebook; README gets a
  "Development" section below the existing two lines (those are kept).
- **Why:** M0 asks for docs stubs and the first decision entries; this changelog was requested.

### 17:59 · Read-only check of the raw BIRD files (no changes)
- **Where:** `data/raw/bird_minidev_raw/minidev/` (read only).
- **What:** compared table names in the 11 SQLite originals with the PostgreSQL and MySQL dumps;
  counted foreign-key statements in the dumps. Result in `notebook.md` (N-002).
- **Why:** the spec lists "do the dumps contain FKs?" as unknown, and the databases are not loaded
  right now (N-001), so the dump files were the only thing that could be checked.

### 17:58 · M0 acceptance run
- **Where:** a copy of only the files git would commit, in a scratch folder.
- **What:** `make check` in that copy created `.venv` from `uv.lock`, passed lint and 14 tests.
- **Why:** M0 acceptance: "a fresh clone installs and runs the test suite with one command".

### 17:58 · `requirements.txt` regenerated from the lock
- **Where:** `requirements.txt`.
- **What:** replaced the old `pip freeze` output with an export of `uv.lock` (`make lock`). Same
  key packages (datasets, SQLAlchemy, PyMySQL); adds psycopg 3, pytest, ruff; drops
  `psycopg2-binary` and `huggingface==0.0.1` (an unrelated placeholder package, not Hugging Face's
  library, which is `huggingface_hub`).
- **Why:** one source of truth for versions (D-004); the `Dockerfile` and pip users still work.

### 17:58 · Existing split script reformatted
- **Where:** `scripts/split_bird.py`.
- **What:** `ruff format` wrapped long lines. Whitespace only, no logic change. Usage examples in the
  docstring now say `python scripts/split_bird.py`.
- **Why:** pass the lint check.

### 17:56–17:57 · Package skeleton, tests and tooling (M0)
- **Where:** `pyproject.toml`, `uv.lock`, `Makefile`, `.gitignore`, `.env.example`,
  `src/schemamap/{core,ports,adapters/{sources,models,graph},offline,cli}/`,
  `src/schemamap/cli/main.py`, `tests/unit/test_architecture.py`, `tests/unit/test_cli.py`,
  empty `configs/conditions/`, `prompts/`, `curation/`, `tests/contract/`, `tests/fixtures/`.
- **What:**
  - Folder layout from the offline spec, section 5.
  - `schemamap` command (`schemamap --version`); stage commands come in later milestones.
  - Architecture test: `core`, `ports`, `offline` and `cli` may not import database drivers, Neo4j,
    networkx or model clients, and imports must point inward. Checked by planting a bad import:
    the test failed as it should, then the planted file was removed.
  - `.gitignore` now covers `data/`, `artifacts/`, `results/`, `.venv/`, caches (was: `.env`,
    `data/raw/*`).
  - `.env.example` lists the variable names that `compose.yml` reads, with no values.
- **Why:** milestone M0 of `docs/specs/offline_map_build_spec.md`.

### 17:56 · Existing code moved and cleaned
- **Where:** `src/bird_data_splitter.py` → `scripts/split_bird.py`; `src/retrieve.py` →
  `scripts/retrieve_bird_hf.py`; `src/adapters/neo4j_adapter.py`; empty `test/` removed
  (replaced by `tests/`).
- **What:** both scripts moved without code changes. In `neo4j_adapter.py`, removed one unused line
  that opened a Neo4j driver at import time with the password `"password"` written in the code.
- **Why:** the spec names `scripts/split_bird.py` and puts one-off data scripts in `scripts/`; the
  spec forbids passwords in code. The PG/MySQL/Neo4j adapters stay in `src/adapters/` until M4 and M7
  refactor them (D-006).

### 17:56 · Specs added to the repository
- **Where:** `docs/specs/offline_map_build_spec.md`, `docs/specs/full_project_build_spec.md`.
- **What:** copies of the two build specs, unchanged.
- **Why:** the specs refer to each other by file name; keeping them in git means every later session
  and reviewer works from the same version (D-007).

### until 17:56 · Repository and environment inspection (no changes)
- **What:** read all existing code and config; checked Docker, Python tooling and Ollama.
- **Finding:** the thesis containers and their data volumes do not exist, so no BIRD data is loaded
  in PostgreSQL, MySQL or Neo4j right now. Details in `notebook.md` (N-001). This blocks M1.
