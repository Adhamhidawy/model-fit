"""model-fit command line. Results go to stdout, progress to stderr; failure exits non-zero."""
import argparse
import functools
import getpass
import json
import os
import platform
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import __version__, keys, openrouter, paths, runner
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
    from . import detect
    names = {"claude-code": "Claude Code", "codex": "Codex", "opencode": "OpenCode", "agy": "Antigravity"}
    found = detect.detect(refresh=True)
    for tool in detect.TOOLS:
        v = found.get(tool) or {}
        if v.get("installed"):
            add("OK" if v["models"] else "WARN", f"{names[tool]}: {len(v['models'])} models you can compare",
                "" if v["models"] else (v.get("error") or "sign in to it, then run `model-fit doctor` again"))
            old = detect.outdated(tool, v)
            if old:
                add("WARN", f"{names[tool]} may be out of date", old)
    key, src = keys.get_key()
    if not key:
        add("WARN", "No OpenRouter key: your own tools' models work without one",
            "add one with `model-fit auth` to also compare OpenRouter models")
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
    print("Task packs that come with model-fit:")
    for pack in sorted(p for p in paths.packs_dir().iterdir() if p.is_dir()):
        tasks = sorted(t.name for t in pack.iterdir() if (t / "task.toml").exists())
        print(f"  {pack.name} ({len(tasks)} tasks): {', '.join(tasks)}")
    print("Models: model-fit models")
    return 0


def _run_dir(run):
    p = Path(run)
    return p if p.is_dir() else paths.runs_dir() / run


def cmd_run(a):
    if a.plan:
        from . import flow
        if a.resume and not a.run_id:
            raise SystemExit("--resume needs the run to continue: add --run-id <run-id> (see ~/.model-fit/runs)")
        r = flow.run(Path(a.plan), run_id=a.run_id, concurrency=a.concurrency, log=print, resume=a.resume)
        return 0 if r.get("reconciled") is not False else 1
    if not a.arms:
        raise SystemExit("give --plan with a sealed plan file (write one with model-fit init), or --models")
    tasks_root = Path(a.tasks_dir).resolve() if a.tasks_dir else paths.packs_dir() / a.pack
    if not tasks_root.is_dir():
        raise SystemExit(f"no task folder {tasks_root}")
    all_tasks = sorted(t.name for t in tasks_root.iterdir() if (t / "task.toml").exists())
    tasks = all_tasks if a.tasks == "all" else [t if t in all_tasks else next((x for x in all_tasks if x.startswith(t + "-")), t)
                                                  for t in a.tasks.split(",")]
    arms = a.arms.split(",")
    if a.cap is None:
        if not all(runner.is_host_arm(arm) for arm in arms):
            raise SystemExit("give --cap (a hard dollar cap for the whole run)")
        a.cap = 0.0  # every model runs on the person's own plans: nothing is billed per call
    run_id = a.run_id or datetime.now(timezone.utc).strftime("run-%Y%m%d-%H%M%S")
    out = paths.runs_dir() / run_id
    argv = ["model-fit run", "--run-id", run_id, "--out", str(out), "--arms", ",".join(arms), "--tasks", ",".join(tasks),
            "--tasks-root", str(tasks_root), "--attempts", str(a.attempts), "--cap", str(a.cap),
            "--high-end", ",".join(f"{arm}={a.high_end}" for arm in arms), "--concurrency", str(a.concurrency),
            "--attempt-cost-limit", str(a.attempt_cost_limit), "--seed", str(a.seed)]
    if a.resume:
        argv.append("--resume")
    final = runner.main(argv)
    from . import results, review
    r = results.build(out)
    print(results.render(r, review.lines(r, details=False)))
    return 0 if final.get("reconciled_with_key_usage") is not False and not final.get("stopped") else 1


