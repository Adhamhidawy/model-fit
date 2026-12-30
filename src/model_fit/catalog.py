"""Live lists of models and prices, so nothing model-fit shows depends on a list written by hand.

  openrouter   OpenRouter's public model list: release date, price, and the effort levels each model accepts
  models-dev   models.dev, the public price list OpenCode itself uses: the API list price of every vendor's models

Both are public pages read with no key and nothing about the person or their code. A copy is kept for a day in
MODEL_FIT_HOME/catalog and used when the network is down. MODEL_FIT_OFFLINE=1 never touches the network (tests).
"""
import json
import os
import re
import subprocess
import threading
import time
from collections import Counter
from datetime import date, datetime, timedelta, timezone

from . import paths

SOURCES = {"openrouter": "https://openrouter.ai/api/v1/models", "models-dev": "https://models.dev/api.json"}
MAX_AGE = 24 * 3600
RECENT_DAYS = 120   # the short list shows models released in this window...
SHORT_LIST = 40     # ...at most this many...
KNOWN_LAB = 5       # ...from labs with at least this many coding-capable models on OpenRouter
_MEMORY: dict = {}
_LOCK = threading.Lock()


def _trim(name: str, raw) -> dict:
    if name == "models-dev":
        return {p: {m: {"cost": v.get("cost"), "released": v.get("release_date")} for m, v in (d.get("models") or {}).items()}
                for p, d in raw.items()}
    out = {}
    for m in raw["data"]:
        r, p = m.get("reasoning") or {}, m.get("pricing") or {}
        out[m["id"]] = {
            "id": m["id"], "slug": m.get("canonical_slug") or m["id"], "name": (m.get("name") or m["id"]).split(": ", 1)[-1],
            "released": datetime.fromtimestamp(m.get("created") or 0, timezone.utc).date().isoformat(),
            "input": float(p.get("prompt") or 0) * 1e6, "output": float(p.get("completion") or 0) * 1e6,
            "efforts": r.get("supported_efforts") or [], "max_tokens": (m.get("top_provider") or {}).get("max_completion_tokens"),
            "coding": "tools" in (m.get("supported_parameters") or [])
                      and (m.get("architecture") or {}).get("output_modalities") == ["text"]}
    return out


def load(name: str, refresh: bool = False) -> dict:
    """{"data": {...} or None, "fetched": "YYYY-MM-DD" or None, "live": bool}. "live" is False when the network could not
    be reached and an older copy (or nothing) is returned."""
    with _LOCK:
        if name in _MEMORY and not refresh:
            return _MEMORY[name]
        path, kept = paths.home() / "catalog" / f"{name}.json", None
        try:
            kept = json.loads(path.read_text())
        except (OSError, ValueError):
            pass
        fresh = kept and time.time() - kept["at"] < MAX_AGE
        if (refresh or not fresh) and not os.environ.get("MODEL_FIT_OFFLINE"):
            r = subprocess.run(["curl", "-sS", "--fail", "--compressed", "--max-time", "40", SOURCES[name]], capture_output=True, text=True)
            try:
                kept = {"at": time.time(), "data": _trim(name, json.loads(r.stdout))}
                fresh = True
                path.parent.mkdir(parents=True, exist_ok=True)
                tmp = path.with_suffix(f".{os.getpid()}.tmp")
                tmp.write_text(json.dumps(kept))
                os.replace(tmp, path)
            except (ValueError, KeyError, TypeError, AttributeError):
                fresh = False  # no answer, or not the shape expected: the kept copy, if any, stands
            except OSError:
                pass
        out = {"data": kept["data"] if kept else None, "live": bool(fresh),
               "fetched": datetime.fromtimestamp(kept["at"], timezone.utc).date().isoformat() if kept else None}
        _MEMORY[name] = out
        return out


def openrouter(refresh: bool = False) -> dict:
    return load("openrouter", refresh)["data"] or {}


def find(model_id: str) -> dict | None:
    """One OpenRouter model by its id or its dated name."""
    d = openrouter()
    return d.get(model_id) or next((m for m in d.values() if m["slug"] == model_id and ":" not in m["id"]), None)


# ------------------------------------------------------------------------------------------- families and versions

EFFORTS = {"none", "minimal", "low", "medium", "high", "xhigh", "max"}


def family(model_id: str) -> tuple:
    """('claude-opus', (5, 6)) from claude-opus-5-6, anthropic/claude-opus-5.6, or claude-opus-5-6-20261221;
    ('gemini-neon', (4,)) from gemini-4-neon-high. Dates and effort endings are left out."""
    words, version = [], []
    for w in re.split(r"[-_]", model_id.split("/")[-1].split(":")[0].lower()):
        if re.fullmatch(r"\d{4,}", w) or w in EFFORTS:
            continue
        m = re.fullmatch(r"([a-z]*?)v?(\d+(?:\.\d+)*)", w)
        if m:
            version += [int(x) for x in m.group(2).split(".")]
            if m.group(1):
                words.append(m.group(1))
        else:
            words.append(w)
    return "-".join(words), tuple(version)


def recent(today: date | None = None) -> list:
    """The short list: the newest model of each family, released lately, from labs that keep releasing coding models."""
    models = [m for m in openrouter().values() if m["coding"] and ":" not in m["id"] and not m["id"].startswith("~")
              and "contributor" not in m["id"]]
    labs = Counter(m["id"].split("/")[0] for m in models)
    since = ((today or datetime.now(timezone.utc).date()) - timedelta(days=RECENT_DAYS)).isoformat()
    out, seen = [], set()
    for m in sorted(models, key=lambda m: m["released"], reverse=True):
        key = (m["id"].split("/")[0], family(m["id"])[0])
        if key in seen or labs[key[0]] < KNOWN_LAB or m["released"] < since:
            continue
        seen.add(key)
        out.append(m)
    return out[:SHORT_LIST]


LAB_OF_TOOL = {"claude-code": "anthropic", "codex": "openai", "agy": "google"}


def newer_than(tool: str, models: list) -> list:
    """Models the tool's lab has released that are newer than anything the tool lists in the same family. A tool only
    knows the models its own version ships with, so this means the tool needs an update."""
    lab, have = LAB_OF_TOOL.get(tool), {}
    for m in models:
        f, v = family(m["id"])
        have[f] = max(have.get(f, ()), v)
    out = {}
    for m in openrouter().values() if lab else ():
        if not m["id"].startswith(lab + "/") or ":" in m["id"] or not m["coding"]:
            continue
        f, v = family(m["id"])
        if f in have and v > have[f]:
            have[f], out[f] = v, m
    return sorted(out.values(), key=lambda m: m["released"], reverse=True)
