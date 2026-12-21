"""The decision file (locked-idea.md, "The receipt"): written before any spend, hashed and dated. It names the
incumbent setting, the challengers, the must-pass task ids, the absolute bar (a solve rate in percent each switch
must reach), the gain in points that would justify a switch, and the dollar cap. A file edited after it was sealed
is refused, so a must-pass list cannot be written after the results.

Format: JSON (model-fit.decision.json) with the body under "decision" and the seal under "sealed".
"""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

FIELDS = ("incumbent", "challengers", "must_pass", "bar", "min_gain", "cap_usd", "tasks", "tasks_root", "attempts")


def _digest(body: dict) -> str:
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def write(path: Path, incumbent: str, challengers: list[str], tasks: list[str], must_pass: list[str] | None = None,
          bar: float | None = None, min_gain: float = 0, cap_usd: float = 5.0, tasks_root: str = "", attempts: int = 3) -> dict:
    if not challengers:
        raise ValueError("name at least one challenger")
    if incumbent in challengers:
        raise ValueError("the incumbent cannot also be a challenger")
    unknown = sorted(set(must_pass or []) - set(tasks))
    if unknown:
        raise ValueError(f"must-pass tasks not in the task set: {unknown}")
    if bar is not None and not 0 <= bar <= 100:
        raise ValueError("the bar is a solve rate in percent (0-100)")
    body = {"incumbent": incumbent, "challengers": list(challengers), "must_pass": list(must_pass or []),
            "bar": bar, "min_gain": min_gain, "cap_usd": cap_usd, "tasks": sorted(tasks), "tasks_root": str(tasks_root),
            "attempts": int(attempts)}
    doc = {"decision": body, "sealed": {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                        "sha256": _digest(body)}}
    Path(path).write_text(json.dumps(doc, indent=2) + "\n")
    return doc


def read(path: Path) -> dict:
    """The decision body, after checking it was not edited since it was sealed."""
    doc = json.loads(Path(path).read_text())
    body, sealed = doc.get("decision"), doc.get("sealed") or {}
    if body is None or set(body) != set(FIELDS):
        raise SystemExit(f"{path}: not a model-fit decision file")
    if _digest(body) != sealed.get("sha256"):
        raise SystemExit(f"{path} was edited after it was sealed at {sealed.get('at')}: write a new decision file "
                         "(model-fit init) before the run, never after")
    return body
