# Build Spec: Full Thesis Project

**Natural-language access to multiple company databases with small local language models and a schema knowledge graph**

This file is the brief for Claude Code for the **whole** project. The offline part (building the schema map) has its own detailed spec in `offline_map_build_spec.md`. This file refers to it instead of repeating it, and specifies everything else: environment, benchmark, retrieval, SQL generation, execution, evaluation and experiments.

---

## 0. Instructions for Claude Code

- Work **milestone by milestone** (section 12). Don't start a milestone until the previous one's acceptance test passes. After each milestone: run the tests, update `docs/decisions.md`, write a short summary, and **stop for review**.
- **Read existing code first.** The repository has adapters for PostgreSQL, MySQL and Neo4j, a BIRD Mini-Dev retriever (Hugging Face), and `scripts/split_bird.py`. A separate earlier proof of concept (`build_graph.py`, `retrieve.py`, `join_runner.py`, `key_terms.py`, `ask.py`, DuckDB toy data) may be used as a reference, but don't copy its structure.
- **Never modify the loaded source data** in `bird_mini` (PostgreSQL) or `BIRD` / the per-database MySQL databases. Write the benchmark split into **new** targets (section 5). Neo4j and anything under `artifacts/` or `results/` may be rebuilt freely.
- **No tuning on the test set.** Code must make it hard to run on the test set by accident (section 10).
- **Don't invent facts** about BIRD, models or tools. Detect and report instead. Check the current docs for library APIs and model prompt formats.
- Secrets come from environment variables (`.env`, gitignored).
- When something isn't covered, pick the simplest option that keeps the principles, record it in `docs/decisions.md`, and say so.

---

## 1. The project on one page

**Problem.** A question like "How many orders did customers in Bavaria place last quarter?" may need data from two separately built databases. Trino can run one SQL query across both. What's missing is knowing which tables matter, what columns mean, and which columns in different databases refer to the same thing.

**Idea.** A knowledge graph is a **map** of the databases: tables, columns, meanings, foreign keys, and checked links between columns in different databases. Code uses the map to find the relevant tables and join routes. Small local models do only the language parts: extracting key terms and writing SQL.

**Research questions.**

| | Question | Compared |
|---|---|---|
| RQ1 | How much are cross-database links worth? | L0 no links / L1 suggested links / L2 checked links (/ L3 noisy links) |
| RQ2 | Which architecture suits a small model best? | V1 brief with joins / V2 code-built joined view / V3 one sub-query per database |
| RQ3 | How close does the best small setup get to a large model with the raw schema? | accuracy, time, hardware |

**Minimum viable thesis** (must exist): benchmark, map, pipeline V1, RQ1.
**Then, in this order:** V2, V3, large-model comparison, agent-based retrieval (optional).
**Never cut:** benchmark validation, the link comparison (RQ1), the failure analysis.

---

## 2. Architecture

```
OFFLINE (offline_map_build_spec.md)
  source DBs -> extract -> profile -> draft descriptions -> suggest links -> human review
             -> merge -> catalog -> maps L0..L3 -> graph store (Neo4j / in-memory)

BENCHMARK (section 5)
  BIRD Mini-Dev (SQLite + questions + gold SQL)
    -> split tables between PostgreSQL and MySQL, rename linking columns
    -> rewrite gold SQL to Trino names -> validate against SQLite reference answers
    -> frozen question set (pilot / test), ground-truth cross-db links

ONLINE (sections 6-8)
  question
    -> key terms            (small general model, keyword fallback)
    -> search the map       (keyword + vector search over search texts)
    -> find join routes     (shortest paths over the graph, via the read contract)
    -> build the brief      (code)
    -> write SQL            (small SQL model)       [V1 / V2 / V3 differ only here]
    -> translate to Trino   (sqlglot)
    -> run in Trino         (timeout, up to 2 repair retries)
    -> answer + evidence    (rows, SQL, tables used, timings)

EVALUATION (sections 9-10)
  result comparison -> metrics per question label -> paired tests -> result tables
```

