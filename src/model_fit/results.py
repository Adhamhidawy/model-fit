"""Results for one run: the numbers for each model and each task, and nothing that decides for you.

The short view is one table (attempts solved, cost, cost per solve, median time) and the few lines that change how to
read it; --details adds exact names, tokens, calls, every task, and review flags.

One neutral line says whether the gaps in solve rate are bigger than chance. The bar is about 1.4
times the larger single-rate noise (1/sqrt(n) for n attempts), widened (Bonferroni) for the number of model pairs.
It says how sure the numbers can be; it never says which model to use.

Everything is computed from the run's raw rows, so any run, old or new, can be shown the same way.
"""
import hashlib
import json
import math
import re
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from .report import _secs, load

FLAG_WORDS = {"suspicious_commands": "a command named hidden files or git history", "network_commands": "a command went to the network",
              "extra_tools": "a tool that was not allowed", "outside_paths": "a command named a path outside the task",
              "config_changed": "a config file was changed", "network_blocked": "a network call was blocked",
              "sandbox_denials": "the sandbox refused something"}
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


def model_stats(rows: list, prices: dict | None = None) -> dict:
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
    raised = Counter(k for r in scored for k in {k for f in r.get("flags", []) for k in f if k in FLAG_WORDS})
    est, missing, est_missing, basis = None, None, 0, None
    if not measured and scored:
        from . import estimate
        e = [estimate.estimate(r, prices) for r in scored] if estimate.split_arm(scored[0]["arm"])[0] != "openrouter" else []
        basis = next((x["basis"] for x in e if x["usd"]), None)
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
            "estimate_basis": basis, "changed_tests": sum(bool(r.get("tests_edited")) for r in scored),
            "unscored": sum(1 for r in rows if not r.get("scored", True)), "flags": {k: raised[k] for k in FLAG_WORDS if raised[k]},
            "per_task": {t: {"solved": sum(v), "attempts": len(v)} for t, v in per_task.items()}}


def why_not(row: dict) -> str:
    """One sentence on why an attempt has no result."""
    for f in row.get("flags", []):
        for k, v in f.items():
            if k == "workspace_setup_failed":
                return f"{row['task']}'s dependencies couldn't be installed on this Mac."
            if k == "provider_error":
                return f"The provider answered: {v['message']}"
            if k == "cli_error":
                return f"The tool stopped with an error: {' '.join(str(v).split())[:160]}"
    return "The grader failed." if row.get("class") == "grader_error" else "The attempt never started properly (see errors.jsonl in the run folder)."


def build(run_dir: Path) -> dict:
    run_dir = Path(run_dir)
    manifest = json.loads((run_dir / "manifest.json").read_text())
    rows = load(run_dir / "results.jsonl") + load(run_dir / "errors.jsonl")
    final = json.loads((run_dir / "manifest_final.json").read_text()) if (run_dir / "manifest_final.json").exists() else {}
    models = list(manifest.get("arm_configs") or {}) or sorted({r["arm"] for r in rows})
    tasks = sorted(manifest.get("tasks") or {}) or sorted({r["task"] for r in rows})
    stats = {m: model_stats([r for r in rows if r.get("arm") == m], manifest.get("list_prices")) for m in models}
    have, no_result = {(r["arm"], r["task"], r.get("attempt")) for r in rows if r.get("scored", True)}, {}
    for (m, t_, k_), why in {(r["arm"], r["task"], r.get("attempt")): why_not(r) for r in rows if not r.get("scored", True)}.items():
        if (m, t_, k_) not in have:
            by = no_result.setdefault(why, {})
            by[m] = by.get(m, 0) + 1
    stops = load(run_dir / "stops.jsonl")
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
            "key_leak_check": final.get("key_leak_check"), "stopped": final.get("stopped"),
            "stop_reason": stops[-1].get("reason") if stops and final.get("stopped") else None, "no_result": no_result}


def money(x, exact: bool = False) -> str:
    if x == 0:
        return "$0"
    if exact:
        return f"${x:.4f}" if x < 1 else f"${x:.2f}"
    return "under $0.01" if x < 0.005 else f"${x:.2f}"


def duration(s) -> str:
    if s is None:
        return "-"
    return f"{s:.0f} s" if s < 90 else f"{s / 60:.1f} min"


