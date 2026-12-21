"""The setup wizard (door 1): a plain, deterministic flow; a cheap model is used only to draft task text, which the
person approves. Steps: requirements, key, models and efforts, incumbent, tasks (the demo pack or the person's own repo:
mine, build, probe, seal, text, gate), the decision file, the price against the cap, confirmation, the run, the receipt.

Interactive by default. `--answers FILE` replays a JSON file of answers (keys below) so a session can be scripted and
tested; every answer still passes the same checks as typed input.
  models: ["deepseek-1214@high", ...]   incumbent: "deepseek-1214@high"   tasks: "demo" | {"repo": PATH, "commits": [..]|N}
  demo_tasks: [...]|"all"   approve_text: "yes"|"no"   must_pass: [...]   bar: 80|null   gain: 10   cap: 2.0   attempts: 1
  confirm: "yes"|"no"
"""
import contextlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

from . import flow, keys, paths, registry, repotask, seal
from . import gate as gate_mod
from . import instructions as instr_mod
from .cli import cmd_doctor


class Answers:
    def __init__(self, path: str | None):
        self.data = json.loads(Path(path).read_text()) if path else None

    def ask(self, key, prompt, default=None):
        if self.data is not None:
            if key not in self.data and default is None:
                raise SystemExit(f"the answers file has no {key!r}")
            v = self.data.get(key, default)
            print(f"? {prompt}\n> {v if not isinstance(v, (list, dict)) else json.dumps(v)}", file=sys.stderr)
            return v
        shown = "none" if default in ([], None) and default is not None else default
        raw = input(f"? {prompt}{f' [{shown}]' if default is not None else ''}\n> ").strip()
        return raw or default


def say(msg=""):
    print(msg, file=sys.stderr)


def split_list(v) -> list:
    """A typed list ("a, b" or "none") or a list from an answers file."""
    if isinstance(v, list):
        return v
    return [x.strip() for x in str(v or "").split(",") if x.strip() and x.strip().lower() != "none"]


def parse_commits(v):
    """A typed commit choice: a number (the newest N candidates) or short SHAs, comma-separated."""
    if isinstance(v, (int, list)):
        return v
    s = str(v).strip()
    return int(s) if s.isdigit() else split_list(s)


def requirements():
    say("Step 1 of 8: requirements")
    if not shutil.which("harbor"):
        say("Harbor is not installed; installing harbor==0.28.0 with uv ...")
        subprocess.run(["uv", "tool", "install", "harbor==0.28.0"], check=True)
    with contextlib.redirect_stdout(sys.stderr):  # progress goes to stderr; stdout carries only the receipt
        code = cmd_doctor(None)
    if code:
        raise SystemExit("fix the FAIL lines above, then start the wizard again")


def key_step():
    say("\nStep 2 of 8: OpenRouter key")
    if keys.get_key()[0]:
        say("A key is stored (it is never shown).")
        return
    raise SystemExit("no key stored: run `model-fit auth` in a terminal (a hidden prompt), then start the wizard again")


def models_step(a: Answers) -> list[str]:
    say("\nStep 3 of 8: models and efforts. Curated (checked efforts only); also claude-code.<model>@<effort>, "
        "codex.<model>@<effort>, or or.<openrouter id or URL>@default")
    for r in registry.table()["openrouter"]:
        say(f"  {r['key']:20} {r['label']:24} {r['tier']:6} efforts: {', '.join(r['efforts']) or '(not checked yet)'}")
    arms = a.ask("models", "Arms to compare, comma-separated (model@effort)")
    arms = arms if isinstance(arms, list) else [x.strip() for x in arms.split(",") if x.strip()]
    if len(arms) < 2:
        raise SystemExit("pick at least two arms: the setting you use now and at least one alternative")
    for arm in arms:
        registry.resolve(arm)  # refusals: unlisted effort, floating alias, unknown model
    return arms


def incumbent_step(a: Answers, arms):
    say("\nStep 4 of 8: the setting you use now (the incumbent)")
    inc = a.ask("incumbent", f"Which of {', '.join(arms)} is the incumbent?", default=arms[0])
    if inc not in arms:
        raise SystemExit(f"{inc!r} is not one of the arms")
    return inc, [x for x in arms if x != inc]