**Principles** (they apply to all parts; details in the offline spec, section 3):
files are the source of truth; ports and adapters (core imports no technology); stable logical IDs; provenance on every fact; configuration over code; idempotent, cached model calls; contract tests; every run fully described by config + git commit.

**The online part may only talk to the map through the read contract** (offline spec P10): searchable texts, shortest join routes, table details, links between tables. No Cypher outside the Neo4j adapter.

---

## 3. Repository layout

```
thesis/
├── configs/
│   ├── sources.yaml              logical sources (offline)
│   ├── offline.yaml
│   ├── conditions/               L0..L3
│   ├── benchmark.yaml            which BIRD DBs, split file, rename file, targets
│   ├── models.yaml               model registry: name, backend, prompt template, settings
│   └── experiments/              one YAML per experiment run (E1..E6, pilots)
├── prompts/                      key_terms.v1, sql_v1.v1, sql_v2.v1, sql_v3.v1, repair.v1, describe_table.v1
├── benchmark/
│   ├── splits/<db>.yaml          which tables go to PG / MySQL
│   ├── renames/<db>.yaml         original name -> new name, side
│   └── questions/                frozen question files (pilot.jsonl, test.jsonl)
├── src/
│   ├── schemamap/                OFFLINE package (see offline spec)
│   ├── bench/                    split, load, rename, gold rewrite, validation, question labelling
│   ├── t2s/                      ONLINE package
│   │   ├── core/                 data types (Question, Retrieval, Brief, Attempt, RunRecord), brief formatting
│   │   ├── ports/                KeyTermExtractor, Searcher, RouteFinder (wraps map read contract), SqlModel, Executor
│   │   ├── adapters/             ollama/vllm models, embedding model, trino executor, map client
│   │   ├── retrieval/            key terms, search, fusion, routes
│   │   ├── generation/           v1.py, v2.py, v3.py, sql_extract.py, repair.py
│   │   └── execution/            translate.py (sqlglot), run.py
│   ├── evalkit/                  result comparison, metrics, statistics, reporting
│   └── cli/
├── docker/                       compose: postgres, mysql, neo4j, trino; trino/catalog/*.properties
├── data/                         raw downloads (gitignored)
├── artifacts/                    offline run outputs (gitignored)
├── results/<run_id>/             online/experiment run outputs (gitignored, except final tables)
├── tests/
└── docs/                         decisions.md, notebook.md, ai_log.md, catalog_format.md, graph_model.md, benchmark.md, results.md
```

---

## 4. Environment

**Current state (2026-12-16):** PostgreSQL (`psql_data_store`, port 5432, db `bird_mini`), MySQL (port 3306), Neo4j 5.26 Community (7474/7687) run in Docker with ports published. BIRD Mini-Dev dumps are loaded into both engines. `split_bird.py` moves them into one schema or database per BIRD database. Check whether it has been applied. Raw files are in `data/raw/bird_minidev_raw/`.

**To add:**
- **Trino** service in the compose file, with one catalog file per source (PostgreSQL connector, MySQL connector). Inside Docker, hosts are service names, not `localhost`.
- **Ollama** (on the host or in Docker) for local models. vLLM is optional if a GPU server is available.
- A `make check-env` (or CLI) command that pings every service and prints versions, including GPU/CPU info. Record the hardware in `docs/decisions.md`.

**Environment acceptance:** a Python script runs one Trino query joining a PostgreSQL table and a MySQL table, and a local model returns JSON-shaped output.

**Trino pitfalls to handle:** a MySQL database name is the Trino schema; mixed-case or space-containing names need double quotes; Trino's `information_schema` probably doesn't expose foreign keys (verify), which is why the offline part reads the sources directly.

---

## 5. Benchmark (track B)

**Goal:** a set of questions with known correct answers, part of which need both databases. This decides how believable the results are.

### 5.1 Inputs
- BIRD Mini-Dev: 500 questions over 11 databases, with gold SQL (SQLite, MySQL, PostgreSQL dialects), evidence hints and difficulty labels. The original SQLite files in the raw download are the **reference**.
- The Hugging Face retriever already in the repo provides questions + gold SQL. The README mentions 2026 corrections in the HF version: check whether the questions match the downloaded files, and record which version is used.

