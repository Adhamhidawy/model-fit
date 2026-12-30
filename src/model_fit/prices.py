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


# Never picked on the person's behalf: queues with other prices, and "contributor" endpoints, which are cheaper because the
# provider may use what you send to improve its models (OpenRouter's wording for Solar Pro 4 Contributor, 2026-12-30).
NOT_PICKED = {"flex", "priority", "batch", "spot", "contributor"}
MAKERS = {"qwen": "alibaba"}  # labs whose own endpoint has another name


def maker_endpoint(price_id: str) -> tuple | None:
    """(tag, provider name) of the endpoint run by the lab that made the model, or None when it doesn't run one. Other
    hosts can serve a smaller, lower-precision copy, so the maker's own is used when there is one."""
    name = sheet_path(price_id, "").name[:-len(".json")]
    ensure(price_id)
    newest = sorted((paths.home() / "prices").glob(name + "*.json"))[-1]
    plain = lambda s: "".join(c for c in s.lower() if c.isalnum())
    lab = plain(MAKERS.get(price_id.split("/")[0], price_id.split("/")[0]))
    found = []
    for e in json.loads(newest.read_text())["data"]["endpoints"]:
        base, *variant = (e.get("tag") or "").split("/")
        if len(plain(base)) >= 3 and (plain(base).startswith(lab) or lab.startswith(plain(base))):
            if not NOT_PICKED & set(variant):
                found.append((len(variant), e["tag"], e.get("provider_name")))
    return min(found)[1:] if found else None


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
