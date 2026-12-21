"""The receipt for one run, recomputed from its raw rows. S1 prints the per-arm numbers; the verdict rules
(keep / switch / not enough to tell / every arm passed, and the ceiling rule) arrive in S4."""
import json
import statistics
from collections import Counter, defaultdict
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


def summarize(run_dir: Path):
    rows, errors = load(run_dir / "results.jsonl"), load(run_dir / "errors.jsonl")
    final = json.loads((run_dir / "manifest_final.json").read_text()) if (run_dir / "manifest_final.json").exists() else {}
    by = defaultdict(list)
    for r in rows:
        by[r["arm"]].append(r)
    arms = {}
    for arm, rs in sorted(by.items()):
        solved = sum(r["solved"] for r in rs)
        per_task = defaultdict(list)
        for r in rs:
            per_task[r["task"]].append(r["solved"])
        unknown = any(any("cost_unknown" in f for f in r.get("flags", [])) for r in rs)
        spend = sum(r.get("cost_reported", r.get("cost_billed")) or 0 for r in rs)
        secs = [s for s in map(_secs, rs) if s is not None]
        arms[arm] = {
            "attempts": len(rs), "solved": solved, "solved_pct": round(100 * solved / len(rs), 1),
            "tasks": len(per_task), "solved_every_attempt": sum(all(v) for v in per_task.values()),
            "spend_usd": None if unknown else round(spend, 6),
            "usd_per_solved": None if unknown or not solved else round(spend / solved, 6),
            "median_agent_seconds": round(statistics.median(secs), 1) if secs else None,
            "non_solves": dict(Counter(r["class"] for r in rs if not r["solved"])),
        }
    return {"run": run_dir.name, "arms": arms, "unscored_errors": len(errors),
            "reconciled": final.get("reconciled_with_key_usage"), "key_leak_check": final.get("key_leak_check"),
            "stopped": final.get("stopped"), "not_run": len(final.get("not_run", [])) if final else None}


def render(s) -> str:
    lines = [f"Run {s['run']}", ""]
    lines.append(f"{'arm':28} {'solved':>10} {'every attempt':>14} {'$ per solved':>13} {'median time':>12}  non-solves")
    for arm, a in s["arms"].items():
        cost = "unknown" if a["usd_per_solved"] is None and a["spend_usd"] is None else (
            f"${a['usd_per_solved']:.4f}" if a["usd_per_solved"] is not None else "unsolved")
        t = f"{a['median_agent_seconds']:.0f} s" if a["median_agent_seconds"] is not None else "-"
        ns = ", ".join(f"{v} {k}" for k, v in a["non_solves"].items()) or "none"
        lines.append(f"{arm:28} {a['solved']:>3}/{a['attempts']:<3} ({a['solved_pct']:>5.1f}%) "
                     f"{a['solved_every_attempt']:>5}/{a['tasks']:<8} {cost:>13} {t:>12}  {ns}")
    lines += ["", f"Unscored (infrastructure or grader errors, rerun once): {s['unscored_errors']}",
              "Spend reconciled with OpenRouter: " + ("not applicable (subscription arms only)" if s["reconciled"] is None else str(s["reconciled"])),
              str(s["key_leak_check"])]
    if s.get("stopped"):
        lines.append(f"The run STOPPED early; {s['not_run']} episode(s) did not run. See stops.jsonl.")
    return "\n".join(lines)
