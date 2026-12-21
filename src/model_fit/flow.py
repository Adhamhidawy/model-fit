"""The decision-driven path: init (a sealed decision file), price (smoke and projection against the cap), and a run
that ends in the receipt. Used by the CLI's init, price, and run --decision commands and by the setup wizard."""
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from . import decision, paths, plan, receipt, registry, report, runner
from .classify import MINI_VERSION


def task_ok(task: Path) -> str | None:
    """Why a task may not be used yet, or None. Mined tasks need an approved instruction and an admitted gate."""
    toml = (task / "task.toml").read_text() if (task / "task.toml").exists() else ""
    if not toml:
        return "no task.toml"
    if re.search(r'^instruction_status\s*=\s*"pending"', toml, re.M):
        return "its instruction is still pending approval"
    if "model-fit commit replay" in toml:
        g = task / "gate.json"
        if not g.exists() or not json.loads(g.read_text()).get("admitted"):
            return "it has not passed the gate (model-fit gate)"
    return None


def init(out: Path, incumbent: str, challengers: list[str], tasks_root: Path, tasks: list[str], must_pass=None, bar=None,
         min_gain=0, cap_usd=5.0, attempts=3) -> dict:
    for arm in [incumbent, *challengers]:
        registry.resolve(arm)  # refusals: unlisted effort, aliases, unknown models
    tasks_root = Path(tasks_root).resolve()
    bad = {t: why for t in tasks for why in [task_ok(tasks_root / t)] if why}
    if bad:
        raise SystemExit("not usable yet: " + "; ".join(f"{t}: {w}" for t, w in bad.items()))
    return decision.write(out, incumbent, challengers, tasks, must_pass=must_pass, bar=bar, min_gain=min_gain,
                          cap_usd=cap_usd, tasks_root=str(tasks_root), attempts=attempts)


def _decision_hash(path: Path) -> str:
    return json.loads(Path(path).read_text())["sealed"]["sha256"]


