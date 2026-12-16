# One-command entry points. `make check` is the M0 acceptance command.
.PHONY: install test lint format check lock

install:          ## create .venv with the pinned versions from uv.lock
	uv sync

test:             ## run the test suite (installs first if needed)
	uv run pytest

lint:             ## lint and format check, no changes
	uv run ruff check .
	uv run ruff format --check .

format:           ## apply lint fixes and formatting
	uv run ruff check --fix .
	uv run ruff format .

check: lint test  ## everything CI would run

lock:             ## re-resolve dependencies, then export requirements.txt for pip users
	uv lock
	uv export --frozen --no-hashes --no-emit-project --all-extras --group dev -o requirements.txt
