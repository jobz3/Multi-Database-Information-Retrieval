# Build Spec: Offline Schema Map (Thesis, Part 1)

This file is the brief for Claude Code. It describes the whole thesis project for context, then specifies **Part 1, the offline part**, in enough detail to build it. Part 2 (the online question-answering pipeline) is described only so that Part 1 is built with the right interfaces. **Do not build Part 2.**

---

## 0. Instructions for Claude Code

- Build Part 1 milestone by milestone (section 9). Finish each milestone's acceptance test before starting the next.
- After each milestone: run the tests, update `docs/decisions.md` with any decision you made, and stop for review.
- **Existing code:** the repository already has adapters for PostgreSQL, MySQL and Neo4j, plus a retriever for BIRD Mini-Dev from Hugging Face. Read them first. Reuse and refactor them to fit this spec instead of rewriting them from scratch. List what you changed and why.
- **Databases hold real loaded data.** Never drop, truncate or rewrite tables in the source databases. The only writes allowed in Docker are to Neo4j (which is rebuilt from files) and to test databases or containers that the tests create themselves.
- **Do not guess facts about the data.** If something is unknown (for example whether the dumps contain foreign keys), write code that detects it and reports it.
- **Secrets** come from environment variables (`.env`, gitignored). Never write a password into config or code.
- Keep the core free of technology imports (see P3). Tests must mostly run without Docker.
- When a choice is not covered here, pick the simplest option that keeps the principles, record it in `docs/decisions.md`, and say so in your summary.

---

## 1. The project in one page

**Problem.** A question like "How many orders did customers in Bavaria place last quarter?" may need data from two separately built databases (PostgreSQL and MySQL). Trino can run one SQL query across both. What's missing is knowing which tables matter, what the columns mean, and which columns in different databases refer to the same thing.

**Idea.** A knowledge graph acts as a **map** of the databases. It stores tables, columns, meanings, foreign keys, and links between columns in different databases. Code uses the map to find the relevant tables and how to join them. Small local language models (via Ollama) only do the language parts.

**Research questions.**

| | Question | Compared |
|---|---|---|
| RQ1 | How much are cross-database links worth? | no links / automatically suggested links / checked links |
| RQ2 | Which architecture suits a small model best? | V1 brief with joins / V2 code-built joined view / V3 one sub-query per database |
| RQ3 | How close does the best small setup get to a large model with the raw schema? | accuracy, time, hardware |

**Two parts.**
- **Part 1, offline (this spec):** build the map, before any question is asked. Output: one map per link condition (L0–L3), reproducible from the databases plus curated decisions.
- **Part 2, online (not now):** question → key terms (small model) → search the map → find join route (shortest paths) → build a brief → small SQL model writes SQL → translate to Trino with sqlglot → run in Trino → answer with evidence.

**Benchmark.** BIRD Mini-Dev: 500 questions over 11 databases, available as SQLite, PostgreSQL and MySQL dumps. For the cross-database setting, each BIRD database is later split so some tables live in PostgreSQL and the rest in MySQL, with the linking columns renamed. That split is a separate track. Part 1 must work on it later through **config changes only**.

---

## 2. Current state (as of 2026-12-16)

- Docker containers running, ports published to the host:
  - PostgreSQL: container `psql_data_store`, port 5432, database `bird_mini`, user `user`.
  - MySQL: port 3306. BIRD was loaded into database `BIRD`; the app database is `thesis_mysql_db`.
  - Neo4j 5.26 Community: ports 7474 (browser) and 7687 (bolt).
- BIRD Mini-Dev dumps are loaded into both engines. They were loaded as one flat set of tables. `scripts/split_bird.py` moves them into **one PostgreSQL schema / one MySQL database per BIRD database** (`california_schools`, `card_games`, `codebase_community`, `debit_card_specializing`, `european_football_2`, `financial`, `formula_1`, `student_club`, `superhero`, `thrombosis_prediction`, `toxicology`). Check whether this has been applied before relying on it. If not, report it and stop.
- Raw download: `data/raw/bird_minidev_raw/` (SQLite files, `database_description` CSVs, dumps, gold SQL files). Gitignored.
- **Unknown:** whether the PostgreSQL and MySQL dumps contain foreign-key constraints. Milestone 1 finds out.

---

## 3. Principles (must hold)

**P1. Files are the source of truth; the graph is a projection.** Every stage reads files and writes files. Neo4j receives a finished map and can be wiped and rebuilt at any time. Never fix anything in the graph by hand.

