## What this is

Natural-language questions over several company databases (here: PostgreSQL and MySQL), answered
by small local language models with help from a knowledge graph that maps the databases' tables,
columns, meanings and the links between them. Part 1 (`src/schemamap`) builds that map offline.

The build specs are in `docs/specs/`. What changed, and when, is in `docs/changelog.md`;
why, in `docs/decisions.md`.

## Development

Requires [uv](https://docs.astral.sh/uv/) and Python 3.11+.

```bash
make check     # install pinned versions into .venv, lint, run the tests
```

Other targets: `make install`, `make test`, `make lint`, `make format`, `make lock` (re-resolve
dependencies and regenerate `requirements.txt`). To install into an already active virtualenv
(for example pyenv's `.thesis`) instead of `.venv`: `uv sync --active`.

Database passwords live in `.env` (gitignored); `.env.example` lists the variable names.

## Loading the BIRD data (reference copies)

Needs the BIRD Mini-Dev download unpacked in `data/raw/bird_minidev_raw/` and a filled-in `.env`.
These are the commands used on 2026-12-16 (see `docs/notebook.md`, N-004). Nothing is dropped.
The two create steps fail if the database already exists: stop there, because loading a dump
twice fails or duplicates data.

```bash
docker compose up -d postgres mysql
D=data/raw/bird_minidev_raw/minidev

# PostgreSQL -> database bird_mini (owner lines name a role from the dataset author's machine)
docker exec psql_data_store sh -c 'createdb -U "$POSTGRES_USER" bird_mini'
sed -E '/^ALTER (TABLE|SEQUENCE) [^ ]+ OWNER TO [^;]+;$/d' $D/MINIDEV_postgresql/BIRD_dev.sql \
  | docker exec -i psql_data_store sh -c 'psql -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d bird_mini'

# MySQL -> database BIRD
docker exec mysql_data_store sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -uroot -e "CREATE DATABASE BIRD CHARACTER SET utf8mb4"'
docker exec -i mysql_data_store sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -uroot BIRD' \
  < $D/MINIDEV_mysql/BIRD_dev.sql

# One schema (PG) / database (MySQL) per BIRD database. Dry run first; add --apply to do it.
set -a; . ./.env; set +a
uv run python scripts/split_bird.py --sqlite-dir data/raw/bird_minidev_raw \
  --pg-url "$BIRD_PG_URL" --mysql-url "$BIRD_MY_URL"
```

## Pipeline commands

```bash
uv run schemamap inspect-sources   # M1: read-only data checks against the SQLite originals
```

Each run writes its outputs and a `manifest.json` to `artifacts/<run_id>/`.
