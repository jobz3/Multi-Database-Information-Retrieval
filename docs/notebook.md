# Notebook

Dated observations about the data and the environment: what was checked, how, and what was found.
Decisions that follow from them go to `decisions.md`.

---

### N-001 · 2026-12-16 · The thesis databases are not running and hold no data
**Checked:** `docker ps -a`, `docker volume ls`, `docker system df -v`, `docker compose ls -a`,
listening ports (Docker Desktop context `desktop-linux`; the `default` context has no daemon).

**Found:**
- No container named `psql_data_store`, `mysql_data_store` or `neo4j_graph_data_store` exists,
  running or stopped. Nothing listens on ports 5432, 3306, 7474 or 7687.
- The named volumes from `compose.yml` (`<project>_psql_data`, `_mysql_data`, `_neo4j_data`) do not
  exist. Eight anonymous volumes exist, created between 12:04 and 14:59 today, each 0–324 kB, so
  none of them holds the loaded BIRD data (about 1 GB per dump).
- So the spec's "current state" (containers running, BIRD loaded into `bird_mini` and `BIRD`,
  `split_bird.py` possibly applied) does not hold on this machine right now. The data must be loaded
  again before M1.
- Images that are present: `postgres:17` (17.12), `mysql:latest` (26.10.0.1), `neo4j:latest`
  (Community 2026.11.0). The spec says Neo4j 5.26; the compose file uses `latest`.
- `compose.yml` creates the PostgreSQL database `thesis_psql_db`; the spec expects BIRD in
  `bird_mini`. This is fine as long as `bird_mini` is created when the dump is loaded.
- Ollama runs on the host (port 11434) with several Qwen models, including `qwen3.5:9b`.

### N-002 · 2026-12-16 · BIRD dump files: same 75 tables as SQLite, and both declare foreign keys
**Checked:** read-only, on the files in `data/raw/bird_minidev_raw/minidev/`:
- table names from `sqlite_master` in the 11 `dev_databases/*/*.sqlite` files;
- `CREATE TABLE` names in `MINIDEV_postgresql/BIRD_dev.sql` and `MINIDEV_mysql/BIRD_dev.sql`;
- foreign-key statements in the dumps (PG: `ADD CONSTRAINT … FOREIGN KEY`; MySQL:
  `CONSTRAINT … FOREIGN KEY` inside `CREATE TABLE`).

**Found:**
- 75 tables in each of the three sources, with identical lower-cased names. No table name occurs in
  more than one BIRD database, so `scripts/split_bird.py` can assign every table.
- Both dumps put all tables into one namespace: PostgreSQL schema `public` (dumped from PG 14.12);
  MySQL dumped from a database called `BIRD2` (MySQL 8.4.0), with no `CREATE DATABASE` or `USE`
  statement.
- Foreign-key constraint statements: **87 in the PostgreSQL dump, 74 in the MySQL dump.** The two
  engines differ by 13; M1 must find out which constraints differ and why.
- These are text counts on the dump files, not checks on loaded databases. M1 confirms them with
  `schemamap inspect-sources` once the data is loaded.

### N-003 · 2026-12-16 · SQLite originals: declared foreign keys and multi-table questions
**Checked:** read-only. `PRAGMA foreign_key_list` on every table of the 11 SQLite files; connected
groups of tables in each database's FK graph; a rough regex count of gold SQL (SQLite dialect) in
`mini_dev_sqlite.json` that uses `JOIN` or a comma join.

**Found:**
- All 11 databases declare FKs (105 in total). In 9 of them every table is reachable from every
  other through FKs (one connected group).
- Exceptions: `card_games` (6 tables, 2 groups) and `debit_card_specializing` (5 tables, 4 groups).
  Their joins are partly undeclared and would have to come from BIRD's descriptions or the gold SQL.
- 407 of 500 questions (81%) use two or more tables. This is an upper bound on questions that can
  become cross-database after a split; the real number depends on the split.
- Example, `financial`: `account.district_id → district`, `card.disp_id → disp`,
  `client.district_id → district`, `disp.client_id → client`, `disp.account_id → account`,
  `loan.account_id → account`, `order.account_id → account`, `trans.account_id → account`.

**Meaning for the split:** splitting *whole* BIRD databases between the engines gives zero
connections, because the 11 databases are unrelated. Splitting the *tables of each database*
between the engines cuts FKs, and each cut FK becomes a cross-database link with a known answer.
