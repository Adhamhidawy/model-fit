"""Live price sheets: OpenRouter's endpoint list for a model, fetched at run time and kept, dated, in
MODEL_FIT_HOME/prices (the run's manifest records each sheet's hash). The cost check reads the newest sheet that lists
the pinned endpoint (reconcile.price_sheet)."""
import json
import subprocess
from datetime import datetime, timezone

from . import paths


def sheet_path(price_id: str, date: str):
    return paths.home() / "prices" / f"endpoints-{price_id.replace('/', '_').replace(':', '_')}-{date}.json"


def fetch(price_id: str) -> dict:
    r = subprocess.run(["curl", "-sS", "--max-time", "30", f"https://openrouter.ai/api/v1/models/{price_id}/endpoints"],
                       capture_output=True, text=True)
    try:
        data = json.loads(r.stdout)["data"]
        assert data["endpoints"]
    except Exception:
        raise SystemExit(f"could not fetch the price sheet for {price_id}: {(r.stdout or r.stderr)[:200]}")
    return {"data": data}


def ensure(price_id: str) -> str:
    """Today's sheet for this model, fetched if missing. Returns the file name."""
    date = datetime.now(timezone.utc).date().isoformat()
    p = sheet_path(price_id, date)
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(fetch(price_id), indent=1) + "\n")
    return p.name


def endpoint(price_id: str, tag: str) -> dict | None:
    ensure(price_id)
    from .reconcile import price_sheet
    try:
        pricing, _ = price_sheet(price_id, tag)
        return pricing
    except SystemExit:
        return None


def per_million(pricing: dict) -> tuple[float, float, float | None]:
    f = lambda k: float(pricing[k]) * 1e6 if pricing.get(k) not in (None, "") else None
    return f("prompt"), f("completion"), f("input_cache_read")
