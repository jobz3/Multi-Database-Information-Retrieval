# AI-use log

For the thesis's declaration of AI use: which parts were built with Claude Code (Anthropic), per
milestone. The detailed timeline is in `changelog.md`.

| Milestone | Date | Built with Claude Code | Done by the author |
|---|---|---|---|
| M0 Skeleton | 2026-12-16 | Folder layout, `pyproject.toml`/`uv.lock`, Makefile, `.gitignore`, `schemamap` CLI stub, architecture and CLI tests, docs stubs, decisions D-001–D-008; moved the existing scripts; inspected the environment and raw files (notebook N-001, N-002). | Build specs; existing adapters, `split_bird.py`, `retrieve.py`, `compose.yml`; review of M0. |
| M1 Data checks | 2026-12-16 | Started the containers and loaded the BIRD dumps; ran `split_bird.py`; `schemamap inspect-sources` (config models, read-only SQLAlchemy adapter, inspection stage, FK proposals, manifest); 54 tests; findings N-004 and decisions D-009–D-012. | Decision to reload the data and apply the split; review of M1; open decisions in D-012. |
