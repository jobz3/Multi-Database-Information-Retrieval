Beginning of the end 
The final mission starts here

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
