"""model-fit command line. Results go to stdout, progress to stderr; failure exits non-zero."""
import argparse
import getpass
import json
import platform
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import __version__, keys, openrouter, paths, report, runner
from . import gate as gate_mod
from . import repotask
from . import seal as seal_mod

HARBOR_PIN = runner.HARBOR_VERSION


def _out(cmd):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        return r.returncode, r.stdout.strip()
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None, ""


def cmd_auth(a):
    if a.delete:
        print("removed the key from the keychain" if keys.delete() else "no key was stored")
        return 0
    key = getpass.getpass("OpenRouter API key (input hidden): ")
    keys.store(key)
    info = openrouter.key_info(key)
    if info is None:
        print("Stored in the macOS keychain, but OpenRouter did not accept the key. Check it and run `model-fit auth` again.")
        return 1
    rem = info.get("limit_remaining")
    print("Stored in the macOS keychain (service model-fit). OpenRouter accepted the key"
          + (f"; credit limit remaining ${rem:.2f}." if isinstance(rem, (int, float)) else "; no credit limit is set on it."))
    if not isinstance(rem, (int, float)):
        print("Tip: a key with a credit limit caps what any run can spend.")
    return 0


def cmd_doctor(a):
    checks = []

    def add(status, what, fix=""):
        checks.append((status, what, fix))

    py = platform.python_version()
    add("OK" if sys.version_info >= (3, 12) else "FAIL", f"Python {py}", "" if sys.version_info >= (3, 12) else "needs 3.12 or newer")
    add("OK" if platform.system() == "Darwin" else "WARN", f"{platform.system()} {platform.machine()}",
        "" if platform.system() == "Darwin" else "model-fit v1 is tested on macOS only")
    code, ver = _out(["docker", "info", "--format", "{{.ServerVersion}}"])
    if code is None:
        add("FAIL", "Docker is not installed", "install Docker Desktop: https://docs.docker.com/desktop/setup/install/mac-install/")
    elif code != 0:
        add("FAIL", "Docker is installed but not running", "start Docker Desktop, then run `model-fit doctor` again")
    else:
        _, mem = _out(["docker", "info", "--format", "{{.MemTotal}}"])
        gib = int(mem) / 2**30 if mem.isdigit() else 0
        add("OK" if gib >= 8 else "WARN", f"Docker {ver} running, {gib:.1f} GiB memory",
            "" if gib >= 8 else "repo tasks need about 8 GiB; raise it in Docker Desktop > Settings > Resources")
    code, hv = _out(["harbor", "--version"])
    if code is None:
        add("FAIL", "Harbor is not installed", f"uv tool install harbor=={HARBOR_PIN}")
    else:
        add("OK" if HARBOR_PIN in hv else "FAIL", f"Harbor {hv}", "" if HARBOR_PIN in hv else f"uv tool install harbor=={HARBOR_PIN} --force")
    add("OK" if shutil.which("uv") else "WARN", "uv " + ("found" if shutil.which("uv") else "not found"),
        "" if shutil.which("uv") else "install uv: https://docs.astral.sh/uv/")
    add("OK", f"mini-swe-agent {runner.MINI_VERSION} (installed by Harbor inside each task container)")
    key, src = keys.get_key()
    if not key:
        add("FAIL", "No OpenRouter key", "run `model-fit auth`")
    else:
        info = openrouter.key_info(key)
        if info is None:
            add("FAIL", f"OpenRouter key from the {src} was not accepted", "run `model-fit auth` with a valid key")
        else:
            rem = info.get("limit_remaining")
            add("OK", f"OpenRouter key from the {src} accepted"
                + (f"; credit limit remaining ${rem:.2f}" if isinstance(rem, (int, float)) else "; no credit limit set"))
    for status, what, fix in checks:
        print(f"{status:4}  {what}" + (f"\n      fix: {fix}" if fix else ""))
    return 1 if any(s == "FAIL" for s, _, _ in checks) else 0


def cmd_list(a):
    print("Task packs:")
    for pack in sorted(p for p in paths.packs_dir().iterdir() if p.is_dir()):
        tasks = sorted(t.name for t in pack.iterdir() if (t / "task.toml").exists())
        print(f"  {pack.name} ({len(tasks)} tasks): {', '.join(tasks)}")
    print("Arms:")
    for arm in paths.list_arms():
        print(f"  {arm}  ({runner.model_of(arm)})")
    return 0


