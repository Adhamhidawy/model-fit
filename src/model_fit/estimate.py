"""Estimated cost for setups with no per-call bill (your own Claude Code, Codex, OpenCode, or Antigravity login).

The estimate is the tokens the tool reported, priced at the vendor's published API list price from a dated sheet
(data/prices/official-*.json). It is labeled as an estimate everywhere: a subscription bills differently. A model with
no published price gets no estimate, never $0.

How each tool's usage is read:
  Claude Code  input, 5-minute and 1-hour cache writes, cache reads, output (thinking is part of output). Haiku 5.5's
               higher price for prompts over 100,000 tokens is not applied: the CLI reports per-request sizes for its
               last request only.
  Codex        input (which includes the cached part), cached input, output (reasoning is part of output). The
               above-272,000-token rate is not applied per request: Codex reports usage per turn.
  Antigravity  input (new tokens only), cache reads on top, output (thinking is part of output). Checked against a real
               run's per-step usage (2026-12-21): step input 2,604 + cache reads 12,576, step total 2,692 = input + output.
  OpenCode     OpenCode reports its own cost per step: real charges on Console models, allowance on OpenCode Go, and
               nothing for free models. That figure is used as reported.
"""
import json
import re

from . import paths

EFFORT_SUFFIX = re.compile(r"-(none|low|medium|high|xhigh|max)$")


def sheet() -> dict:
    found = sorted(p for d in paths.prices_dirs() if d.exists() for p in d.glob("official-*.json"))
    if not found:
        raise SystemExit("no official price sheet (data/prices/official-*.json)")
    return json.loads(found[-1].read_text())


HOSTS = ("claude-code", "codex", "opencode", "agy")


def split_arm(arm: str) -> tuple:
    """'claude-code.claude-haiku-5-5@low' -> ('claude-code', 'claude-haiku-5-5'); OpenRouter names have no tool prefix
    (and may contain dots: minimax-m3.1-flash@medium)."""
    for h in HOSTS:
        if arm.startswith(h + "."):
            return h, arm[len(h) + 1:].rsplit("@", 1)[0]
    return "openrouter", arm.rsplit("@", 1)[0]


def price_for(model: str, prices: dict):
    m = model.split("/")[-1]
    if m in prices:
        return m, prices[m]
    base = EFFORT_SUFFIX.sub("", m)  # Antigravity ids carry the effort: gemini-4-neon-high
    return (base, prices[base]) if base in prices else (m, None)


def per_million(tokens, rate) -> float:
    return (tokens or 0) * rate / 1e6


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


READERS = {"claude-code": claude, "codex": codex, "agy": antigravity}


def no_usage(row: dict) -> bool:
    """No token counts at all: a tool stopped at the time limit may never report them. Unknown, not free."""
    return not any(v for v in (row.get("host_usage") or {}).values() if isinstance(v, (int, float)))


def estimate(row: dict, prices: dict | None = None) -> dict:
    """{"usd": float or None, "basis": "...", "missing": reason or None} for one subscription row."""
    harness, model = split_arm(row.get("arm", ""))
    if harness == "opencode":
        c = row.get("host_cost_usd")
        if c is None or (not c and no_usage(row)):
            return {"usd": None, "basis": "opencode", "missing": "OpenCode reported no cost"}
        return {"usd": round(c, 6), "basis": "as reported by OpenCode", "missing": None}
    reader = READERS.get(harness)
    if reader is None:
        return {"usd": None, "basis": harness, "missing": f"no estimate for {harness} setups"}
    u = row.get("host_usage") or {}
    if no_usage(row):
        return {"usd": None, "basis": harness, "missing": "the tool reported no token usage"}
    key, p = price_for(model, (prices or sheet())["models"])
    if p is None:
        return {"usd": None, "basis": harness, "missing": f"no published price for {key}"}
    return {"usd": round(reader(u, p), 6), "basis": f"{key} at the API list price", "missing": None}
