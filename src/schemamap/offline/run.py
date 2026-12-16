"""Run folders and manifests (spec P7): every run writes artifacts/<run_id>/manifest.json."""

import hashlib
import json
import subprocess
from datetime import datetime
from pathlib import Path


def new_run_dir(artifacts: Path, stage: str, started_at: datetime) -> tuple[str, Path]:
    run_id = f"{started_at:%Y%m%d-%H%M%S}-{stage}"
    run_dir = artifacts / run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    return run_id, run_dir


def _git(*args: str) -> str | None:
    try:
        out = subprocess.run(["git", *args], capture_output=True, text=True, check=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip()


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_manifest(
    run_dir: Path,
    *,
    run_id: str,
    stage: str,
    started_at: datetime,
    finished_at: datetime,
    config_files: list[Path],
    outputs: list[str],
    counts: dict[str, int],
) -> Path:
    status = _git("status", "--porcelain")
    manifest = {
        "run_id": run_id,
        "stage": stage,
        "started_at": started_at.isoformat(timespec="seconds"),
        "finished_at": finished_at.isoformat(timespec="seconds"),
        "duration_seconds": round((finished_at - started_at).total_seconds(), 1),
        "git_commit": _git("rev-parse", "HEAD"),
        "git_dirty": None if status is None else bool(status),
        "config_files": {str(p): _sha256(p) for p in config_files},
        "outputs": outputs,
        "counts": counts,
    }
    path = run_dir / "manifest.json"
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return path