def tasks_step(a: Answers):
    say("\nStep 5 of 8: tasks (the demo pack, or your own repo's recent commits)")
    src = a.ask("tasks", "Type demo for the demo pack, or the path to your repository's folder", default="demo")
    if isinstance(src, str) and src.strip().lower() == "demo":
        root = paths.packs_dir() / "demo"
        names = sorted(t.name for t in root.iterdir() if (t / "task.toml").exists())
        say("  " + ", ".join(names))
        pick = a.ask("demo_tasks", f"Which demo tasks? all, or names separated by commas ({len(names)} tasks, easy: 96% of attempts solved in our runs)", default="all")
        tasks = names if (isinstance(pick, str) and pick.strip().lower() == "all") else split_list(pick)
        unknown = [x for x in tasks if x not in names]
        if unknown:
            raise SystemExit(f"not demo tasks: {', '.join(unknown)}")
        return root, tasks
    typed = isinstance(src, str)
    repo = Path(src if typed else src["repo"]).expanduser().resolve()
    if not (repo / ".git").exists():
        raise SystemExit(f"{repo} is not a git repository")
    mined = repotask.mine(repo)
    say(f"  {mined['scanned']} commits scanned, {len(mined['candidates'])} candidate task(s)")
    for c in mined["candidates"][:15]:
        say(f"    {c['sha'][:10]}  {c['subject'][:80]}")
    commits = parse_commits(a.ask("commits", "Which commits? A number (the newest N above) or short SHAs separated by commas", default=3)
                            if typed else src["commits"])
    chosen = mined["candidates"][: int(commits)] if isinstance(commits, int) else [c for c in mined["candidates"] if any(c["sha"].startswith(x) for x in commits)]
    root = paths.home() / "tasks" / repo.name
    root.mkdir(parents=True, exist_ok=True)
    ready = []
    for c in chosen:
        say(f"\n  {c['sha'][:10]} {c['subject'][:80]}")
        d = repotask.detect(repo, c["parent"])
        try:
            task = repotask.build(repo, c["sha"], root, detected=d)
        except SystemExit as e:
            say(f"    skipped: {e}")
            continue
        best = repotask.probe(task, repo, d, log=lambda m: say("  " + m))
        if not best:
            say("    skipped: no test command passed the probe")
            continue
        repotask.write_commands(task, best, [l for l in (task / "tests" / "hidden_tests.txt").read_text().splitlines() if repotask.RUNNABLE.search(l)])
        mat = instr_mod.material(repo, task, c["issues"], c["prs"])
        text = mat["text"] if mat["kind"] == "issue" else instr_mod.draft(mat)["text"]
        say(f"    task text ({'the linked issue, verbatim' if mat['kind'] == 'issue' else 'a draft from the PR and the test; never the fix'}):\n"
            + "\n".join("      " + l for l in text.splitlines()))
        if str(a.ask("approve_text", "Approve this text? (yes / no)", default="yes")).lower() not in ("y", "yes"):
            say("    skipped: text not approved")
            continue
        instr_mod.approve(task, text, mat.get("source"), mat["kind"])
        s = seal.check(task)
        if not s["sealed"]:
            say(f"    skipped: not sealed: {s['problems']}")
            continue
        g = gate_mod.gate(task, attempts=2, concurrency=2, log=lambda m: say("    " + m))
        if g["admitted"]:
            ready.append(task.name)
    if not ready:
        raise SystemExit("no task from this repo is ready; try more commits")
    return root, ready


def run_wizard(answers_path: str | None = None, out: str = "model-fit.decision.json"):
    a = Answers(answers_path)
    requirements()
    key_step()
    arms = models_step(a)
    inc, challengers = incumbent_step(a, arms)
    root, tasks = tasks_step(a)
    say("\nStep 6 of 8: the decision (sealed before any spend)")
    must = a.ask("must_pass", f"Tasks that must keep passing (comma-separated, or none) from {', '.join(tasks)}", default=[])
    must = split_list(must)
    bar = a.ask("bar", "The solve rate (percent) a switch must reach, or none", default=None)
    gain = float(a.ask("gain", "Points of solve rate that would justify a switch", default=10))
    cap = float(a.ask("cap", "Hard dollar cap for the run", default=5))
    attempts = int(a.ask("attempts", "Attempts per task (3 gives a pass-every-time line)", default=3))
    flow.init(Path(out), inc, challengers, root, tasks, must_pass=must, bar=None if bar is None or str(bar).strip().lower() in ("", "none") else float(bar),
              min_gain=gain, cap_usd=cap, attempts=attempts)
    say(f"  sealed: {out}")
    say("\nStep 7 of 8: price (one smoke episode per paid arm, then a projection against the cap)")
    pr = flow.price(Path(out), log=say)
    say("\nStep 8 of 8: confirm and run")
    if str(a.ask("confirm", f"Run it? Projected ${pr['projection']['total']:.2f}, cap ${cap:.2f} (yes / no)", default="no")).lower() not in ("y", "yes"):
        say("Not run. The decision file and price are saved; `model-fit run --decision` runs it later.")
        return None
    r = flow.run(Path(out), log=say)
    say(f"\nOptional: review the tasks on a local page (deciding tasks first): model-fit review {r['run']} --open")
    return r