def compact(n) -> str:
    return f"{n / 1e6:.2f}M" if n >= 1e6 else f"{n / 1e3:.1f}k" if n >= 1e3 else str(n)


def plural(n, word) -> str:
    return f"{n} {word}{'s' * (n != 1)}"


def estimated(s: dict) -> bool:
    return s["spend_usd"] is None and bool(s.get("estimate_usd"))


def cost_cells(s: dict, mark: bool = False, exact: bool = False) -> tuple:
    """(cost, cost per solve). mark: put ~ before an estimate, for a table that also holds real charges."""
    if not s["attempts"]:
        return "-", "-"
    x = s["spend_usd"] if s["spend_usd"] is not None else s.get("estimate_usd")
    if x is None:
        return "unknown", "-"
    if s["spend_usd"] is None and x == 0:
        return "free", ("free" if s["solved"] else "no solves")
    pre = "~" if mark and estimated(s) else ""
    return pre + money(x, exact), (pre + money(x / s["solved"], exact) if s["solved"] else "no solves")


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


def names(r: dict) -> dict:
    from . import registry
    return registry.labels(r["models"])


def task_set(r: dict) -> str:
    root = Path(r.get("tasks_root") or "")
    return f"{root.name} pack" if root.parent.name == "packs" else root.name or r["run"]


def quality_line(r: dict, name: dict) -> str | None:
    """What the solve rates can and can't show, in one or two plain sentences. It never says which model to use."""
    st = {m: s for m, s in r["stats"].items() if s["attempts"]}
    if len(st) < 2 or not r["luck"]:
        return None
    rates = {m: 100 * s["solved"] / s["attempts"] for m, s in st.items()}
    if len(set(rates.values())) == 1:
        if r.get("scored_attempts", 0) < r.get("expected_attempts", 0):
            return None
        x = next(iter(rates.values()))
        what = "Every model solved every task" if x == 100 else "No model solved any task" if x == 0 else "The models solved the same share of attempts"
        return f"{what}, so this run can't tell them apart on quality."
    n, pairs = r["luck"]["attempts_per_model"], r["luck"]["pairs"]
    bar = lambda a, b: gap_threshold(st[a]["attempts"], st[b]["attempts"], pairs)
    both = [(a, b) for i, a in enumerate(st) for b in list(st)[i + 1:] if rates[a] != rates[b]]
    big = [(a, b) for a, b in both if abs(rates[a] - rates[b]) > bar(a, b)]
    if big:
        s = "Bigger than luck would explain: " + "; ".join(f"the gap between {name[a]} and {name[b]}" for a, b in big) + "."
        return s + (" The other gaps could be luck." if len(big) < len(both) else "")
    size = r["luck"]["gap_points"]
    if size >= 95:
        return f"With {plural(n, 'attempt')} per model, any gap here could be luck. More tasks or attempts would show more."
    return f"The gaps here could be luck: with {n} attempts per model, only a gap above {size:.0f} points says much."


def not_run_lines(r: dict, name: dict) -> list:
    """Attempts that never got a result, by reason. Ones that worked on a second try are left out."""
    out = []
    for why, cells in (r.get("no_result") or {}).items():
        n = sum(cells.values())
        out.append(f"Couldn't run and not counted: {plural(n, 'attempt')} ({', '.join(f'{name.get(m, m)} {k}' for m, k in cells.items())}). {why}")
    return out


