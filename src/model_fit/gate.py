"""Test-the-tests gate (ported from Part 1's harness/gate.py), with no model calls. For each task:
  1. the starting code (Harbor's `nop` agent) must fail the hidden tests while the original suite still passes;
  2. the reference fix (`oracle`) must be solved on every one of N runs;
  3. every near-miss in wrong-solutions/ must not be solved.
Writes gate.json into the task folder and prints ADMITTED or DROPPED with the reasons."""
import json
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from . import paths, seal
from .classify import classify, trial_dirs

FAIL_LINE = re.compile(r"^\s*(?:FAIL|×|✗)\s+(.+?)(?:\s+\d+ms)?$")


def harbor(path, agent, out, samples=1, concurrency=4):
    cmd = ["harbor", "run", "-p", str(path), "-a", agent, "-o", str(out), "-k", str(samples), "-n", str(concurrency)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"harbor failed: {' '.join(cmd)}\n{r.stdout[-1500:]}\n{r.stderr[-1500:]}")


def failing_tests(trial):
    log = trial / "verifier" / "now_pass.log"
    if not log.exists():
        return []
    text = re.sub(r"\x1b\[[0-9;]*m", "", log.read_text(errors="ignore"))
    names = [m.group(1).strip() for line in text.splitlines() for m in [FAIL_LINE.match(line)] if m and " > " in line]
    return sorted(set(names))[:6]


def rows(job_root):
    return [(t, classify(t)) for t in trial_dirs([job_root])] if Path(job_root).exists() else []


def gate(task: Path, attempts: int = 3, concurrency: int = 3, log=print) -> dict:
    task = task.resolve()
    work = paths.home() / "gate" / task.name
    if work.exists():
        shutil.rmtree(work)
    wrong = sorted((task / "wrong-solutions").glob("*.sh")) if (task / "wrong-solutions").exists() else []
    ds = work / "wrong-ds"
    for w in wrong:
        v = ds / f"{task.name}__{w.stem}"
        shutil.copytree(task, v, symlinks=True, ignore=shutil.ignore_patterns("wrong-solutions"))
        shutil.copy(w, v / "solution" / "solve.sh")
    problems = []
    sealed = seal.check(task)
    if not sealed["sealed"]:
        problems += [f"seal: {k}: {v}" for k, v in sealed["problems"].items()]
    try:
        harbor(task, "nop", work / "nop", 1, 1)
        harbor(task, "oracle", work / "oracle", attempts, concurrency)
        if wrong:
            harbor(ds, "oracle", work / "wrong", 1, concurrency)
    except RuntimeError as e:
        problems.append(str(e)[:600])
    record = {"task": task.name, "gated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "attempts": attempts}
    nop = rows(work / "nop")
    unscored = [r for _, r in nop if not r["scored"]]
    record["start"] = [{"class": r["class"], "now_pass_exit": r["now_pass_exit"], "still_pass_exit": r["still_pass_exit"]} for _, r in nop]
    if not (len(nop) == 1 and nop[0][1]["class"] == "failed" and nop[0][1]["still_pass_exit"] == 0):
        problems.append("starting code: expected 'failed' with the original suite passing, got "
                        + (", ".join(f"{r['class']} (still={r['still_pass_exit']})" for _, r in nop) or "no run"))
    ref = rows(work / "oracle")
    unscored += [r for _, r in ref if not r["scored"]]
    record["reference"] = [r["class"] for _, r in ref]
    if len(ref) != attempts or any(r["class"] != "solved" for _, r in ref):
        problems.append(f"reference: {len(ref)} run(s), classes {record['reference']} (need {attempts} x solved)")
    record["wrong"] = []
    for t, r in rows(work / "wrong"):
        name = r["task"].split("__")[-1]
        caught = failing_tests(t) if r["class"] == "failed" else (["existing tests"] if r["class"] == "broke_something" else [])
        record["wrong"].append({"name": name, "class": r["class"], "caught_by": caught})
        if r["class"] not in {"failed", "broke_something"}:
            problems.append(f"near-miss {name} was not caught: {r['class']}")
    if unscored:
        problems.append(f"{len(unscored)} grader or infrastructure error(s): run the gate again")
    record["seal"] = sealed
    from .review import GATED, content_hash
    record["content"] = content_hash(task, GATED)
    record["admitted"] = not problems
    record["problems"] = problems
    (task / "gate.json").write_text(json.dumps(record, indent=2) + "\n")
    good = sum(c == "solved" for c in record["reference"])
    caught = sum(w["class"] in {"failed", "broke_something"} for w in record["wrong"])
    log(f"{'ADMITTED' if not problems else 'DROPPED '} {task.name}"
        + (f": the old code fails, the real fix passes {good} of {attempts}" + (f", {caught} wrong fixes caught" if caught else "") if not problems else ""))
    for p in problems:
        log(f"   problem: {p}")
    return record
