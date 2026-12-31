"""The plan-driven path: init (a sealed run plan), price (smoke and projection against the cap), and a run that ends
in the results. Used by the CLI's init, price, and run --plan commands and by the chat."""
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from . import decision, paths, plan, registry, report, results, runner
from .classify import MINI_VERSION
from .review import GATED, content_hash


def task_ok(task: Path) -> str | None:
    """Why a task may not be used yet, or None. Mined tasks need an approved instruction and an admitted gate."""
    toml = (task / "task.toml").read_text() if (task / "task.toml").exists() else ""
    if not toml:
        return "no task.toml"
    if re.search(r'^instruction_status\s*=\s*"pending"', toml, re.M):
        return "its instruction is still pending approval"
    if "model-fit commit replay" in toml:
        g = task / "gate.json"
        rec = json.loads(g.read_text()) if g.exists() else {}
        if not rec.get("admitted"):
            return "it has not passed the gate (model-fit gate)"
        if rec.get("content") and rec["content"] != content_hash(task, GATED):
            return "its tests or code changed after it passed the gate (run model-fit gate again)"
    return None


def init(out: Path, models: list[str], tasks_root: Path, tasks: list[str], cap_usd=None, attempts=3) -> dict:
    paid = [arm for arm in models if registry.resolve(arm)["kind"] == "openrouter"]  # refuses unlisted efforts and aliases
    if paid and cap_usd is None:
        raise SystemExit(f"give --cap, a hard dollar cap for the whole run: {', '.join(paid)} is billed to your OpenRouter key")
    if not paid:
        cap_usd = None  # nothing is billed per call, so a cap would stop nothing
    tasks_root = Path(tasks_root).resolve()
    bad = {t: why for t in tasks for why in [task_ok(tasks_root / t)] if why}
    if bad:
        raise SystemExit("not usable yet: " + "; ".join(f"{t}: {w}" for t, w in bad.items()))
    return decision.write(out, models, tasks, cap_usd=cap_usd, tasks_root=str(tasks_root), attempts=attempts,
                          task_hashes={t: content_hash(tasks_root / t) for t in tasks})


def check_tasks(d: dict):
    """Refuse a plan whose tasks were edited after it was sealed."""
    root, sealed = Path(d["tasks_root"]), d.get("task_hashes") or {}
    changed = [t for t, h in sealed.items() if not (root / t).is_dir() or content_hash(root / t) != h]
    if changed:
        raise SystemExit(f"changed or gone since this plan was written: {', '.join(changed)}. Check the task, then write a new plan (model-fit init).")


def _decision_hash(path: Path) -> str:
    return json.loads(Path(path).read_text())["sealed"]["sha256"]