### 5.2 Reference answers
- Run every gold SQL (SQLite dialect) against the SQLite originals and store the result rows: `benchmark/reference/<question_id>.json`. These are the reference answers from now on.
- Record any gold SQL that fails or times out on SQLite, and exclude it with a reason.

### 5.3 Question analysis
- Parse each gold SQL with sqlglot and list the tables and columns it uses. Store this as `needed_tables` and `needed_columns`. These are also the ground truth for retrieval metrics.

### 5.4 Split design
- For each BIRD database, `benchmark/splits/<db>.yaml` assigns each table to `pg` or `mysql`.
- Aim: a useful share of `cross` questions (see 5.5) while keeping the split plausible, e.g. tables that belong together stay together. Write a helper that proposes a split by maximising cross questions under simple constraints, and print the counts. A human finalises the file.
- Label every question: `pg-only`, `mysql-only` or `cross`. Print counts per database and label. If `cross` is small, adjust the split.

### 5.5 Loading the split
- Load from the **SQLite originals** (not from the dumps) into **new targets**:
  - PostgreSQL database `bird_split`, one schema per BIRD database;
  - MySQL databases named `split_<db>`.
- Map SQLite types to real types explicitly. SQLite accepts any value in any column, so log every cleaning or cast that was needed (`docs/benchmark.md`).
- Keep foreign keys that stay within one side. Foreign keys that would cross sides are dropped. They are the **ground-truth cross-db links** (`benchmark/ground_truth_links.yaml`), which the offline part imports.
- If the SQLite originals lack declared FKs, use the ones BIRD documents or the ones found in M1 of the offline spec, and record the source.
- Check row counts per table against SQLite.

### 5.6 Renaming
- `benchmark/renames/<db>.yaml`: original name → new name, side. Start with the columns that link the two sides, so they no longer share names.
- Keep renaming mechanical (e.g. a fixed scheme). It exists only so the sides don't match by name. It is **not** a study of naming styles.
- Applied at load time. Gold SQL is rewritten with the same file.

### 5.7 Gold rewrite and validation (do not skip)
- Rewrite each gold SQL to the split's table and column names and to Trino's `catalog.schema.table` naming, with sqlglot (SQLite → Trino).
- Run each one through Trino and compare it with the reference answer using the comparison function (5.8).
- Classify every mismatch: loading / renaming / translation / comparison problem. Fix it or exclude the question, with a recorded reason.
- Report how many questions survive, per database and label. This number goes into the thesis.
- Count SQLite-only constructs that fail translation. This is the first measurement of translation failures.

### 5.8 Result comparison
One well-tested function `results_equal(a, b, ordered: bool)`:
- row order ignored unless the gold SQL has a top-level `ORDER BY` (configurable);
- numeric tolerance (relative 1e-6, configurable); decimals and floats compared as numbers;
- dates and timestamps normalised to ISO strings; strings trimmed of trailing spaces; `NULL`s equal to each other;
- duplicate rows count (multiset comparison);
- column names ignored, column order respected.
Document the rules in `docs/benchmark.md`. Test it with at least 15 cases, including tricky ones.

### 5.9 Freeze
- Split questions into a **pilot set** (for tuning; e.g. 2 databases or ~20%) and a **test set**, stratified by database and label. Fixed seed.
- Write `benchmark/questions/pilot.jsonl` and `test.jsonl` with: id, db, question, evidence, difficulty, label, gold_sql_trino, needed_tables, needed_columns, reference path.
- Tag the commit `benchmark-v1`.

**Decisions for the person (defaults):** number of databases (all 11 if loading works); evidence hints on or off (default: run both, report both); questions with wrong gold SQL (exclude with a documented rule).

**Benchmark done when:** for every kept question, the rewritten gold SQL returns the reference answer through Trino, and the counts table exists.

---

## 6. The map (track A)

