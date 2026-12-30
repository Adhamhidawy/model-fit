"""Estimated cost for setups with no per-call bill (your own Claude Code, Codex, OpenCode, or Antigravity login).

The estimate is the tokens the tool reported, priced at the public API list price: today's from models.dev (catalog.py),
or the sheet that ships with model-fit (data/prices/official-*.json, read from the vendors' own pages) when there is no
network. A run keeps the prices it started with in its manifest. An estimate is labeled as one everywhere: a
subscription bills differently. A model with no published price gets no estimate, never $0, and only a model that is
really free is called free.

How each tool's usage is read:
  Claude Code  input, 5-minute and 1-hour cache writes, cache reads, output (thinking is part of output). Haiku 5.5's
               higher price for prompts over 100,000 tokens is not applied: the CLI reports per-request sizes for its
               last request only.
  Codex        input (which includes the cached part), cached input, output (reasoning is part of output). The
               above-272,000-token rate is not applied per request: Codex reports usage per turn.
  Antigravity  input (new tokens only), cache reads on top, output (thinking is part of output). Checked against a real
               run's per-step usage (2026-12-21): step input 2,604 + cache reads 12,576, step total 2,692 = input + output.
  OpenCode     input (new tokens only), cache reads and writes on top, output, and reasoning on top of output (15 of 90
               real steps had more reasoning than output, 2026-12-30). When OpenCode reports a charge, that is used. It
               reports $0 for a model a plan covers (OpenCode Go), so that one gets a list-price estimate.
"""
import json
import re

from . import catalog, paths

EFFORT_SUFFIX = re.compile(r"-(none|low|medium|high|xhigh|max)$")
HOSTS = ("claude-code", "codex", "opencode", "agy")
VENDOR = {"claude-code": "anthropic", "codex": "openai", "agy": "google"}
ON_THIS_MAC = {"ollama", "lmstudio", "llama.cpp", "local"}


def bundled() -> dict:
    """The dated sheet that ships with model-fit."""
    found = sorted(p for d in paths.prices_dirs() if d.exists() for p in d.glob("official-*.json"))
    if not found:
        raise SystemExit("no official price sheet (data/prices/official-*.json)")
    return json.loads(found[-1].read_text())


def split_arm(arm: str) -> tuple:
    """'claude-code.claude-haiku-5-5@low' -> ('claude-code', 'claude-haiku-5-5'); OpenRouter names have no tool prefix
    (and may contain dots: minimax-m3.1-flash@medium)."""
    for h in HOSTS:
        if arm.startswith(h + "."):
            return h, arm[len(h) + 1:].rsplit("@", 1)[0]
    return "openrouter", arm.rsplit("@", 1)[0]


def _rates(cost: dict) -> dict:
    """models.dev's fields as ours. It lists the 5-minute cache write; Anthropic's 1-hour write is twice the input price."""
    i = cost.get("input") or 0
    return {"input": i, "output": cost.get("output") or 0, "cache_read": cost.get("cache_read", i),
            "cache_write_5m": cost.get("cache_write") or i, "cache_write_1h": 2 * i}


def _paid(cost) -> bool:
    return bool(cost and (cost.get("input") or cost.get("output")))


