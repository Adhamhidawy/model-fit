"""Reading a run's raw rows."""
import json
from datetime import datetime
from pathlib import Path


def load(path: Path):
    return [current(json.loads(l)) for l in path.read_text().splitlines() if l.strip()] if path.exists() else []


def current(row: dict) -> dict:
    """Runs made before 2026-12-30 counted an attempt as failed when it changed an existing test, even if its code passed
    every test ("touched_forbidden"). Read them under today's rule; the raw file is left as it was."""
    if row.get("class") != "touched_forbidden":
        return row
    if row.get("limit_hit") or (row.get("host") or {}).get("timed_out"):
        cls = "timed_out"
    elif row.get("now_pass_exit") == 0:
        cls = "solved" if row.get("still_pass_exit") == 0 else "broke_something"
    else:
        cls = "failed"
    return row | {"class": cls, "solved": cls == "solved", "tests_edited": True}


def _secs(r):
    if r.get("agent_seconds") is not None:  # delegated episodes: the CLI's own run time, not the replay step
        return r["agent_seconds"]
    try:
        a = datetime.fromisoformat(r["agent_started_at"].replace("Z", "+00:00"))
        b = datetime.fromisoformat(r["agent_finished_at"].replace("Z", "+00:00"))
        return (b - a).total_seconds()
    except Exception:
        return None
