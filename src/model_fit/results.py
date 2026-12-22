"""Results for one run: the numbers for each model and each task, and nothing that decides for you.

Per model: attempts solved, tasks solved on every attempt, cost (measured, or estimated for subscription setups),
cost per solve, median time, tokens (input, cached, output, reasoning), calls, attempts that failed to run, and
attempts with review flags. Per task: solved or failed for each model ("2 of 3" with more attempts).

One neutral line on luck: how big a gap in solve rate has to be before it is more than chance. That is about 1.4
times the larger single-rate noise (1/sqrt(n) for n attempts), widened (Bonferroni) for the number of model pairs.
It says how sure the numbers can be; it never says which model to use.

Everything is computed from the run's raw rows, so any run, old or new, can be shown the same way.
"""
import hashlib
import json
import math
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from .report import _secs, load

REVIEW_FLAGS = ("outside_paths", "suspicious_commands", "tests_edited", "config_changed", "sandbox_denials",
                "extra_tools", "network_blocked", "network_commands")
TOKEN_KEYS = ("prompt_tokens", "cached_tokens", "completion_tokens", "reasoning_tokens")


def z_two_sided(alpha):
    lo, hi = 0.0, 10.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if 1 - math.erf(mid / math.sqrt(2)) > alpha:
            lo = mid
        else:
            hi = mid
    return mid


def gap_threshold(n_a, n_b, m):
    """Points a gap must exceed: 1.4 x the larger single-rate noise, widened for m comparisons."""
    return 100 * 1.4 * max(1 / math.sqrt(n_a), 1 / math.sqrt(n_b)) * (z_two_sided(0.05 / max(m, 1)) / 1.96)


def model_stats(rows: list) -> dict:
    """rows: every row of one model, scored or not."""
    scored = [r for r in rows if r.get("scored", True)]
    per_task = defaultdict(list)
    for r in scored:
        per_task[r["task"]].append(bool(r.get("solved")))
    n, s = len(scored), sum(bool(r.get("solved")) for r in scored)
    measured = bool(scored) and all(r.get("cost_billed") is not None or r.get("cost_reported") is not None for r in scored) \
        and not any("cost_unknown" in f for r in scored for f in r.get("flags", []))
    spend = sum((r.get("cost_reported") if r.get("cost_reported") is not None else r.get("cost_billed")) or 0
                for r in scored) if measured else None
    secs = [x for x in map(_secs, scored) if x is not None]
    flagged = sum(1 for r in rows if r.get("tests_edited") or any(k in REVIEW_FLAGS for f in r.get("flags", []) for k in f))
    est, missing, est_missing = None, None, 0
    if not measured and scored:
        from . import estimate
        prices = estimate.sheet()
        e = [estimate.estimate(r, prices) for r in scored]
        got = [x["usd"] for x in e if x["usd"] is not None]
        missing = next((x["missing"] for x in e if x["missing"]), None)
        est = round(sum(got), 6) if got else None
        est_missing = len(e) - len(got)
    return {"attempts": n, "solved": s, "rate": round(100 * s / n, 1) if n else None, "tasks": len(per_task),
            "tasks_solved_every_attempt": sum(all(v) for v in per_task.values()),
            "cost": "measured" if measured else "not measured",
            "spend_usd": round(spend, 6) if spend is not None else None,
            "usd_per_solve": round(spend / s, 6) if spend is not None and s else None,
            "median_seconds": round(statistics.median(secs), 1) if secs else None,
            "tokens": {k: sum(r.get(k) or 0 for r in scored) for k in TOKEN_KEYS},
            "calls": sum(r.get("n_calls") or 0 for r in scored),
            "estimate_usd": est, "estimate_missing": missing, "attempts_without_estimate": est_missing,
            "unscored": sum(1 for r in rows if not r.get("scored", True)), "flagged_attempts": flagged,
            "per_task": {t: {"solved": sum(v), "attempts": len(v)} for t, v in per_task.items()}}