def render(r: dict, notes: list | None = None, details: bool = False) -> str:
    """The short view: one table and the few lines that change how to read it. details=True adds everything else."""
    name, t, a = names(r), len(r["tasks"]), r["attempts_per_task"]
    st = r["stats"]
    lines = [f"{task_set(r)}: {plural(t, 'task')}, {plural(a, 'attempt')} each"]
    if r.get("scored_attempts", 0) < r.get("expected_attempts", 0):
        lines.append(f"INCOMPLETE: {r['scored_attempts']} of {r['expected_attempts']} attempts have a result, so the models can't be compared evenly.")
        if r.get("stop_reason"):
            lines.append(f"The run stopped early: {r['stop_reason']}.")
        lines.append(f"To continue: model-fit run --plan <plan file> --run-id {r['run']} --resume")
    est = [m for m in r["models"] if estimated(st[m])]
    mark = bool(est) and any(s["spend_usd"] is not None for s in st.values())
    main = []
    for m in r["models"]:
        s = st[m]
        main.append([name[m], f"{s['solved']} of {s['attempts']}" if s["attempts"] else "no result", *cost_cells(s, mark), duration(s["median_seconds"])])
    lines += [""] + table(["model", "solved", "est. cost" if est and not mark else "cost", "per solve", "time"], main) + [""]
    q = quality_line(r, name)
    if q:
        lines.append(q)
    edited = {m: s["changed_tests"] for m, s in st.items() if s.get("changed_tests")}
    if edited:
        lines.append("Changed existing tests: " + ", ".join(f"{name[m]} in {plural(k, 'attempt')}" for m, k in edited.items()) + ". "
                     "The original tests were put back before grading.")
    lines += not_run_lines(r, name)
    if est:
        lines.append(("Costs marked ~ are" if mark else "Costs are") + " estimates at public list prices. Your plans bill differently.")
    for m in r["models"]:
        s = st[m]
        if s["spend_usd"] is None and s["attempts"] and s.get("estimate_usd") is None:
            lines.append(f"{name[m]}: cost unknown ({s.get('estimate_missing') or 'a model call came back without a price'}).")
        elif s["spend_usd"] is None and s.get("attempts_without_estimate"):
            lines.append(f"{name[m]}: the cost leaves out {s['attempts_without_estimate']} of {s['attempts']} attempts ({s['estimate_missing']}).")
    if r.get("reconciled") is False:
        lines.append("OpenRouter spend did NOT match your key's usage: check manifest_final.json in the run folder.")
    differ = [x for x in r["tasks"] if x in r["disagreed"]]
    if differ and not details:
        lines += ["", "Tasks where they differed"] + table(["task", *(name[m] for m in r["models"])],
                                                          [[x, *(cell(r["grid"][x][m]) for m in r["models"])] for x in differ])
    if details:
        lines += detail_lines(r, name)
    if notes:
        lines += [""] + notes
    if not details:
        lines += ["", f"More: model-fit results {r['run']} --details"]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines))


def detail_lines(r: dict, name: dict) -> list:
    st = r["stats"]
    lines = ["", f"Details for {r['run']} ({r['date']})", ""]
    lines += table(["model", "exact name", "cost", "per solve", "calls"],
                   [[name[m], m, *cost_cells(st[m], True, exact=True), st[m]["calls"]] for m in r["models"]])
    lines += ["", "Tokens"] + table(["model", "input", "cached", "output", "reasoning"],
                                    [[name[m], *(compact(st[m]["tokens"][k]) for k in TOKEN_KEYS)] for m in r["models"]])
    lines += ["", "Per task"] + table(["task", *(name[m] for m in r["models"])],
                                      [[x, *(cell(r["grid"][x][m]) for m in r["models"])] for x in r["tasks"]])
    extra = []
    if r["luck"]:
        L = r["luck"]
        extra.append(f"Luck: with {plural(L['attempts_per_model'], 'attempt')} per model and {plural(L['pairs'], 'pair')} of models, a gap in solve rate "
                     + ("of any size could be chance." if L["gap_points"] >= 100 else f"under {L['gap_points']:.0f} points could be chance."))
    for m in r["models"]:
        s = st[m]
        if s.get("estimate_basis") and s["spend_usd"] is None:
            extra.append(f"{name[m]}: priced as {s['estimate_basis']}.")
        if s["flags"]:
            extra.append(f"{name[m]}: review flags: " + ", ".join(f"{FLAG_WORDS[k]} ({v})" for k, v in s["flags"].items()) + ".")
        if s["unscored"]:
            extra.append(f"{name[m]}: {s['unscored']} {'try' if s['unscored'] == 1 else 'tries'} failed to run (see errors.jsonl in the run folder).")
    if any(m.startswith("opencode.") for m in r["models"]):
        extra.append("OpenCode has no sandbox: its rules block plain reads outside the task and downloads, not every way around them.")
    if any(m.startswith("agy.") for m in r["models"]):
        extra.append("Antigravity's web search can't be turned off, and your own Antigravity rules and skills still load.")
    if r.get("reconciled") is True:
        extra.append("OpenRouter spend matched the change in your key's usage.")
    return lines + ([""] + extra if extra else [])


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