Build exactly as specified in **`offline_map_build_spec.md`** (milestones M0–M12). Integration points with this spec:
- `configs/sources.yaml` points to the split targets (`bird_split` in PG, `split_*` in MySQL) once the benchmark is loaded. No code changes should be needed.
- Ground-truth cross-db links come from `benchmark/ground_truth_links.yaml` and are used both as the "checked" set and to measure link-suggestion precision/recall.
- Link thresholds are tuned on pilot databases only, then frozen. Tag `map-v1`.

---

## 7. Retrieval (online, part 1)

**Goal:** for a question, return the tables (and columns) it needs and how to join them. No SQL yet.

### 7.1 Key terms
- Small general model, prompt `prompts/key_terms.v1`, JSON output forced (list of short terms, plus value mentions such as "Bavaria").
- A plain keyword fallback (stop-word removal, n-grams) as a **baseline** and as the fallback when the model fails.
- Cached like all model calls.

### 7.2 Search
- Index over the map's search texts (tables and columns: split names, descriptions, value notes), fetched through the read contract.
- Three searchers behind one `Searcher` port: keyword (BM25), vector (small local embedding model, e.g. a sentence-transformers model; choose and record it), and hybrid (e.g. reciprocal rank fusion).
- Top-k tables per term from config. Column hits count for their table.
- Compare all three on the pilot set.

### 7.3 Route finding
- For every pair of matched tables, get all shortest join routes from the map (read contract, edge types from the link condition). Keep every table on a route.
- "No route" is handled explicitly and reported, never silently dropped.
- Optional: compare with a smallest-connecting-tree approach for 3+ tables.
- Output: `Retrieval {terms, matches with scores, tables, columns, join_edges, no_route_pairs}`.

### 7.4 Retrieval metrics
Per question, from `needed_tables` / `needed_columns`:
- table recall, all-tables-found (0/1), column recall, extra tables, brief size;
- reported overall and per label (`pg-only`, `mysql-only`, `cross`), per link condition.

**Done when:** a retrieval table exists for the pilot set under L0, L1 and L2, and a debug command prints for one question the terms, top matches per term with scores, and routes.

---

## 8. Generation and execution (online, part 2)

### 8.1 Brief (V1)
- Compact, one line per table: full Trino name, relevant columns with common type and meaning, value notes, keys; then join conditions written out (`a.x = b.y`), cross-db links marked.
- Optional table grain note ("one row per order line").
- Configurable: physical names vs readable aliases mapped back by code afterwards. Try both on the pilot set.
- Count tokens per brief and record the distribution.

### 8.2 SQL model
- `SqlModel` port. Adapters: Ollama (default), vLLM (optional), and a large-model adapter for RQ3 (provider decided with the supervisor; key from env).
- **Use each model's own prompt template** from its model page or repository. Templates live in `prompts/` and are referenced from `configs/models.yaml`.
- Robust SQL extraction from the answer (code fences, leading text, multiple statements: take the first complete SELECT/WITH).

### 8.3 Translation and execution
- Translate to Trino with sqlglot (source dialect from the model registry).
- Run in Trino with a timeout and a row cap.
- On error: send the error message back with `prompts/repair.v1`, at most 2 retries (configurable).

### 8.4 Variants (RQ2)
All three share retrieval, translation, execution, logging and scoring. Only the generation step differs (`generation/v1.py`, `v2.py`, `v3.py`), selected by config.
- **V1, brief with joins:** the model gets the brief and writes the full query, joins included.
- **V2, hidden boundary:** code builds the join from the route as a named sub-query (CTE) with readable column names, including only needed tables. The model sees one "table" and writes a simple query over it. Code inserts the CTE and runs it.
- **V3, one sub-query per database:** a router (from the retrieval result, no model at first) decides which databases are involved. One prompt per database with only that side's tables gives one sub-query each. Code combines them via the map's link. How the final step (filtering, aggregating the combined rows) is produced must be decided and documented. Default: a final small prompt over the combined view, as in V2.
- Single-database questions must work in all variants.
- Tests for all SQL-assembling code. Write the expected final SQL for 3 questions per variant by hand first and test against them.

### 8.5 Logging (per question, per run)
`results/<run_id>/questions.jsonl` with: question id, label, variant, condition, models, key terms, retrieval output, brief (and token count), raw model outputs, SQL before and after translation, errors, retries, result rows (capped), correct (bool), failure class, time per step.