def _run_dir(run):
    p = Path(run)
    return p if p.is_dir() else paths.runs_dir() / run


def cmd_run(a):
    if a.decision:
        from . import flow
        r = flow.run(Path(a.decision), run_id=a.run_id, concurrency=a.concurrency, log=print)
        return 0 if r.get("reconciled") is not False else 1
    if not a.arms:
        raise SystemExit("give --arms, or --decision with a sealed decision file")
    if a.cap is None:
        raise SystemExit("give --cap (a hard dollar cap for the whole run)")
    tasks_root = Path(a.tasks_dir).resolve() if a.tasks_dir else paths.packs_dir() / a.pack
    if not tasks_root.is_dir():
        raise SystemExit(f"no task folder {tasks_root}")
    all_tasks = sorted(t.name for t in tasks_root.iterdir() if (t / "task.toml").exists())
    tasks = all_tasks if a.tasks == "all" else [t if t in all_tasks else next((x for x in all_tasks if x.startswith(t + "-")), t)
                                                  for t in a.tasks.split(",")]
    arms = a.arms.split(",")
    run_id = a.run_id or datetime.now(timezone.utc).strftime("run-%Y%m%d-%H%M%S")
    out = paths.runs_dir() / run_id
    argv = ["model-fit run", "--run-id", run_id, "--out", str(out), "--arms", ",".join(arms), "--tasks", ",".join(tasks),
            "--tasks-root", str(tasks_root), "--attempts", str(a.attempts), "--cap", str(a.cap),
            "--high-end", ",".join(f"{arm}={a.high_end}" for arm in arms), "--concurrency", str(a.concurrency),
            "--attempt-cost-limit", str(a.attempt_cost_limit), "--seed", str(a.seed)]
    if a.resume:
        argv.append("--resume")
    final = runner.main(argv)
    print(f"Run folder: {out}")
    print(report.render(report.summarize(out)))
    return 0 if final.get("reconciled_with_key_usage") is not False and not final.get("stopped") else 1


def cmd_report(a):
    d = _run_dir(a.run)
    if not (d / "manifest.json").exists():
        raise SystemExit(f"no run at {d}")
    if a.receipt:
        from . import flow
        if not (d / "receipt.json").exists():
            raise SystemExit(f"{d.name} has no receipt (it was not run from a decision file)")
        from . import review
        r = json.loads((d / "receipt.json").read_text())
        print("\n".join([flow.render(r), "", *review.receipt_lines(r)]))
        return 0
    s = report.summarize(d)
    print(json.dumps(s, indent=2) if a.json else report.render(s))
    return 0


def cmd_review(a):
    from . import review
    d = _run_dir(a.run)
    if a.labels:
        res = review.import_labels(d, Path(a.labels))
        for t_, why in res["refused"]:
            print(f"refused {t_}: {why}", file=sys.stderr)
        print(f"Stored {len(res['stored'])} review(s): {', '.join(res['stored']) or 'none'}")
        r = json.loads((d / "receipt.json").read_text())
        print("\n".join(review.receipt_lines(r)))
        return 1 if res["refused"] and not res["stored"] else 0
    out = review.build_page(d, Path(a.out) if a.out else None)
    print(f"Review page: {out}")
    print("Open it in a browser (it needs no network), label each task fair or broken, export the labels, then run:")
    print(f"  model-fit review {d.name} --labels <the exported labels file>")
    if a.open:
        subprocess.run(["open", str(out)], check=False)
    return 0


def _tasks_root(a):
    return Path(a.tasks_dir).resolve() if getattr(a, "tasks_dir", None) else paths.packs_dir() / a.pack


def cmd_init(a):
    from . import flow
    root = _tasks_root(a)
    tasks = sorted(t.name for t in root.iterdir() if (t / "task.toml").exists()) if a.tasks == "all" else a.tasks.split(",")
    flow.init(Path(a.out), a.incumbent, a.challengers.split(","), root, tasks,
              must_pass=a.must_pass.split(",") if a.must_pass else None, bar=a.bar, min_gain=a.gain, cap_usd=a.cap, attempts=a.attempts)
    print(f"Decision file sealed: {a.out}")
    return 0


