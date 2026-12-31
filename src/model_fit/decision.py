"""The run plan: which models, which tasks, how many attempts, and the dollar cap (none when nothing is billed), written before any spend and
sealed (hashed and dated). A plan edited after it was sealed is refused, so nobody can change the comparison after
seeing results.

Format: JSON (model-fit.plan.json) with the body under "plan" and the seal under "sealed".
"""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

FIELDS = ("models", "tasks", "tasks_root", "attempts", "cap_usd")
OPTIONAL = {"task_hashes"}  # each task's contents when the plan was written; plans from before 0.1.1 don't have it


def _digest(body: dict) -> str:
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def write(path: Path, models: list[str], tasks: list[str], cap_usd: float | None = 5.0, tasks_root: str = "",
          attempts: int = 3, task_hashes: dict | None = None) -> dict:
    models = list(models)
    if not models:
        raise ValueError("name at least one model")
    if len(set(models)) != len(models):
        raise ValueError("a model is listed twice")
    if not tasks:
        raise ValueError("name at least one task")
    if cap_usd is not None and cap_usd <= 0:  # None: every model runs on the person's own plans, so nothing is billed
        raise ValueError("the cap must be above $0")
    if int(attempts) < 1:
        raise ValueError("at least 1 attempt per task")
    body = {"models": models, "tasks": sorted(tasks), "tasks_root": str(tasks_root), "attempts": int(attempts),
            "cap_usd": None if cap_usd is None else float(cap_usd), **({"task_hashes": task_hashes} if task_hashes else {})}
    doc = {"plan": body, "sealed": {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                    "sha256": _digest(body)}}
    path = Path(path)
    if path.exists():  # an older plan may be replaced; any other file is someone's work
        try:
            ours = set(json.loads(path.read_text())) == {"plan", "sealed"}
        except (ValueError, TypeError):
            ours = False
        if not ours:
            raise SystemExit(f"{path} exists and is not a model-fit plan: give another name with --out")
    path.write_text(json.dumps(doc, indent=2) + "\n")
    return doc


def read(path: Path) -> dict:
    """The plan body, after checking it was not edited since it was sealed."""
    doc = json.loads(Path(path).read_text())
    body, sealed = doc.get("plan"), doc.get("sealed") or {}
    if body is None or set(body) - OPTIONAL != set(FIELDS):
        raise SystemExit(f"{path}: not a model-fit plan file (write one with model-fit init)")
    if _digest(body) != sealed.get("sha256"):
        raise SystemExit(f"{path} was edited after it was sealed at {sealed.get('at')}: write a new plan "
                         "(model-fit init) before the run, never after")
    return body