**P2. One internal format between all stages: the catalog.** Plain, serialisable, versioned (`format_version`), specified in `docs/catalog_format.md`. Every stage speaks only this format.

**P3. Ports and adapters.**
- `core/`: data model, catalog format, IDs, validation, merge, condition building. Imports no driver, no Neo4j, no model client.
- `ports/`: small interfaces for roles: `SchemaSource`, `Profiler`, `Drafter`, `LinkSuggester`, `GraphStore`.
- `adapters/`: one implementation per technology. Dependencies point inward only.

**P4. Stable, engine-independent IDs.** `source.schema.table` and `source.schema.table.column`. `source` is a logical name chosen in config (e.g. `bird_pg`, `bird_my`), never a host name. The exact physical name is stored separately. Case rule: IDs are lower-case; the physical name keeps its original case. Only adapters build connection strings or quote physical names.

**P5. Every fact carries provenance.** Fields: `origin` (`extracted`, `profiled`, `model_draft`, `suggested`, `human`, `injected`), `status` (`proposed`, `accepted`, `edited`, `rejected`), `produced_by` (model + version, prompt version, or reviewer), `created_at`, `score`/`confidence` where relevant, `evidence` for links.

**P6. Three layers.** Generated (re-creatable, never hand-edited) → curated (human decisions, small, in git) → merged catalog (produced, never hand-edited). Curated wins. A curated entry pointing to a missing ID is a loud error.

**P7. Idempotent and cached.** The same inputs give byte-identical output. Model calls are cached, keyed by input content + prompt version + model name/version + settings. Temperature 0, fixed seeds. Each run writes a `manifest.json` (inputs, config hash, git commit, model versions, counts, duration).

**P8. Configuration over code.** Connections, schemas to include, model names, thresholds, sampling limits and condition definitions live in `configs/`. Switching from one set of databases to another needs config only.

**P9. Contracts are tested.** Every source adapter passes the same contract tests. Every graph store, including an in-memory one, passes the same read-contract tests.

**P10. Read contract for Part 2, defined now.** The graph store read side offers exactly:
1. all searchable texts (tables and columns, with descriptions and value notes);
2. shortest join routes between two tables, restricted to given edge types;
3. full details of a list of tables (columns, types, meanings, value notes, keys);
4. the links that connect a given set of tables.

**Avoid:** Cypher outside the Neo4j adapter; hard-coded table, database or threshold values; model calls without the cache; tests that need Neo4j to run.

---

## 4. Tech stack

- Python 3.11+, virtual environment, pinned versions (`requirements.txt` or `pyproject.toml` + lock).
- **SQLAlchemy** (its `Inspector`) with **psycopg** (v3) and **PyMySQL** for source adapters and profiling.
- **pydantic** v2 for the core model and catalog validation (also exports a JSON Schema).
- **PyYAML** or **ruamel.yaml** (curated files; ruamel keeps comments).
- **neo4j** official driver; **networkx** for the in-memory graph store.
- **ollama** Python client (or plain HTTP) for drafting.
- **pytest**; optional **testcontainers** for adapter contract tests against throwaway databases.
- **ruff** for lint and format.

Check current versions and APIs before using them.

---

## 5. Repository layout

```
thesis/
├── configs/
│   ├── sources.yaml            logical source -> engine, URL env var, included schemas, Trino catalog name
│   ├── offline.yaml            sampling limits, model settings, link thresholds, paths
│   └── conditions/             L0.yaml, L1.yaml, L2.yaml, L3.yaml
├── prompts/                    describe_table.v1.txt, ...
├── src/schemamap/
│   ├── core/                   model.py, ids.py, catalog.py (load/save/validate), merge.py, conditions.py, search_text.py
│   ├── ports/                  schema_source.py, profiler.py, drafter.py, link_suggester.py, graph_store.py
│   ├── adapters/
│   │   ├── sources/            sqlalchemy_source.py (+ per-engine settings: postgres, mysql)
│   │   ├── models/             ollama_drafter.py
│   │   └── graph/              neo4j_store.py, memory_store.py
│   ├── offline/                extract.py, profile.py, draft.py, suggest_links.py, review.py, merge.py, build_conditions.py, load.py, verify.py
│   └── cli/                    thin entry points, no logic
├── scripts/                    split_bird.py and other one-off data scripts
├── curation/                   HUMAN-OWNED, in git
├── artifacts/                  GENERATED, artifacts/<run_id>/..., gitignored
├── data/                       raw downloads, gitignored
├── tests/
│   ├── fixtures/               tiny fixture DB SQL + expected catalogs
│   ├── unit/
│   └── contract/               shared tests every adapter must pass
├── docker/                     compose file
└── docs/                       catalog_format.md, graph_model.md, decisions.md, notebook.md, ai_log.md
```