def cmd_price(a):
    from . import flow
    flow.price(Path(a.decision), smoke_task=a.smoke_task, log=print)
    return 0


def cmd_start(a):
    from . import wizard
    wizard.run_wizard(a.answers, out=a.out)
    return 0


def cmd_text(a):
    """Show the task text a mined task would get (the linked issue verbatim, or a cheap-model draft from the PR and the
    test, never the fix), or approve a text the person accepted or edited."""
    from . import instructions
    task = Path(a.task).resolve()
    if a.approve:
        text = sys.stdin.read() if a.approve == "-" else Path(a.approve).read_text()
        kind = a.kind or "approved by the person"
        instructions.approve(task, text, a.source, kind)
        s = seal_mod.check(task)
        print(f"approved: {task.name}; seal: {'sealed' if s['sealed'] else 'NOT SEALED: ' + '; '.join(s['problems'].values())}")
        return 0 if s["sealed"] else 1
    meta = (task / "task.toml").read_text()
    import re as _re
    src = _re.search(r'^source_repo = "([^"]+)"', meta, _re.M).group(1)
    fix = _re.search(r'^fix_commit = "(\w+)"', meta, _re.M).group(1)
    msg = repotask.git(Path(src), "log", "-1", "--format=%s%n%b", fix)
    l = repotask.links(msg)
    mat = instructions.material(Path(src), task, l["issues"], l["prs"])
    text = mat["text"] if mat["kind"] == "issue" else instructions.draft(mat)["text"]
    (task / "text.proposed.md").write_text(text + "\n")
    print(f"source: {'the linked issue, verbatim' if mat['kind'] == 'issue' else 'a draft from the PR description and the test (never the fix)'}"
          f"{' (' + mat['source'] + ')' if mat.get('source') else ''}")
    print(f"saved for approval: {task / 'text.proposed.md'}\n")
    print(text)
    return 0


def cmd_models(a):
    from . import prices, registry
    t = registry.table()
    print("OpenRouter models (mini-swe-agent in Docker). Arm name: <key>@<effort>")
    for r in t["openrouter"]:
        try:
            pin, pout, _ = prices.per_million(prices.endpoint(r["price_id"], r["provider"]) or {}) if a.prices else (None, None, None)
        except SystemExit:
            pin = pout = None
        price = f"${pin:.2f}/${pout:.2f} per M" if pin is not None else ""
        eff = ", ".join(r["efforts"]) or f"none checked yet (candidates: {', '.join(r.get('candidate_efforts') or [])})"
        print(f"  {r['key']:20} {r['label']:24} {r['tier']:6} {price:22} efforts: {eff}"
              + (f"  [checked {r['checked']}]" if r.get("checked") else ""))
    print("Your own CLIs under your login (delegated). Arm name: claude-code.<model>@<effort> or codex.<model>@<effort>")
    for r in t["host"]:
        print(f"  {r['harness']}.{r['model']:22} efforts: {', '.join(r['efforts'])}" + (f"  [checked {r['checked']}]" if r.get("checked") else ""))
    print("Any other OpenRouter model: or.<id>@default (paste an id or its openrouter.ai page URL).")
    return 0


def cmd_probe_efforts(a):
    from . import probe_efforts
    s = probe_efforts.probe(a.model, efforts=a.efforts.split(",") if a.efforts else None, repeats=a.repeats, cap=a.cap,
                            log=lambda m: print(m, file=sys.stderr))
    print(json.dumps({k: v for k, v in s.items() if k != "reasoning_tokens"}, indent=2))
    return 0 if s["flagged_calls"] == 0 else 1


def cmd_mine(a):
    res = repotask.mine(Path(a.repo).resolve(), limit=a.limit)
    if a.json:
        print(json.dumps(res, indent=2))
        return 0
    print(f"Scanned {res['scanned']} commits in {res['repo']}: {len(res['candidates'])} candidate task(s).")
    for k, v in sorted(res["skipped"].items(), key=lambda kv: -kv[1]):
        print(f"  skipped {v}: {k}")
    for c in res["candidates"]:
        link = " ".join([f"PR #{n}" for n in c["prs"]] + [f"issue #{n}" for n in c["issues"]])
        print(f"  {c['sha'][:10]}  {c['date'][:10]}  {len(c['tests'])} test / {len(c['source'])} source file(s)  {c['subject'][:70]}"
              + (f"  [{link}]" if link else ""))
    return 0