def cmd_results(a):
    from . import results, review
    d = _run_dir(a.run)
    if not (d / "manifest.json").exists():
        raise SystemExit(f"no run at {d}")
    r = results.build(d)
    print(json.dumps(r, indent=2) if a.json else results.render(r, review.lines(r, details=a.details), details=a.details))
    return 0


def cmd_review(a):
    from . import review
    d = _run_dir(a.run)
    if a.labels:
        res = review.import_labels(d, Path(a.labels))
        for t_, why in res["refused"]:
            print(f"refused {t_}: {why}", file=sys.stderr)
        print(f"Stored {len(res['stored'])} review(s): {', '.join(res['stored']) or 'none'}")
        from . import results
        print("\n".join(review.lines(results.build(d))))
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
    if not root.is_dir():
        raise SystemExit(f"no task folder {root}")
    tasks = sorted(t.name for t in root.iterdir() if (t / "task.toml").exists()) if a.tasks == "all" else a.tasks.split(",")
    models = [m.strip() for m in a.models.split(",") if m.strip()]
    doc = flow.init(Path(a.out), models, root, tasks, cap_usd=a.cap, attempts=a.attempts)
    cap = doc["plan"]["cap_usd"]
    print(f"Plan sealed: {a.out} ({len(models)} model{'s' * (len(models) != 1)}, {len(tasks)} task{'s' * (len(tasks) != 1)}, "
          f"{a.attempts} attempt{'s' * (a.attempts != 1)} each, " + (f"cap ${cap:.2f})" if cap is not None else "all on your own plans, so no cap is needed)"))
    if cap is None:
        print("\n".join(flow.own_plan_lines(doc["plan"])))
        print(f"Nothing to price. Next: model-fit run --plan {a.out}")
    return 0


def cmd_price(a):
    from . import flow
    flow.price(Path(a.plan), smoke_task=a.smoke_task, log=print)
    return 0


def cmd_install(a):
    from . import install
    names = install.NAMES
    tools = a.tool or None
    res = install.install(tools)
    if not res:
        print("No supported AI tool found here (Claude Code, Codex, OpenCode, Antigravity). The chat works anyway: run model-fit.")
        return 0
    for tool, written in res.items():
        print(f"{names[tool]}: installed the model-fit skill and {len(written) - 1} commands")
    print("\nStart a new session in any of them (CLI or desktop app) and type /model-fit-setup ($model-fit-setup in Codex), or just ask to use model-fit.")
    print("Tip: a small model at low effort is enough to drive model-fit; the models you compare are set separately.")
    if "claude-code" in res and install.claude_plugin():
        print("\nClaude Code also has the model-fit plugin from GitHub, so the skill shows twice there. Keep one: remove this\n"
              "copy with `model-fit uninstall --tool claude-code`, or the plugin with `claude plugin uninstall model-fit@model-fit`.")
    return 0


def cmd_uninstall(a):
    from . import install
    for tool, gone in install.uninstall(a.tool or None).items():
        print(f"{install.NAMES[tool]}: removed {len(gone)} file(s)")
    return 0


def cmd_chat(a):
    from . import chat
    out = chat.start(model_key=a.model, cost_limit=a.cost_limit)
    print(f"Chat saved: {out}", file=sys.stderr)
    return 0