### 8.6 Failure classes
`retrieval_missed` (a needed table absent from the brief) / `no_route` / `generation_invalid` (no SQL extracted) / `translation_failed` / `execution_error` (after retries) / `timeout` / `wrong_result`. Assign them automatically. Order matters: the first class that applies wins.

**Done when:** one command runs the pilot set end to end and writes accuracy and the failure breakdown to `results/`.

---

## 9. Model pilot

- Candidate SQL models (check licence, prompt format and quantised versions on each model page): OmniSQL-7B, Arctic-Text2SQL-R1-7B, XiYanSQL-QwenCoder-7B. One or two small general models for key terms.
- Run each on the pilot set with identical briefs. Compare accuracy, translation failures and seconds per question.
- If a 4-bit version is necessary, measure the difference to a higher-precision version on a subset.
- Write the choice and reasoning into `decisions.md`. After this, the pilot set counts as "used". Final numbers come from the test set only.

---

## 10. Experiments and evaluation

### 10.1 Experiment list

| # | Varies | Fixed | Answers |
|---|---|---|---|
| E1 | link condition L0 / L1 / L2 (+ L3) | V1, chosen models | RQ1 |
| E2 | variant V1 / V2 / V3 | L2, chosen models | RQ2 |
| E3 | baselines: raw full schema to the small model; text search without route finding | chosen models | what the map adds |
| E4 | large model with raw schema | — | RQ3 |
| E5 | perfect retrieval (needed tables given directly) | best variant | upper limit of the SQL model |
| E6 (optional) | agent-based retrieval | best variant | extension |

Each experiment is one config file in `configs/experiments/`, written **before** running.

### 10.2 Runner
- `t2s run --config configs/experiments/E1_L2.yaml --set pilot|test`.
- `--set test` requires a `--frozen` flag and refuses if the working tree is dirty or the commit isn't tagged. The run id, commit, config, model versions and hardware are written to `results/<run_id>/manifest.json`.
- Caching makes re-runs cheap. Resuming after a crash continues where it stopped.

### 10.3 Metrics and statistics
- Execution accuracy overall and per label; retrieval metrics; translation failures; retries; seconds per question; tokens per brief; hardware.
- Paired comparisons on the same questions with McNemar's test; bootstrap confidence intervals (e.g. 1000 resamples, fixed seed).
- `evalkit report` produces every table and figure for the results chapter as files (CSV + Markdown + PNG) from `results/`. No number in the thesis is typed by hand.

### 10.4 Honesty checks (enforced where possible)
- No tuning on the test set (runner guard above). Any change after seeing test results is logged in `docs/decisions.md`.
- Failed and negative results are kept and reported.
- Error analysis: a command samples 50 failures per main setup into a review sheet for manual classification.

---

## 11. Conventions

- Git commit at the end of each milestone. Tags: `benchmark-v1`, `map-v1`, `code-final`.
- Temperature 0 and fixed seeds unless an experiment says otherwise.
- All model calls cached (key: input + prompt version + model + settings).
- `docs/decisions.md` record: ID, date, decision, why, alternatives, evidence.
- `docs/ai_log.md`: note that Claude Code built the code, per milestone. The person needs this for the thesis's AI-use declaration.
- Lint with ruff; tests with pytest; Docker-dependent tests marked and skipped when services are down.

---

## 12. Milestones (in order)

Track A milestones refer to the offline spec. A and B can interleave, but **B4 must finish before A-real**.