Rule: `cli/` calls `offline/`; `offline/` uses `ports/` and `core/`; only `adapters/` touch the outside world.

---

## 6. Catalog format (first draft; finalise in `docs/catalog_format.md`)

Generated files are JSON; curated files are YAML. Sketch:

```json
{
  "format_version": "0.1",
  "generated_at": "...",
  "sources": [
    {
      "id": "bird_pg",
      "engine": "postgresql",
      "trino_catalog": "bird_pg",
      "schemas": [
        {
          "id": "bird_pg.toxicology",
          "physical_name": "toxicology",
          "description": null,
          "tables": [
            {
              "id": "bird_pg.toxicology.bond",
              "physical_name": "bond",
              "description": {"text": "...", "provenance": {...}},
              "row_count": {"value": 12379, "provenance": {...}},
              "primary_key": ["bird_pg.toxicology.bond.bond_id"],
              "columns": [
                {
                  "id": "bird_pg.toxicology.bond.bond_id",
                  "physical_name": "bond_id",
                  "position": 1,
                  "native_type": "text",
                  "common_type": "text",
                  "nullable": false,
                  "description": null,
                  "value_notes": [],
                  "profile": {"distinct_count": 0, "null_share": 0.0, "min": null, "max": null, "samples": []}
                }
              ]
            }
          ]
        }
      ]
    }
  ],
  "links": [
    {
      "id": "fk:bird_pg.toxicology.connected->atom",
      "kind": "foreign_key | cross_db",
      "from_columns": ["..."],
      "to_columns": ["..."],
      "provenance": {"origin": "extracted", "status": "accepted", "produced_by": "...", "created_at": "...", "score": null, "evidence": null}
    }
  ]
}
```

- `common_type` vocabulary: `integer`, `decimal`, `float`, `text`, `date`, `timestamp`, `boolean`, `binary`, `other`.
- Foreign keys and cross-database links are both `links`, separated by `kind`. Composite keys use ordered column lists.
- Provide a pydantic model plus a JSON Schema export, and a validator with clear error messages.

---

## 7. Pipeline stages

| # | Stage | Input | Output (in `artifacts/<run_id>/`) |
|---|---|---|---|
| 1 | Extract | `sources.yaml` | `structure.json`: tables, columns (in DB order), native + common types, nullability, PKs, FKs |
| 2 | Profile | sources + structure | `profile.json`: row count, distinct count, null share, min/max, samples for low-cardinality columns |
| 3 | Draft | structure + profile (+ BIRD description CSVs as optional context, switchable) | `drafts.json`: table/column descriptions and value notes, status `proposed` |
| 4 | Suggest links | structure + profile from **different sources** | `link_candidates.json`: column pairs with score and evidence |
| 5 | Review export | drafts + candidates | `review.csv` (one row per item: id, kind, proposal, decision, edit) |
| 6 | Review import | edited sheet | `curation/*.yaml`, with review session start/end times |
| 7 | Merge | generated + curation | `catalog.json` |
| 8 | Build conditions | catalog + `conditions/*.yaml` | `map_L0.json` … `map_L3.json` |
| 9 | Load | one map | graph store holds that map; condition + catalog version stored in the graph |
| 10 | Verify | store + map | `verify_<cond>.json` report |

**Stage notes**