def build(run_dir: Path) -> dict:
    run_dir = Path(run_dir)
    manifest = json.loads((run_dir / "manifest.json").read_text())
    rows = load(run_dir / "results.jsonl") + load(run_dir / "errors.jsonl")
    final = json.loads((run_dir / "manifest_final.json").read_text()) if (run_dir / "manifest_final.json").exists() else {}
    models = list(manifest.get("arm_configs") or {}) or sorted({r["arm"] for r in rows})
    tasks = sorted(manifest.get("tasks") or {}) or sorted({r["task"] for r in rows})
    stats = {m: model_stats([r for r in rows if r.get("arm") == m]) for m in models}
    grid = {t: {m: stats[m]["per_task"].get(t) for m in models} for t in tasks}
    disagreed = [t for t in tasks if len({c["solved"] / c["attempts"] for c in grid[t].values() if c}) > 1]
    expected = len(models) * len(tasks) * (manifest.get("attempts") or 0)
    scored = sum(s["attempts"] for s in stats.values())
    k = len(models)
    ns = [s["attempts"] for s in stats.values() if s["attempts"]]
    luck = None
    if k >= 2 and ns:
        n, pairs = min(ns), k * (k - 1) // 2
        luck = {"attempts_per_model": n, "pairs": pairs, "gap_points": round(gap_threshold(n, n, pairs), 1)}
    return {"run": run_dir.name, "date": (manifest.get("started_at") or "")[:10], "tasks_root": manifest.get("tasks_root"),
            "tasks": tasks, "models": models, "attempts_per_task": manifest.get("attempts"), "stats": stats,
            "expected_attempts": expected, "scored_attempts": scored, "finished": bool(final),
            "grid": grid, "disagreed": disagreed, "luck": luck, "reconciled": final.get("reconciled_with_key_usage"),
            "key_leak_check": final.get("key_leak_check"), "stopped": final.get("stopped")}


def money(x) -> str:
    return f"${x:.4f}" if x < 1 else f"${x:.2f}"


def duration(s) -> str:
    if s is None:
        return "-"
    return f"{s:.0f} s" if s < 90 else f"{s / 60:.1f} min"


def compact(n) -> str:
    return f"{n / 1e6:.2f}M" if n >= 1e6 else f"{n / 1e3:.1f}k" if n >= 1e3 else str(n)


def own_tool(model: str) -> bool:
    from . import estimate
    return estimate.split_arm(model)[0] != "openrouter"


def cost_cells(s: dict, model: str = "claude-code.") -> tuple:
    if not s["attempts"]:
        return "-", "-"
    if s["spend_usd"] is not None:
        return money(s["spend_usd"]), (money(s["usd_per_solve"]) if s["usd_per_solve"] is not None else "no solves")
    est = s.get("estimate_usd")
    if est is not None:
        if est == 0:
            return "free", ("free" if s["solved"] else "no solves")
        return f"~{money(est)} est.", (f"~{money(est / s['solved'])} est." if s["solved"] else "no solves")
    return ("subscription" if own_tool(model) else "unknown"), "-"


def table(header, rows) -> list:
    widths = [max(len(str(x)) for x in col) for col in zip(header, *rows)]
    fmt = lambda r: "  " + "   ".join(str(x).ljust(w) for x, w in zip(r, widths)).rstrip()
    return [fmt(header)] + [fmt(r) for r in rows]


def cell(c) -> str:
    if not c:
        return "not run"
    if c["attempts"] == 1:
        return "solved" if c["solved"] else "failed"
    return f"{c['solved']} of {c['attempts']}"