| # | Milestone | Acceptance |
|---|---|---|
| **E0** | Environment: add Trino + Ollama, `check-env` | Python script joins a PG and a MySQL table through Trino; model returns JSON |
| **A0–A5** | Offline spec M0–M5 (skeleton, data checks, core, fixture, adapters, profiling) | as in offline spec |
| **B1** | Reference answers from SQLite + question analysis (needed tables/columns) | reference rows stored for all runnable questions; failures listed |
| **B2** | Result comparison function | ≥15 tests pass |
| **B3** | Split proposal + split files + labels for 2 pilot databases | counts table per label; person approves split files (stop for review) |
| **B4** | Load split + renames into new targets; ground-truth links file | row counts match SQLite; no writes to the original loaded data |
| **B5** | Gold rewrite + validation through Trino for pilot databases | every kept question matches its reference; exclusions with reasons |
| **B6** | Scale B3–B5 to all chosen databases; freeze pilot/test; tag `benchmark-v1` | survival counts table in `docs/benchmark.md` |
| **A6–A12** | Offline spec M6–M12 on the fixture | as in offline spec |
| **A-real** | Point the offline part at the split targets; import ground-truth links; tune thresholds on pilot only; build L0–L3; tag `map-v1` | maps pass verification; link precision/recall reported |
| **R1** | Key terms (model + keyword fallback) | terms for 50 pilot questions written to a review file |
| **R2** | Search: keyword, vector, hybrid | comparison table on pilot |
| **R3** | Route finding + retrieval metrics under L0/L1/L2 | retrieval table per label and condition; debug command works |
| **G1** | V1 brief + SQL model adapter + extraction + translation + execution + repair + logging + failure classes | one command runs the pilot set end to end |
| **G2** | Model pilot | choice table + decision record |
| **G3** | V2 | runs on pilot via config switch; hand-written expected SQL tests pass |
| **G4** | V3 | same |
| **X1** | Experiment configs E1–E5 (E6 optional), runner guards, statistics, report generator | dry run on pilot produces all tables |
| **X2** | Final test-set runs (only on the person's go-ahead) | every planned table/figure exists as a generated file |

**Stop points that need the person:** after B3 (split approval), before X2 (test-set runs), and whenever a large-model API (costs money) is first called.

---

## 13. Cut lines

If time runs short, cut from the bottom: E6 agent retrieval → V3 → large-model comparison (keep a small subset) → V2 → number of benchmark databases. Never cut benchmark validation, RQ1 or the failure analysis.

---

## 14. Known risks (and how the design answers them)

| Risk | Answer |
|---|---|
| A large model with the full schema is more accurate | Expected; the thesis is about what's possible locally and at what cost (E4, hardware reported) |
| "You wrote the links by hand" | RQ1 compares suggested vs checked links and reports review effort |
| The SQL model only knows SQLite | Translation failures measured separately |
| Most errors are logic errors | Retrieval and generation errors separated; E5 gives the upper limit; V2 removes joins from the model |
| Self-built benchmark | Validation (5.7), paired tests, manually checked failure sample |

---

## 15. Definition of done (whole project)

- `benchmark-v1`: validated split, frozen pilot/test sets, survival counts.
- `map-v1`: L0–L3 maps, link precision/recall, review effort.
- One command per experiment; all results reproducible from config + commit.
- V1 (and V2, V3 if not cut) run through the same pipeline with config switches.
- Every number and figure in the thesis is produced by `evalkit report` from `results/`.
- README: setup from a fresh clone, one command per stage and experiment.

---

## 16. References for implementation

- Trino docs (connectors, functions, Python client): https://trino.io/docs/current/ , https://github.com/trinodb/trino-python-client
- sqlglot: https://github.com/tobymao/sqlglot
- Neo4j Cypher manual and Python driver: https://neo4j.com/docs/
- Ollama API (structured outputs): https://github.com/ollama/ollama/blob/main/docs/api.md
- BIRD Mini-Dev: https://github.com/bird-bench/mini_dev
- OmniSQL (prompt templates): https://github.com/RUCKBReasoning/OmniSQL
- Sentence Transformers: https://www.sbert.net/
- NetworkX: https://networkx.org/documentation/stable/
- SciPy / statsmodels (McNemar, bootstrap): https://docs.scipy.org/ , https://www.statsmodels.org/

Papers that shaped the design (for the person, not for code): SchemaGraphSQL (routes), IBM Declarative NL over heterogeneous data (benchmark construction, V2), Feather-SQL (small models in pipelines), OmniSQL, LinkAlign, "The Death of Schema Linking?", Magneto/Valentine (link suggestion), XiYan DBDescGen (descriptions), BIRD, SNAILS.