- **Extract:** read each source directly (not via Trino). Skip system schemas (PG: `pg_catalog`, `information_schema`, `pg_toast*`; MySQL: `mysql`, `sys`, `performance_schema`, `information_schema`). Include only schemas listed in config. Report the number of FKs found per schema. Zero means "dump has no FKs", which is an important finding: print a clear warning and record it.
- **Profile:** bounded and configurable. Store samples only for columns with distinct count ≤ `sample_max_distinct` (config). Global switch `samples_enabled`. Per-engine SQL for sampling lives in the adapter.
- **Draft:** prompt in a versioned file; force JSON output with Ollama's JSON-schema format. Input per table: name, columns + types, samples, FK neighbours. Retry invalid output once, then mark `failed` (never drop silently). Cache in `artifacts/cache/` (or SQLite) keyed per P7.
- **Suggest links:** strategy behind the `LinkSuggester` port. First strategy: compatible common types + key-likeness (one side ~unique) + value containment on bounded samples. Name/description similarity is a separate signal with an on/off switch. Store all candidates above a low floor, with every signal's value as evidence.
- **Review:** simple CSV. Decisions are `accept` / `edit` / `reject`. Record time per session (effort metric for RQ1).
- **Merge:** fixed precedence, curated wins. Error on dangling or conflicting curated entries.
- **Conditions:**

  | Condition | Links included |
  |---|---|
  | L0 | foreign keys only |
  | L1 | FKs + `suggested` cross-db links above threshold, reviewed or not |
  | L2 | FKs + cross-db links with status `accepted` |
  | L3 | L2 + injected wrong links (seeded, plausible: compatible types, wrong target), origin `injected`, count/rate from config |

  All four maps come from the **same** catalog and differ only in cross-db links (tested).
- **Load:** wipe and reload, no partial updates. Create uniqueness constraints on IDs before loading. Neo4j Community has one user database, so one condition is loaded at a time.
- **Verify:** counts match the map (databases, tables, columns, FKs, cross-db links); every link endpoint exists; no unexpectedly isolated tables; loaded condition/version match the manifest; read-contract queries return expected results on known cases.

**CLI** (one command per stage, plus one for everything):
```
schemamap extract | profile | draft | suggest-links | review-export | review-import | merge | build-conditions | load --condition L2 | verify --condition L2
schemamap build --condition L2      # end to end
```

---

## 8. Graph model (write to `docs/graph_model.md`)

| Element | Kind | Key properties |
|---|---|---|
| Database | node | id, engine, trino_catalog, description |
| Table | node | id, physical_name, description, row_count, search_text |
| Column | node | id, physical_name, common_type, native_type, is_key, description, value_notes, samples, search_text |
| HAS_TABLE | Database → Table | |
| HAS_COLUMN | Table → Column | |
| REFERENCES | Column → Column | FK inside one database; origin `extracted` |
| SAME_ENTITY_AS | Column → Column | cross-db link; origin, status, score, evidence, reviewer |
| JOINS | Table → Table | derived from the two above for route finding; lists column pairs and link kind |
| MapInfo | single node | condition, catalog version, format version, loaded_at |

Column-level links are the truth; table-level `JOINS` is derived. `search_text` (name split into words + description + value notes) is assembled in **core**, so every store indexes the same text.

---

## 9. Milestones (build in this order)

Each milestone ends with tests that pass and a short summary for review.

**M0. Skeleton.** Folder structure, packaging, ruff, pytest, `.gitignore` (`data/`, `artifacts/`, `.env`), docs stubs, first three entries in `decisions.md` (files are truth; core is technology-free; logical source names in IDs).
*Accept:* a fresh clone installs and runs an empty test suite with one command.

