"""Effort probe (ported from Part 1's harness/effort_probe.py): is each effort level a real, different setting for this
model on its pinned endpoint? Sends one fixed hard question N times per level in a seeded order, checks every call's
provider, served model, and billed cost, and records the reasoning tokens. Levels that answer on the pinned endpoint
become "checked"; adjacent levels are "distinct" when their reasoning tokens separate: exact one-sided Mann-Whitney
p <= 0.05, which with 3 calls a level means every call at the higher level reasoned more than every call below it.
Before each call, spend plus that call's worst case (max_tokens at the output price, x2) must stay within the cap."""
import itertools
import json
import re
import random
import statistics
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from . import keys, openrouter, paths, prices, registry
from .classify import norm
from .reconcile import call_cost, rates

QUESTION = ("How many permutations p of {1, 2, ..., 8} satisfy p(i) != i and p(i) != (i mod 8) + 1 "
            "for every i? Answer with the number only.", "4738")  # the menage number U_8 (OEIS A000179)
MAX_TOKENS = 12000


def call(row, effort, key):
    body = {"model": row["id"], "messages": [{"role": "user", "content": QUESTION[0]}], "max_tokens": MAX_TOKENS,
            "provider": {"only": [row["provider"]], "allow_fallbacks": False}, "usage": {"include": True}}
    if effort:
        body["reasoning"] = {"effort": effort}
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(body, f)
    r = subprocess.run(["curl", "-s", "--max-time", "600", "-H", "@-", "-H", "Content-Type: application/json",
                        "--data-binary", f"@{f.name}", "https://openrouter.ai/api/v1/chat/completions"],
                       input=f"Authorization: Bearer {key}\n", capture_output=True, text=True)
    Path(f.name).unlink()
    try:
        return json.loads(r.stdout)
    except ValueError:
        return {"error": {"message": (r.stdout or r.stderr)[-300:]}}


def mann_whitney_p(lo, hi):
    """Exact one-sided p that `hi` reasons more than `lo` (enumerates all splits; small samples only)."""
    u = sum((y > x) + 0.5 * (y == x) for x in lo for y in hi)
    allv, n2 = lo + hi, len(hi)
    cnt = tot = 0
    for c in itertools.combinations(range(len(allv)), n2):
        rest = [allv[i] for i in range(len(allv)) if i not in c]
        uu = sum((allv[i] > x) + 0.5 * (allv[i] == x) for i in c for x in rest)
        tot += 1
        cnt += uu >= u
    return cnt / tot


def probe(key_name: str, efforts: list[str] | None = None, repeats: int = 3, cap: float = 1.0, seed: int = 20261217, log=print):
    row = registry.openrouter_rows()[key_name]
    efforts = efforts or row.get("candidate_efforts") or row["efforts"]
    key = keys.get_key()[0]
    if not key:
        raise SystemExit("no OpenRouter key: run `model-fit auth`")
    prices.ensure(row["price_id"])
    from .reconcile import price_sheet
    pricing, sheet = price_sheet(row["price_id"], row["provider"])
    sched = [(e, k) for e in efforts for k in range(1, repeats + 1)]
    random.Random(seed).shuffle(sched)
    out_dir = paths.home() / "probes" / f"{key_name}-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}"
    out_dir.mkdir(parents=True)
    before = openrouter.key_usage()
    spent, rows = 0.0, []
    for i, (effort, k) in enumerate(sched, 1):
        windows = any("utc_start" in o or "utc_days" in o for o in pricing.get("overrides", []))
        worst = MAX_TOKENS * float(pricing["completion"]) * (2 if windows else 1)  # x2 only where peak windows exist
        if spent + worst > cap:
            log(f"STOP: the next call could pass the ${cap} cap (spent ${spent:.4f}, worst case ${worst:.4f})")
            break
        r = call(row, effort, key)
        u = r.get("usage") or {}
        ch = (r.get("choices") or [{}])[0]
        content = ((ch.get("message") or {}).get("content") or "").strip()
        when = datetime.fromtimestamp(r.get("created") or datetime.now(timezone.utc).timestamp(), tz=timezone.utc)
        computed = call_cost(rates(pricing, u.get("prompt_tokens") or 0, when), u) if u else None
        billed = u.get("cost")
        flags = []
        if not u:
            flags.append({"error": (r.get("error") or {}).get("message", "no usage")[:200]})
        elif billed is None or abs(computed - billed) > max(1e-6, 0.01 * billed):
            flags.append({"cost_check_failed": [billed, computed]})
        if u and (norm(r.get("provider")) != norm(row["provider_name"]) or r.get("model") != row["served"]):
            flags.append({"provider_or_model_mismatch": [r.get("provider"), r.get("model")]})
        rec = {"seq": i, "effort": effort, "repeat": k, "provider": r.get("provider"), "served": r.get("model"),
               "reasoning_tokens": (u.get("completion_tokens_details") or {}).get("reasoning_tokens"),
               "completion_tokens": u.get("completion_tokens"), "billed": billed, "computed": computed,
               "answer": content[:40], "correct": (re.findall(r"\d+", content.replace(",", "")) or [""])[0] == QUESTION[1], "flags": flags}
        spent += billed or 0
        rows.append(rec)
        with (out_dir / "results.jsonl").open("a") as f:
            f.write(json.dumps(rec) + "\n")
        log(f"  {i:2}: {effort:7} r{k}: reasoning {rec['reasoning_tokens']}, answer {rec['answer']!r}, ${billed or 0:.5f} "
            f"{[list(x)[0] for x in flags] or ''}")
    after = openrouter.settled_key_usage((before or 0) + spent) if before is not None else None
    ok_levels = sorted({r["effort"] for r in rows if not r["flags"]}, key=efforts.index)
    by = {e: [r["reasoning_tokens"] or 0 for r in rows if r["effort"] == e and not r["flags"]] for e in ok_levels}
    distinct = []
    for a, b in zip(ok_levels, ok_levels[1:]):
        if len(by[a]) >= 3 and len(by[b]) >= 3:
            p = mann_whitney_p(by[a], by[b])
            distinct.append({"lower": a, "higher": b, "p_higher_reasons_more": round(p, 3), "distinct": p <= 0.05 + 1e-12})
    summary = {"key": key_name, "id": row["id"], "provider": row["provider"], "price_sheet": sheet, "date": datetime.now(timezone.utc).date().isoformat(),
               "spent_usd": round(spent, 6), "key_usage_delta_usd": round(after - before, 6) if (after is not None and before is not None) else None,
               "levels_checked": ok_levels, "reasoning_tokens": by,
               "medians": {e: statistics.median(v) for e, v in by.items() if v}, "steps": distinct,
               "flagged_calls": sum(1 for r in rows if r["flags"]), "correct": sum(r["correct"] for r in rows), "calls": len(rows)}
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    summary["folder"] = str(out_dir)
    return summary