def cmd_build(a):
    repo = Path(a.repo).resolve()
    out_root = Path(a.out).resolve() if a.out else paths.home() / "tasks" / repo.name
    out_root.mkdir(parents=True, exist_ok=True)
    instruction = Path(a.instruction_file).read_text() if a.instruction_file else None
    failed = 0
    for sha in a.commits:
        parent = repotask.git(repo, "rev-parse", f"{sha}^").strip()
        d = repotask.detect(repo, parent)
        print(f"{sha[:10]}: {d['pm']}@{d['pm_version'] or '?'}, {d['runner'] or 'no test runner'}"
              f"{' (projects: ' + ', '.join(d['projects']) + ')' if d['projects'] else ''}, image {d['image']}", file=sys.stderr)
        try:
            task = repotask.build(repo, sha, out_root, instruction=instruction, detected=d)
        except SystemExit as e:
            print(f"  not built: {e}", file=sys.stderr)
            failed += 1
            continue
        if not a.no_probe:
            chosen = repotask.probe(task, repo, d, log=lambda m: print(m, file=sys.stderr))
            if chosen is None:
                print(f"  {task.name}: no candidate command passed the probe (see probe.json)", file=sys.stderr)
                failed += 1
                continue
            runnable = [l for l in (task / "tests" / "hidden_tests.txt").read_text().splitlines() if repotask.RUNNABLE.search(l)]
            repotask.write_commands(task, chosen, runnable)
            print(f"  chosen: {chosen['now']}", file=sys.stderr)
            if chosen.get("excluded_pre_existing"):
                print(f"  left out of the must-still-pass group (failing before the change): {chosen['excluded_pre_existing']}", file=sys.stderr)
        s = seal_mod.check(task)
        (task / "seal.json").write_text(json.dumps(s, indent=2) + "\n")
        print(f"  seal: {'sealed' if s['sealed'] else 'NOT SEALED: ' + '; '.join(s['problems'].values())}", file=sys.stderr)
        if not s["sealed"]:
            failed += 1
            continue
        print(task)
    return 1 if failed else 0


def cmd_gate(a):
    recs = [gate_mod.gate(Path(t), attempts=a.attempts, concurrency=a.concurrency) for t in a.tasks]
    return 0 if all(r["admitted"] for r in recs) else 1


