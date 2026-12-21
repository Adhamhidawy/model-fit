"""Cost check: recompute each call's cost from the pinned endpoint's price sheet and compare it
with the cost OpenRouter billed (usage.cost). Fails any call off by more than max($1e-6, 1%).

Price sheets are endpoints-<author>_<model>-<date>.json (OpenRouter /endpoints output), looked up in the
user's fetched sheets (MODEL_FIT_HOME/prices) and then the dated sheets that ship with the package.
The pinned endpoint is the one whose tag equals the provider slug sent in the run config
(model_kwargs.provider.only[0]). Overrides are applied: long-prompt tiers (min_prompt_tokens)
and time-of-day windows (utc_days + utc_start/utc_end as HHMM, end 0 = midnight).
Reasoning tokens are part of completion_tokens on OpenRouter, so they are not added twice.
"""

import json

from . import paths
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


# Dated model ids sent in requests -> the model id the price sheets were saved under.
PRICE_ALIASES = {
    "anthropic/claude-opus-5.5-20260921": "anthropic/claude-opus-5.5",
    "anthropic/claude-haiku-5.5-20261007": "anthropic/claude-haiku-5.5",
    "google/gemini-4-neon-20261118": "google/gemini-4-neon",
    "deepseek/deepseek-v4.1-flash-20261017": "deepseek/deepseek-v4.1-flash-1017",
    # Saved as endpoints-meta_muse-ember-1.1_free-<date>.json (a colon can't go in the file name).
    "meta/muse-ember-1.1:free": "meta/muse-ember-1.1_free",
    # Muse Ember 1.1 through OpenCode Go (model id without an author prefix).
    "muse-ember-1.1-free": "opencode-go/muse-ember-1.1-free",
}


def price_sheet(model_id, tag):
    model_id = PRICE_ALIASES.get(model_id, model_id)
    from . import registry
    for r in registry.table()["openrouter"]:
        if r["id"] == model_id:
            model_id = r["price_id"]
            break
    files = sorted((f for d in paths.prices_dirs() for f in d.glob(f"endpoints-{model_id.replace('/', '_')}-*.json")),
                   key=lambda f: f.name)
    if not files:
        raise SystemExit(f"no price sheet for {model_id}")
    # Newest sheet that lists the endpoint: a host that later left the listing (DeepSeek's own endpoint for 1017
    # after 2026-12-14) keeps the price recorded while it served the runs.
    for path in reversed(files):
        for e in json.loads(path.read_text())["data"]["endpoints"]:
            if e.get("tag") == tag:
                if float(e["pricing"].get("discount", 0) or 0) != 0:
                    raise SystemExit(f"{path.name}: endpoint {tag} has a discount; the cost check does not model it")
                return e["pricing"], path.name
    raise SystemExit(f"no endpoint tagged {tag!r} in {', '.join(f.name for f in files)}")


def window_matches(ov, when):
    if "utc_days" in ov and DAYS[when.weekday()] not in ov["utc_days"]:
        return False
    if "utc_start" in ov:
        hhmm = when.hour * 100 + when.minute
        start, end = ov["utc_start"], ov["utc_end"] or 2400
        if not (start <= hhmm < end):
            return False
    return True


def rates(pricing, prompt_tokens, when):
    r = {k: float(v) for k, v in pricing.items() if isinstance(v, str)}
    for ov in pricing.get("overrides", []):
        if "min_prompt_tokens" in ov and prompt_tokens < ov["min_prompt_tokens"]:
            continue
        if ("utc_days" in ov or "utc_start" in ov) and not window_matches(ov, when):
            continue
        r.update({k: float(v) for k, v in ov.items() if isinstance(v, str)})
    return r


def call_cost(r, u):
    ptd = u.get("prompt_tokens_details") or {}
    prompt = u.get("prompt_tokens") or 0
    cached = ptd.get("cached_tokens") or 0
    write = ptd.get("cache_write_tokens") or 0
    fresh = prompt - cached - write
    return (
        fresh * r.get("prompt", 0)
        + cached * r.get("input_cache_read", r.get("prompt", 0))
        + write * r.get("input_cache_write", r.get("prompt", 0))
        + (u.get("completion_tokens") or 0) * r.get("completion", 0)
    )