**M1. Data checks (read-only).** A script/CLI `schemamap inspect-sources` that, for each configured source, prints schemas, table counts, row counts and FK counts. It compares table and row counts for each BIRD database with its SQLite original, and PG with MySQL. Write the result to `artifacts/` and summarise it in `decisions.md` (FKs present or missing, any count mismatch).
*Accept:* report produced for all 11 databases in both engines. If FKs are missing, propose (don't apply) a way to add them from the SQLite originals.

**M2. Core model and catalog format.** `docs/catalog_format.md`, pydantic model, ID rules, validator, JSON Schema export.
*Accept:* a hand-written example catalog validates; broken examples fail with clear messages; ID rules tested (case, quoting, physical vs logical).

**M3. Test fixture + expected catalogs.** A tiny fixture (2–3 tables, one composite FK, one mixed-case name, one coded column) as SQL for PG and MySQL. Hand-written expected catalog for it and for BIRD `toxicology`.
*Accept:* both expected catalogs validate.

**M4. Source adapters.** `SchemaSource` port; refactor the existing PG/MySQL adapters into one SQLAlchemy-Inspector adapter with small per-engine settings (system schemas, type mapping). Contract tests: fixture and `toxicology` match the expected catalogs (types may differ in `native_type` only). Then run on all 11 databases.
*Accept:* `schemamap extract` writes `structure.json` for both engines; contract tests pass; PG vs MySQL structural diff report is empty or every difference is explained.

**M5. Profiling.** As in stage 2.
*Accept:* profile of a coded column in the fixture shows the expected samples; the switch disables samples.

**M6. In-memory graph store + read contract.** `GraphStore` port (write: reset, load; read: the four P10 queries), networkx implementation, read-contract tests. Minimal merge (structure + profile only) and condition L0.
*Accept:* routes inside one database are found via FKs. If FKs are missing, the test must show that clearly instead of passing silently.

**M7. Neo4j adapter.** Same read-contract tests pass against Neo4j (mark these tests so they're skipped when Neo4j is down). Constraints first, `MapInfo` node, verification report.
*Accept:* identical read-contract results from memory and Neo4j stores on the fixture and `toxicology`.

**M8. Description drafting.** Model port, Ollama adapter, prompt v1, JSON-schema output, cache, retry/fail handling.
*Accept:* all fixture/`toxicology` items have drafts; second run makes zero model calls (asserted in a test with a fake model).

**M9. Link suggestion.** Port + first strategy + name-similarity switch + evaluation against a ground-truth links file (precision/recall with and without the name signal).
*Accept:* on the fixture's known cross-source link, the link is found; metrics printed.

**M10. Review loop.** Export/import, timing, curated layer.
*Accept:* re-running drafting with a changed prompt after review keeps every human decision (explicit test).

**M11. Full merge + conditions L0–L3.** Precedence, loud failures, seeded L3 generator.
*Accept:* four maps are produced identically on every run, and a test proves they differ only in cross-db links.

**M12. End-to-end + freeze.** `schemamap build --condition Lx` runs everything; manifest per run; README with rebuild steps.
*Accept:* running twice with no changes gives identical files and no model calls; a route between two sources exists in L2 and not in L0 (on the fixture now, on the split BIRD databases once the benchmark track provides them).

Later, outside this spec: switch `sources.yaml` to the split BIRD databases (PG half + MySQL half, renamed linking columns), import ground-truth links from the split, tune thresholds on pilot databases only, freeze and tag `map-v1`.

---

## 10. Config sketches

```yaml
# configs/sources.yaml
sources:
  bird_pg:
    engine: postgresql
    url_env: BIRD_PG_URL          # e.g. postgresql+psycopg://user:***@localhost:5432/bird_mini
    trino_catalog: bird_pg
    include_schemas: [toxicology]  # widen to all 11 after M4
  bird_my:
    engine: mysql
    url_env: BIRD_MY_URL          # e.g. mysql+pymysql://root:***@localhost:3306/
    trino_catalog: bird_my
    include_schemas: [toxicology]
```

```yaml
# configs/offline.yaml
profiling: {samples_enabled: true, sample_max_distinct: 20, sample_rows: 10000}
drafting:  {model: "qwen2.5:7b-instruct", temperature: 0, seed: 42, prompt: describe_table.v1, use_bird_descriptions: false}
links:     {min_score: 0.3, accept_threshold: 0.8, use_name_similarity: false, sample_values: 5000}
noise:     {seed: 7, wrong_link_rate: 0.2}
```

```yaml
# configs/conditions/L2.yaml
name: L2
include_foreign_keys: true
cross_db: {status: [accepted]}
inject_noise: false
```

Model names and values above are placeholders. Check what's installed and record the choice.

---

## 11. Open decisions (defaults to use, record in `decisions.md`)

| Decision | Default |
|---|---|
| Catalog file format | JSON generated, YAML curated |
| Link granularity | Column level is the truth, table level derived |
| Conditions in the graph | Reload per condition |
| Structure read from | Each source directly, not Trino (Trino doesn't expose FKs; verify) |
| Sample values | Low-cardinality only, switchable |
| Name similarity in link suggestion | Report both on and off |
| BIRD description CSVs as drafting input | Off by default (keeps the drafter honest); can be used as a reference to score drafts |
| L3 noise rate | 20%, in config; to confirm with supervisor |
| One port or two for structure and profiling | Two ports, one adapter class may implement both |

---

## 12. Definition of done for Part 1

- One command builds a chosen condition's map from config, end to end.
- Re-running with no changes produces identical files and makes no model calls.
- Changing a source, the model or the graph store needs only config or a new adapter.
- All contract tests pass for every adapter; most tests run without Docker.
- Every description and link can be traced to its origin.
- Link precision/recall and review effort are reported.
- The read contract for Part 2 is documented and tested.