def main(argv=None):
    p = argparse.ArgumentParser(prog="model-fit", description="Find which model, effort, and harness is enough for your own coding tasks.")
    p.add_argument("--version", action="version", version=f"model-fit {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("auth", help="store your OpenRouter key in the macOS keychain (hidden prompt)")
    s.add_argument("--delete", action="store_true", help="remove the stored key")
    s.set_defaults(fn=cmd_auth)
    sub.add_parser("doctor", help="check Docker, Harbor, and the key (the key is never printed)").set_defaults(fn=cmd_doctor)
    sub.add_parser("list", help="list task packs and arms").set_defaults(fn=cmd_list)
    s = sub.add_parser("run", help="run arms on tasks and print the receipt")
    s.add_argument("--arms", help="comma-separated arm names (see `model-fit models`)")
    s.add_argument("--decision", help="a sealed decision file: arms, tasks, attempts, and cap come from it; ends in the receipt")
    s.add_argument("--pack", default="demo", help="a bundled task pack (default: demo)")
    s.add_argument("--tasks-dir", help="a folder of Harbor tasks instead of a bundled pack")
    s.add_argument("--tasks", default="all", help="comma-separated task names or prefixes (e.g. web-02), or 'all'")
    s.add_argument("--attempts", type=int, default=1)
    s.add_argument("--cap", type=float, default=None, help="hard dollar cap for the whole run")
    s.add_argument("--high-end", type=float, default=0.5, help="worst-case dollars per episode, used by the cap check")
    s.add_argument("--attempt-cost-limit", type=float, default=runner.DEFAULT_ATTEMPT_COST_LIMIT,
                   help="stop any single attempt past this many dollars (default 5)")
    s.add_argument("--concurrency", type=int, default=2)
    s.add_argument("--seed", type=int, default=20261209)
    s.add_argument("--run-id")
    s.add_argument("--resume", action="store_true")
    s.set_defaults(fn=cmd_run)
    s = sub.add_parser("start", help="the setup wizard: models, efforts, tasks, decision, price, run, receipt")
    s.add_argument("--answers", help="replay a JSON file of answers (scripted session)")
    s.add_argument("--out", default="model-fit.decision.json")
    s.set_defaults(fn=cmd_start)
    s = sub.add_parser("init", help="write the sealed decision file before any spend")
    s.add_argument("--incumbent", required=True)
    s.add_argument("--challengers", required=True)
    s.add_argument("--pack", default="demo")
    s.add_argument("--tasks-dir")
    s.add_argument("--tasks", default="all")
    s.add_argument("--must-pass")
    s.add_argument("--bar", type=float, help="the solve rate (percent) a switch must reach")
    s.add_argument("--gain", type=float, default=0, help="points of solve rate that would justify a switch")
    s.add_argument("--cap", type=float, required=True)
    s.add_argument("--attempts", type=int, default=3)
    s.add_argument("--out", default="model-fit.decision.json")
    s.set_defaults(fn=cmd_init)
    s = sub.add_parser("price", help="one smoke episode per paid arm, then a projection against the cap")
    s.add_argument("decision")
    s.add_argument("--smoke-task")
    s.set_defaults(fn=cmd_price)
    s = sub.add_parser("models", help="the curated models and host CLIs, with checked effort levels")
    s.add_argument("--prices", action="store_true", help="fetch today's prices (network)")
    s.set_defaults(fn=cmd_models)
    s = sub.add_parser("probe-efforts", help="check which effort levels a model accepts and which differ (paid, capped)")
    s.add_argument("model")
    s.add_argument("--efforts")
    s.add_argument("--repeats", type=int, default=3)
    s.add_argument("--cap", type=float, required=True)
    s.set_defaults(fn=cmd_probe_efforts)
    s = sub.add_parser("mine", help="list recent commits in a repo that changed tests and source (no model calls)")
    s.add_argument("repo")
    s.add_argument("--limit", type=int, default=200, help="how many recent commits to scan (default 200)")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_mine)
    s = sub.add_parser("build", help="build Harbor tasks from commits: detect settings, then probe test commands")
    s.add_argument("repo")
    s.add_argument("commits", nargs="+")
    s.add_argument("--out", help="folder for the tasks (default ~/.model-fit/tasks/<repo>)")
    s.add_argument("--instruction-file", help="the approved task text (else the task is marked pending)")
    s.add_argument("--no-probe", action="store_true")
    s.set_defaults(fn=cmd_build)
    s = sub.add_parser("gate", help="test the tests: start fails, reference passes, near-misses fail (no model calls)")
    s.add_argument("tasks", nargs="+")
    s.add_argument("--attempts", type=int, default=3)
    s.add_argument("--concurrency", type=int, default=3)
    s.set_defaults(fn=cmd_gate)
    s = sub.add_parser("report", help="print the receipt for a run (id or folder)")
    s.add_argument("run")
    s.add_argument("--json", action="store_true")
    s.add_argument("--receipt", action="store_true", help="print the receipt (verdict sentences) of a decision run")
    s.set_defaults(fn=cmd_report)
    s = sub.add_parser("review", help="build a run's review page (deciding tasks first), or store the labels exported from it")
    s.add_argument("run")
    s.add_argument("--labels", help="the labels file exported from the review page")
    s.add_argument("--out", help="where to write the page (default: the run folder)")
    s.add_argument("--open", action="store_true", help="open the page in the default browser")
    s.set_defaults(fn=cmd_review)
    s = sub.add_parser("text", help="propose a mined task's text (linked issue, or a draft never shown the fix), or approve one")
    s.add_argument("task")
    s.add_argument("--approve", help="a file with the approved text, or - for stdin")
    s.add_argument("--source")
    s.add_argument("--kind")
    s.set_defaults(fn=cmd_text)
    a = p.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
