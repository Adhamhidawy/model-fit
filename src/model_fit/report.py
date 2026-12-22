"""Reading a run's raw rows."""
import json
from datetime import datetime
from pathlib import Path


def load(path: Path):
    return [json.loads(l) for l in path.read_text().splitlines() if l.strip()] if path.exists() else []


def _secs(r):
    if r.get("agent_seconds") is not None:  # delegated episodes: the CLI's own run time, not the replay step
        return r["agent_seconds"]
    try:
        a = datetime.fromisoformat(r["agent_started_at"].replace("Z", "+00:00"))
        b = datetime.fromisoformat(r["agent_finished_at"].replace("Z", "+00:00"))
        return (b - a).total_seconds()
    except Exception:
        return None