def cmd_text(a):
    """Show the task text a mined task would get: the linked issue verbatim, or the material to draft it from (the PR's
    description and the new tests, never the fix). Only --draft sends that material to a model. Or approve a text the
    person accepted or edited."""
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
    if mat["kind"] != "issue" and not a.draft:
        # The material is part of the person's repository, so it stays here by default: the AI tool driving model-fit (or
        # the person) drafts from it. The person still approves the text.
        m = task / "text.material.md"
        m.write_text(instructions.DRAFT_PROMPT + instructions.draft_source(mat) + "\n")
        from . import registry
        print("Draft the task text from the material below (the PR description and the new tests, never the fix), save it to a")
        print("file, show it to the person, and approve it with:")
        print(f"  model-fit text {task} --approve <file>")
        print(f"Or have {registry.label(registry.cheap_model())} write it: add --draft. That sends the material below to OpenRouter.\n")
        print(m.read_text())
        return 0
    text = mat["text"] if mat["kind"] == "issue" else instructions.draft(mat)["text"]
    (task / "text.proposed.md").write_text(text + "\n")
    print(f"source: {'the linked issue, verbatim' if mat['kind'] == 'issue' else 'a draft from the PR description and the test (never the fix)'}"
          f"{' (' + mat['source'] + ')' if mat.get('source') else ''}")
    print(f"saved for approval: {task / 'text.proposed.md'}\n")
    print(text)
    return 0


def _openrouter_table(models: list) -> list:
    from .results import table
    return table(["name", "released", "$ in / out per 1M tokens", "efforts"],
                 [[f"or.{m['id']}", m["released"], f"{m['input']:.2f} / {m['output']:.2f}" if m["output"] else "free",
                   ", ".join(reversed(m["efforts"])) or "default"] for m in models])


def cmd_models(a):
    from collections import Counter

    from . import catalog, detect, registry
    word = (a.search or "").lower()
    d = detect.detect(refresh=a.refresh)
    book = catalog.load("openrouter", refresh=a.refresh)
    print("A model's full name is <name>@<effort>, for example claude-code.claude-haiku-5-5@low. @default leaves the effort to the model.")
    for tool in detect.TOOLS:
        v = d.get(tool) or {}
        found = [m for m in v.get("models", []) if word in f"{tool}.{m['id']}".lower()]
        if not v.get("installed") or (word and not found):
            continue
        shared = Counter(", ".join(m["efforts"]) for m in found).most_common(1)[0][0] if found else ""
        note = ("add @default, or @<variant> such as @high" if tool == "opencode" else "add @default (the name already says the effort)" if tool == "agy"
                else f"efforts: {shared}")
        print(f"\n{registry.TOOL_NAMES[tool]}, on your own plan ({note})" + (f"  [{v['error']}]" if v.get("error") else ""))
        for m in found:
            eff = ", ".join(m["efforts"])
            print(f"  {tool}.{m['id']}" + ("" if eff == shared or tool in ("opencode", "agy") else f"   (only @{eff})"))
        old = detect.outdated(tool, v)
        if old:
            print(f"  NOTE: {old}")
    if book["data"] is None:
        print("\nOpenRouter: its model list couldn't be reached. Check the network and try again.")
        return 0
    if word:
        found = [m for m in book["data"].values() if m["coding"] and not m["id"].startswith("~") and not m["id"].endswith(":batch") and word in f"or.{m['id']} {m['name']}".lower()]
        print(f"\nOpenRouter, billed to your OpenRouter key: {len(found)} matching")
        print("\n".join(_openrouter_table(sorted(found, key=lambda m: m["released"], reverse=True))) if found else "  none")
    else:
        print(f"\nOpenRouter, billed to your OpenRouter key (the newest of each family; OpenRouter's list on {book['fetched']})")
        print("\n".join(_openrouter_table(catalog.recent())))
        print(f"  {len(book['data'])} in all. Search every list with: model-fit models <word>, for example: model-fit models qwen")
    if not book["live"]:
        print(f"  NOTE: OpenRouter couldn't be reached, so this is its list from {book['fetched']}.")
    if keys.get_key()[0] is None:
        print("  These need an OpenRouter key: model-fit auth. Your own tools' models don't.")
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
                print(f"  {task.name}: no test command works here, so this commit can't be a task (see probe.json)", file=sys.stderr)
                failed += 1
                continue
            runnable = [l for l in (task / "tests" / "hidden_tests.txt").read_text().splitlines() if repotask.RUNNABLE.search(l)]
            repotask.write_commands(task, chosen, runnable)
        s = seal_mod.check(task)
        (task / "seal.json").write_text(json.dumps(s, indent=2) + "\n")
        print("  sealed: no git history, tests, or fix in the model's copy" if s["sealed"] else "  NOT SEALED: " + "; ".join(s["problems"].values()), file=sys.stderr)
        if not s["sealed"]:
            failed += 1
            continue
        print(task)
    return 1 if failed else 0