def arm_price(arm: str) -> dict:
    """{"kind": "list", "rates": ..., "basis": ...}, {"kind": "free", ...}, or {"kind": "none", "missing": why}."""
    harness, model = split_arm(arm)
    book = catalog.load("models-dev")
    live, day = book["data"] or {}, book["fetched"]
    if harness == "opencode":
        provider, _, name = model.split("#")[0].partition("/")
        cost = (live.get(provider, {}).get(name) or {}).get("cost")
        if _paid(cost):
            return {"kind": "list", "rates": _rates(cost), "basis": f"{provider}/{name} at the public list price ({day})"}
        if provider in ON_THIS_MAC:
            return {"kind": "free", "basis": "it runs on this Mac"}
        if re.search(r"[-:]free$", name) or (provider == "opencode" and cost is not None):
            return {"kind": "free", "basis": "a free model"}
        # A plan that lists its models at $0 (a coding plan, say): the same model's price where it is sold per token.
        for p in ("openrouter", *VENDOR.values()):
            for mid, m in live.get(p, {}).items():
                if mid.split("/")[-1] == name and _paid(m.get("cost")):
                    return {"kind": "list", "rates": _rates(m["cost"]), "basis": f"{mid} at the public list price ({day})"}
        return {"kind": "none", "missing": f"no published price for {name}"}
    vendor = VENDOR.get(harness)
    if vendor is None:
        return {"kind": "none", "missing": f"no estimate for {harness} setups"}
    sheet = bundled()
    for name in dict.fromkeys((model, EFFORT_SUFFIX.sub("", model))):  # Antigravity ids carry the effort: gemini-4-neon-high
        cost = (live.get(vendor, {}).get(name) or {}).get("cost")
        if _paid(cost):
            return {"kind": "list", "rates": _rates(cost), "basis": f"{name} at the public list price ({day})"}
        if name in sheet["models"]:
            return {"kind": "list", "rates": sheet["models"][name], "basis": f"{name} at the public list price ({sheet['checked']})"}
    return {"kind": "none", "missing": f"no published price for {EFFORT_SUFFIX.sub('', model) if harness == 'agy' else model}"}


def arm_prices(arms: list) -> dict:
    return {a: arm_price(a) for a in arms}


def per_million(tokens, rate) -> float:
    return (tokens or 0) * (rate or 0) / 1e6


def claude(u: dict, p: dict) -> float:
    split = u.get("cache_creation") or {}
    w1h = split.get("ephemeral_1h_input_tokens") or 0
    w5m = (u.get("cache_creation_input_tokens") or 0) - w1h
    return (per_million(u.get("input_tokens"), p["input"]) + per_million(w5m, p["cache_write_5m"])
            + per_million(w1h, p["cache_write_1h"]) + per_million(u.get("cache_read_input_tokens"), p["cache_read"])
            + per_million(u.get("output_tokens"), p["output"]))


def codex(u: dict, p: dict) -> float:
    cached = u.get("cached_input_tokens") or 0
    return (per_million((u.get("input_tokens") or 0) - cached, p["input"]) + per_million(cached, p["cache_read"])
            + per_million(u.get("output_tokens"), p["output"]))


def antigravity(u: dict, p: dict) -> float:
    return (per_million(u.get("input_tokens"), p["input"]) + per_million(u.get("cache_read_tokens"), p["cache_read"])
            + per_million(u.get("output_tokens"), p["output"]))


def opencode(u: dict, p: dict) -> float:
    return (per_million(u.get("input_tokens"), p["input"]) + per_million(u.get("cache_read_input_tokens"), p["cache_read"])
            + per_million(u.get("cache_creation_input_tokens"), p.get("cache_write_5m", p["input"]))
            + per_million((u.get("output_tokens") or 0) + (u.get("reasoning_output_tokens") or 0), p["output"]))


READERS = {"claude-code": claude, "codex": codex, "agy": antigravity, "opencode": opencode}


def no_usage(row: dict) -> bool:
    """No token counts at all: a tool stopped at the time limit may never report them. Unknown, not free."""
    return not any(v for v in (row.get("host_usage") or {}).values() if isinstance(v, (int, float)))


def estimate(row: dict, prices: dict | None = None) -> dict:
    """{"usd": float or None, "basis": "...", "missing": reason or None} for one attempt on the person's own tool.
    prices: {arm: arm_price()} as saved with the run; an arm that isn't there (an older run) is priced now."""
    arm = row.get("arm", "")
    harness, _ = split_arm(arm)
    if harness == "opencode" and row.get("host_cost_usd"):
        return {"usd": round(row["host_cost_usd"], 6), "basis": "as charged by OpenCode", "missing": None}
    if harness in READERS and no_usage(row):
        return {"usd": None, "basis": harness, "missing": "the tool reported no token usage"}
    p = (prices or {}).get(arm) or arm_price(arm)
    if p["kind"] == "free":
        return {"usd": 0.0, "basis": p["basis"], "missing": None}
    if p["kind"] == "none":
        return {"usd": None, "basis": harness, "missing": p["missing"]}
    return {"usd": round(READERS[harness](row.get("host_usage") or {}, p["rates"]), 6), "basis": p["basis"], "missing": None}