def render(r: dict, notes: list | None = None) -> str:
    t, a = len(r["tasks"]), r["attempts_per_task"]
    lines = [f"Results for run {r['run']} ({r['date']})",
             f"{t} task{'s' * (t != 1)}, {a} attempt{'s' * (a != 1)} per task, {len(r['models'])} model{'s' * (len(r['models']) != 1)}"]
    if r.get("scored_attempts", 0) < r.get("expected_attempts", 0):
        lines.append(f"INCOMPLETE: {r['scored_attempts']} of {r['expected_attempts']} attempts have a result, so the models "
                     "can't be compared evenly." + ("" if r.get("finished") else f" To continue the run: model-fit run --plan <plan file> --run-id {r['run']} --resume"))
    lines.append("")
    main = []
    for m in r["models"]:
        s = r["stats"][m]
        cost, per = cost_cells(s, m)
        main.append([m, f"{s['solved']} of {s['attempts']}" if s["attempts"] else "none scored", cost, per,
                     duration(s["median_seconds"]), s["calls"]])
    lines += table(["model", "solved", "cost", "per solve", "median time", "calls"], main)
    tok = [[m, *(compact(r["stats"][m]["tokens"][k]) for k in TOKEN_KEYS)] for m in r["models"]]
    lines += ["", "Tokens"] + table(["model", "input", "cached", "output", "reasoning"], tok)
    lines += ["", "Per task"] + table(["task", *r["models"]], [[task, *(cell(r["grid"][task][m]) for m in r["models"])] for task in r["tasks"]])
    if r["luck"]:
        L = r["luck"]
        who = f" between any 2 of the {len(r['models'])} models" if L["pairs"] > 1 else ""
        n = L["attempts_per_model"]
        if L["gap_points"] >= 100:
            lines += ["", f"With {n} attempt{'s' * (n != 1)} per model, any gap in solve rate{who} could be luck."]
        else:
            lines += ["", f"With {n} attempts per model, a gap under {L['gap_points']:.0f} points in solve rate{who} could be luck."]
    extra = []
    for m in r["models"]:
        s = r["stats"][m]
        if s["unscored"]:
            extra.append(f"{m}: {s['unscored']} attempt{'s' * (s['unscored'] != 1)} failed to run and {'were' if s['unscored'] != 1 else 'was'} not scored (see errors.jsonl).")
        if s["flagged_attempts"]:
            f = s["flagged_attempts"]
            extra.append(f"{m}: {f} attempt{'s' * (f != 1)} {'carry' if f != 1 else 'carries'} review flags (see the review page).")
        harness = m.split(".", 1)[0] if "." in m.split("@")[0] else ""
        if harness == "opencode":
            extra.append(f"{m}: less isolated. OpenCode's shell has no OS sandbox: command rules block plain reads outside "
                         "the workspace and downloads, and anything else that ran is flagged.")
        elif harness == "agy":
            extra.append(f"{m}: less isolated. Antigravity's web search can't be turned off and your own Antigravity rules "
                         "and skills still load; attempts that search the web are flagged.")
        if s["spend_usd"] is None and s["attempts"] and not own_tool(m):
            extra.append(f"{m}: the cost is unknown (at least one model call came back without a price).")
        elif s["spend_usd"] is None and s.get("estimate_usd") is not None:
            if harness == "opencode" and s["estimate_usd"]:
                extra.append(f"{m}: the cost is what OpenCode reported; how you pay for it depends on your OpenCode account.")
            elif s["estimate_usd"]:
                extra.append(f"{m}: the cost is an estimate at the vendor's API list price; your subscription bills differently.")
            if s.get("attempts_without_estimate"):
                k = s["attempts_without_estimate"]
                extra.append(f"{m}: the cost leaves out {k} of {s['attempts']} attempts ({s['estimate_missing']}).")
        elif s["spend_usd"] is None and s.get("estimate_missing"):
            extra.append(f"{m}: no cost estimate ({s['estimate_missing']}).")
    if r.get("stopped"):
        extra.append("The run stopped early: see stops.jsonl.")
    if r.get("reconciled") is True:
        extra.append("OpenRouter spend matched the change in your key's usage.")
    elif r.get("reconciled") is False:
        extra.append("OpenRouter spend did NOT match your key's usage: check manifest_final.json.")
    if extra:
        lines += [""] + extra
    if notes:
        lines += [""] + notes
    return "\n".join(lines)


def fingerprint(pins, task_set_hash):
    blob = json.dumps({"pins": pins, "tasks": task_set_hash}, sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def stale(saved: dict, pins, task_set_hash):
    """Saved results are stale when any model's id, effort, harness, harness version, or access route changed, or
    the task set changed. Returns the reasons (empty when they still hold)."""
    why = []
    if saved["task_set_hash"] != task_set_hash:
        why.append("the task set changed")
    for arm, p in saved["pins"].items():
        cur = pins.get(arm)
        if cur is None:
            why.append(f"{arm} is no longer configured")
            continue
        for k in ("model", "effort", "harness", "harness_version", "access"):
            if p.get(k) != cur.get(k):
                why.append(f"{arm}: {k} changed from {p.get(k)} to {cur.get(k)}")
    return why