def cmd_gate(a):
    recs = [gate_mod.gate(Path(t), attempts=a.attempts, concurrency=a.concurrency) for t in a.tasks]
    return 0 if all(r["admitted"] for r in recs) else 1


def main(argv=None):
    p = argparse.ArgumentParser(prog="model-fit", allow_abbrev=False,
                                description="Compare coding models, effort levels, and coding agents on your own repository.")
    p.add_argument("--version", action="version", version=f"model-fit {__version__}")
    # No abbreviated options anywhere: a tool that checks for "--approve" must not miss "--appr".
    sub = p.add_subparsers(dest="cmd", parser_class=functools.partial(argparse.ArgumentParser, allow_abbrev=False))
    s = sub.add_parser("auth", help="store your OpenRouter key in the macOS keychain (hidden prompt)")
    s.add_argument("--delete", action="store_true", help="remove the stored key")
    s.set_defaults(fn=cmd_auth)
    sub.add_parser("doctor", help="check Docker, Harbor, and the key (the key is never printed)").set_defaults(fn=cmd_doctor)
    sub.add_parser("list", help="list the task packs that come with model-fit").set_defaults(fn=cmd_list)
    s = sub.add_parser("run", help="run a sealed plan and print the results")
    s.add_argument("--plan", "--decision", dest="plan", help="a sealed plan file: models, tasks, attempts, and cap come from it")
    s.add_argument("--models", "--arms", dest="arms", help="comma-separated model names (see `model-fit models`), for a run without a plan")
    s.add_argument("--pack", default="demo", help="a bundled task pack (default: demo)")
    s.add_argument("--tasks-dir", help="a folder of Harbor tasks instead of a bundled pack")
    s.add_argument("--tasks", default="all", help="comma-separated task names or prefixes (e.g. web-02), or 'all'")
    s.add_argument("--attempts", type=int, default=1)
    s.add_argument("--cap", type=float, default=None, help="hard dollar cap for the whole run")
    s.add_argument("--high-end", type=float, default=0.5, help=argparse.SUPPRESS)
    s.add_argument("--attempt-cost-limit", type=float, default=runner.DEFAULT_ATTEMPT_COST_LIMIT,
                   help="stop any single attempt past this many dollars (default 5)")
    s.add_argument("--concurrency", type=int, default=2)
    s.add_argument("--seed", type=int, default=20261209)
    s.add_argument("--run-id")
    s.add_argument("--resume", action="store_true", help="continue an interrupted run (with --run-id): finished attempts are kept")
    s.set_defaults(fn=cmd_run)
    for name, fn, what in (("install", cmd_install, "put the model-fit skill and commands into every installed AI tool"),
                           ("uninstall", cmd_uninstall, "remove what model-fit install wrote")):
        s = sub.add_parser(name, help=what)
        s.add_argument("--tool", action="append", choices=["claude-code", "codex", "opencode", "agy"],
                       help="only this tool (repeatable); default: every installed tool")
        s.set_defaults(fn=fn)
    s = sub.add_parser("chat", help="chat with a cheap model that runs model-fit for you (also: model-fit with no command)")
    s.add_argument("--model", help="the OpenRouter model that runs the chat (default: DeepSeek V4.1 Flash 1214, or the newest DeepSeek Flash once that's gone)")
    s.add_argument("--cost-limit", type=float, default=0.5, help="stop the chat's own model calls at this many dollars")
    s.set_defaults(fn=cmd_chat)
    s = sub.add_parser("init", help="write the sealed run plan (models, tasks, attempts, cap) before any spend")
    s.add_argument("--models", required=True, help="comma-separated model names to compare (see `model-fit models`)")
    s.add_argument("--pack", default="demo")
    s.add_argument("--tasks-dir")
    s.add_argument("--tasks", default="all")
    s.add_argument("--cap", type=float, help="hard dollar cap for the whole run (needed when a model is billed to your OpenRouter key)")
    s.add_argument("--attempts", type=int, default=3)
    s.add_argument("--out", default="model-fit.plan.json")
    s.set_defaults(fn=cmd_init)
    s = sub.add_parser("price", help="one short trial attempt per paid model, then the projected cost against the cap")
    s.add_argument("plan")
    s.add_argument("--smoke-task")
    s.set_defaults(fn=cmd_price)
    s = sub.add_parser("models", help="every model you can compare: your installed tools' own, and OpenRouter's newest")
    s.add_argument("search", nargs="?", help="show only models whose name contains this word, from every list")
    s.add_argument("--refresh", action="store_true", help="ask each tool and OpenRouter again now")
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
    for name in ("results", "report"):
        s = sub.add_parser(name, help="show a run's results: each model's scores, cost, time, and tokens, and each task"
                           if name == "results" else "same as results")
        s.add_argument("run")
        s.add_argument("--json", action="store_true")
        s.add_argument("--details", action="store_true", help="also show exact names, tokens, calls, every task, and review flags")
        s.add_argument("--receipt", action="store_true", help=argparse.SUPPRESS)
        s.set_defaults(fn=cmd_results)
    s = sub.add_parser("review", help="build a run's review page (tasks where the models disagreed first), or store the labels exported from it")
    s.add_argument("run")
    s.add_argument("--labels", help="the labels file exported from the review page")
    s.add_argument("--out", help="where to write the page (default: the run folder)")
    s.add_argument("--open", action="store_true", help="open the page in the default browser")
    s.set_defaults(fn=cmd_review)
    s = sub.add_parser("text", help="show what to write a mined task's text from (its linked issue, or the PR and tests), or approve the text")
    s.add_argument("task")
    s.add_argument("--draft", action="store_true", help="have DeepSeek write the text through your OpenRouter key; this sends it the PR description and the new tests")
    s.add_argument("--approve", help="a file with the approved text, or - for stdin")
    s.add_argument("--source")
    s.add_argument("--kind")
    s.set_defaults(fn=cmd_text)
    a = p.parse_args(argv)
    if a.cmd is None:  # plain `model-fit` opens the chat
        a = p.parse_args(["chat"])
    os.environ.setdefault("HARBOR_TELEMETRY", "0")  # Harbor reports usage statistics unless told not to
    try:
        return a.fn(a)
    except KeyboardInterrupt:
        print("\nStopped.", file=sys.stderr)
        return 130
    except (FileNotFoundError, NotADirectoryError, IsADirectoryError) as e:
        if os.environ.get("MODEL_FIT_DEBUG"):
            raise
        print(f"model-fit: can't open {e.filename or e} ({e.strerror or type(e).__name__}).", file=sys.stderr)
        return 1
    except (ValueError, RuntimeError) as e:
        if os.environ.get("MODEL_FIT_DEBUG"):
            raise
        print(f"model-fit: {e}\n(Set MODEL_FIT_DEBUG=1 to see where this came from.)", file=sys.stderr)
        return 1
    except PermissionError as e:
        # Seen 2026-12-21: Antigravity ran model-fit inside its terminal sandbox, which can't read ~/.model-fit.
        print(f"model-fit was not allowed to reach {e.filename or 'a file it needs'}.\n"
              "If an AI tool is running model-fit for you inside its sandbox (Codex and Antigravity do by default), let "
              "model-fit's commands run outside it: model-fit needs Docker and its own folder, ~/.model-fit.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