def price(decision_path: Path, smoke_task: str | None = None, log=print) -> dict:
    d = decision.read(decision_path)
    arms = [d["incumbent"], *d["challengers"]]
    paid = [a for a in arms if registry.resolve(a)["kind"] == "openrouter"]
    task = smoke_task or d["tasks"][0]
    costs = {a: None for a in arms if a not in paid}
    if paid:
        run_id = "price-" + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        out = paths.runs_dir() / run_id
        lim = smoke_limit(d["cap_usd"])
        # Each smoke attempt is stopped at `lim`, so that is what the runner reserves for it: a flat $0.50 used to
        # block the rerun of a failed smoke attempt under a 50-cent cap.
        runner.main(["price", "--run-id", run_id, "--out", str(out), "--arms", ",".join(paid), "--tasks", task,
                     "--tasks-root", d["tasks_root"], "--attempts", "1", "--cap", str(d["cap_usd"]),
                     "--high-end", ",".join(f"{a}={lim}" for a in paid), "--concurrency", "2",
                     "--attempt-cost-limit", str(lim)])
        rows = report.load(out / "results.jsonl")
        costs.update(plan.smoke_costs_from_rows(rows))
        missing = [a for a in paid if a not in costs]
        if missing:
            raise SystemExit(f"the smoke run produced no scored row for {', '.join(missing)}"
                             + "".join(f"\n  {why}" for why in failure_reasons(out, missing)) + f"\nsee {out}")
    proj = plan.project(costs, n_tasks=len(d["tasks"]), attempts=d["attempts"])
    rec = {"decision_sha256": _decision_hash(decision_path), "smoke_task": task, "smoke_cost": costs, "projection": proj,
           "high_end": plan.high_end(costs), "priced_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    log(plan.describe(proj))
    plan.check_cap(proj, d["cap_usd"])
    Path(decision_path).with_suffix(".price.json").write_text(json.dumps(rec, indent=2) + "\n")
    return rec


def smoke_limit(cap_usd: float) -> float:
    """Where a smoke attempt is stopped: half the cap, between $0.25 and $5."""
    return round(min(5.0, max(0.25, cap_usd / 2)), 4)


def failure_reasons(run_dir: Path, arms: list) -> list:
    """One line per arm whose attempts all failed to run, with the provider's own words when the log has them."""
    out = []
    for a in arms:
        errs = [r for r in report.load(Path(run_dir) / "errors.jsonl") if r.get("arm") == a]
        perr = [f["provider_error"] for r in errs for f in r.get("flags", []) if "provider_error" in f]
        if perr:
            out.append(f"{a}: the provider answered HTTP {perr[-1]['http']}: {perr[-1]['message']}")
        elif errs:
            out.append(f"{a}: {errs[-1].get('class')} ({errs[-1].get('harbor_exception') or 'no exception recorded'})")
    return out


def attempt_limit(high_end: dict) -> float:
    """The per-attempt stop for a priced run: twice the priced worst case of its costliest arm, between $0.25 and $5.
    The runner reserves this much for every running episode, so a small cap no longer forces one episode at a time."""
    worst = max([v for v in high_end.values() if v] or [0.5])
    return round(min(5.0, max(0.25, 2 * worst)), 4)


def pins_for(arms, manifest) -> dict:
    out = {}
    for a in arms:
        s = registry.resolve(a)
        if s["kind"] == "host":
            out[a] = {"model": s["model"], "effort": s["effort"], "harness": s["harness"],
                      "harness_version": (manifest.get("host_clis") or {}).get(s["harness"]), "access": "native-login"}
        else:
            out[a] = {"model": s["id"], "effort": s["effort"], "harness": "mini-swe-agent", "harness_version": MINI_VERSION,
                      "access": f"openrouter:{s['provider'] or 'any'}"}
    return out


def run(decision_path: Path, run_id: str | None = None, concurrency: int = 2, log=print) -> dict:
    d = decision.read(decision_path)
    pr_path = Path(decision_path).with_suffix(".price.json")
    if not pr_path.exists():
        raise SystemExit("price the run first (model-fit price): the projection must be inside the cap")
    pr = json.loads(pr_path.read_text())
    if pr["decision_sha256"] != _decision_hash(decision_path):
        raise SystemExit("the price was made for a different decision file: price again")
    arms = [d["incumbent"], *d["challengers"]]
    run_id = run_id or datetime.now(timezone.utc).strftime("run-%Y%m%d-%H%M%S")
    out = paths.runs_dir() / run_id
    final = runner.main(["run", "--run-id", run_id, "--out", str(out), "--arms", ",".join(arms), "--tasks", ",".join(d["tasks"]),
                         "--tasks-root", d["tasks_root"], "--attempts", str(d["attempts"]), "--cap", str(d["cap_usd"]),
                         "--high-end", ",".join(f"{a}={pr['high_end'].get(a, 0.5)}" for a in arms),
                         "--attempt-cost-limit", str(attempt_limit(pr["high_end"])), "--concurrency", str(concurrency)])
    manifest = json.loads((out / "manifest.json").read_text())
    rows = report.load(out / "results.jsonl") + report.load(out / "errors.jsonl")
    task_hash = hashlib.sha256(json.dumps(manifest["tasks"], sort_keys=True).encode()).hexdigest()[:16]
    r = receipt.build(rows, d, pins_for(arms, manifest), task_hash, datetime.now(timezone.utc).date().isoformat())
    r["run"] = run_id
    r["reconciled"] = final.get("reconciled_with_key_usage")
    (out / "receipt.json").write_text(json.dumps(r, indent=2) + "\n")
    from . import review
    log("\n".join([render(r), "", *review.receipt_lines(r)]))
    return r


def render(r: dict) -> str:
    lines = [f"Receipt for run {r['run']} ({r['date']})", ""]
    for a, s in r["arms"].items():
        if not s["attempts"]:
            lines.append(f"  {a:34} no scored attempts ({s['unscored']} failed to run; see errors.jsonl)")
            continue
        cost = f"${s['usd_per_success']:.4f} per success" if s["usd_per_success"] is not None else (
            "unsolved" if s["spend_usd"] is not None else "cost unknown (subscription)")
        lines.append(f"  {a:34} solved {s['solved']}/{s['attempts']} ({s['rate']:.1f}%)  {cost}"
                     + (f"  [{s['unscored']} unscored]" if s["unscored"] else ""))
    for ch, c in r["comparisons"].items():
        lines += ["", f"{ch} vs {r['decision']['incumbent']}: {c['sentence']}"]
        lines += [f"  - {why}" for why in c["reasons"]]
        regress = [t for t, v in c["cells"].items() if v == "regression"]
        if regress:
            lines.append(f"  regressions: {', '.join(regress)}")
    return "\n".join(lines)