def price(decision_path: Path, smoke_task: str | None = None, log=print) -> dict:
    d = decision.read(decision_path)
    check_tasks(d)
    arms = list(d["models"])
    paid = [a for a in arms if registry.resolve(a)["kind"] == "openrouter"]
    if not paid:
        log("Nothing to price: every model runs on your own plans.\n" + "\n".join(own_plan_lines(d)))
        return {"decision_sha256": _decision_hash(decision_path), "projection": None}
    task = smoke_task or d["tasks"][0]
    costs = {a: None for a in arms if a not in paid}
    already = priced_so_far(decision_path)
    if paid:
        left = round(d["cap_usd"] - already, 6)
        if left <= 0:
            raise SystemExit(f"pricing this plan already cost ${already:.2f}, its whole ${d['cap_usd']:.2f} cap: write a new plan with a higher cap")
        run_id = "price-" + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        out = paths.runs_dir() / run_id
        lim = smoke_limit(left, len(paid))
        # Each smoke attempt is stopped at `lim`, so that is what the runner reserves for it: a flat $0.50 used to
        # block the rerun of a failed smoke attempt under a 50-cent cap.
        runner.main(["price", "--run-id", run_id, "--out", str(out), "--arms", ",".join(paid), "--tasks", task,
                     "--tasks-root", d["tasks_root"], "--attempts", "1", "--cap", str(left),
                     "--high-end", ",".join(f"{a}={lim}" for a in paid), "--concurrency", "2",
                     "--attempt-cost-limit", str(lim)])
        rows = report.load(out / "results.jsonl")
        # What pricing cost comes off the plan's cap, also when pricing fails and is tried again.
        already = round(already + sum(r.get("cost_billed") or 0 for r in rows + report.load(out / "errors.jsonl")), 6)
        spent_path(decision_path).write_text(json.dumps({"decision_sha256": _decision_hash(decision_path), "spent_usd": already}) + "\n")
        costs.update(plan.smoke_costs_from_rows(rows))
        missing = [a for a in paid if a not in costs]
        if missing:
            raise SystemExit(f"the smoke run produced no scored row for {', '.join(missing)}"
                             + "".join(f"\n  {why}" for why in failure_reasons(out, missing)) + f"\nsee {out}")
    proj = plan.project(costs, n_tasks=len(d["tasks"]), attempts=d["attempts"])
    rec = {"decision_sha256": _decision_hash(decision_path), "smoke_task": task, "smoke_cost": costs, "projection": proj,
           "spent_usd": already, "high_end": plan.high_end(costs), "priced_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    log("\n".join([plan.describe(proj), *own_plan_lines(d)]))
    if already:
        log(f"  pricing itself cost {results.money(already)}, which leaves ${max(d['cap_usd'] - already, 0):.2f} of the ${d['cap_usd']:.2f} cap")
    plan.check_cap(proj, d["cap_usd"], already)
    Path(decision_path).with_suffix(".price.json").write_text(json.dumps(rec, indent=2) + "\n")
    return rec


def spent_path(plan_path: Path) -> Path:
    return Path(plan_path).with_suffix(".spent.json")


def priced_so_far(plan_path: Path) -> float:
    """Dollars already spent on pricing this exact plan."""
    try:
        d = json.loads(spent_path(plan_path).read_text())
    except (OSError, ValueError):
        return 0.0
    return d.get("spent_usd", 0.0) if d.get("decision_sha256") == _decision_hash(plan_path) else 0.0


def own_plan_lines(d: dict) -> list:
    """What a run will use of the person's own plans, and which tools run without a sandbox."""
    n, out = len(d["tasks"]) * d["attempts"], []
    arms = {a: registry.resolve(a) for a in d["models"]}
    for tool, name in registry.TOOL_NAMES.items():
        mine = [a for a, s in arms.items() if s.get("harness") == tool]
        if mine:
            out.append(f"  {name}: {results.plural(n * len(mine), 'attempt')} on your plan ({', '.join(registry.label(a).rsplit(' (', 1)[0] for a in mine)})")
    if any(s.get("harness") == "opencode" for s in arms.values()):
        out.append("  Note: OpenCode has no sandbox. Rules block plain reads outside the task and downloads, but not every way around them.")
    if any(s.get("harness") == "agy" for s in arms.values()):
        out.append("  Note: Antigravity's web search can't be turned off, and your own Antigravity rules and skills still load.")
    return out


def smoke_limit(cap_usd: float, n_paid: int = 1) -> float:
    """Where a smoke attempt is stopped: half the cap, between $0.25 and $5, and never more than each paid model's share
    of the cap, so every model's smoke attempt can start."""
    return round(min(5.0, max(0.25, cap_usd / 2), cap_usd / max(n_paid, 1)), 4)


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


def attempt_limit(high_end: dict, cap_usd: float | None = None, projected: float = 0.0) -> float:
    """The per-attempt stop for a priced run, the same for every attempt: twice the priced worst case of its costliest
    arm, between $0.25 and $5. The runner reserves this much before it starts a paid attempt, so under a small cap it
    shrinks to the room the expected spend (half the projection, which carries a 2x margin) leaves, but never below the
    priced worst case itself."""
    worst = max([v for v in high_end.values() if v] or [0.5])
    limit = min(5.0, max(0.25, 2 * worst))
    if cap_usd is not None:
        limit = min(limit, max(worst, cap_usd - projected / plan.MARGIN), cap_usd)
    return round(limit, 4)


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


def run(plan_path: Path, run_id: str | None = None, concurrency: int = 2, log=print, resume: bool = False) -> dict:
    d = decision.read(plan_path)
    check_tasks(d)
    arms = list(d["models"])
    pr_path = Path(plan_path).with_suffix(".price.json")
    if all(registry.resolve(a)["kind"] == "host" for a in arms):  # nothing is billed per call: no price, no cap
        pr, cap, limit = {"high_end": {}}, 0.0, runner.DEFAULT_ATTEMPT_COST_LIMIT
    else:
        if not pr_path.exists():
            raise SystemExit("price the run first (model-fit price): the projection must be inside the cap")
        pr = json.loads(pr_path.read_text())
        if pr["decision_sha256"] != _decision_hash(plan_path):
            raise SystemExit("the price was made for a different plan file: price again")
        cap = round(d["cap_usd"] - priced_so_far(plan_path), 6)
        limit = attempt_limit(pr["high_end"], cap, pr["projection"]["total"])
    run_id = run_id or datetime.now(timezone.utc).strftime("run-%Y%m%d-%H%M%S")
    out = paths.runs_dir() / run_id
    if resume and not (out / "manifest.json").exists():
        raise SystemExit(f"nothing to resume: no run at {out}")
    argv = (["run", "--run-id", run_id, "--out", str(out), "--arms", ",".join(arms), "--tasks", ",".join(d["tasks"]),
                 "--tasks-root", d["tasks_root"], "--attempts", str(d["attempts"]), "--cap", str(cap), "--priced", str(priced_so_far(plan_path)),
                 "--high-end", ",".join(f"{a}={pr['high_end'].get(a, 0.5)}" for a in arms),
                 "--attempt-cost-limit", str(limit),
                 "--concurrency", str(concurrency)] + (["--resume"] if resume else []))
    try:
        runner.main(argv)
    except KeyboardInterrupt:
        raise SystemExit(f"\nStopped. Finished attempts are saved in {out}. Continue without running them again:\n"
                         f"  model-fit run --plan {plan_path} --run-id {run_id} --resume")
    manifest = json.loads((out / "manifest.json").read_text())
    task_hash = hashlib.sha256(json.dumps(manifest["tasks"], sort_keys=True).encode()).hexdigest()[:16]
    r = results.build(out)
    pins = pins_for(arms, manifest)
    r.update({"plan": d, "plan_sha256": _decision_hash(plan_path), "pins": pins, "task_set_hash": task_hash,
              "fingerprint": results.fingerprint(pins, task_hash)})
    (out / "results.json").write_text(json.dumps(r, indent=2) + "\n")
    from . import review
    log(results.render(r, review.lines(r, details=False)))
    return r
