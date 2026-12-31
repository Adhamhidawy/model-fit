"""Results for a run, with values worked out by hand. Run: python3 -I tests/test_results.py

Fixture run (3 models, 3 tasks, 2 attempts per task):
  a  (OpenRouter, $0.01 per attempt): t1 2/2, t2 1/2, t3 0/2 -> 3 of 6 solved, $0.06, $0.02 per solve, 1 task every attempt
     tokens per attempt 100 in / 50 cached / 10 out / 5 reasoning -> 600 / 300 / 60 / 30; 2 calls each -> 12 calls
  b  (subscription, no per-call bill):     t1 2/2, t2 2/2, t3 2/2 -> 6 of 6, cost not measured
  c  one attempt that failed to run       -> none scored, 1 unscored
  Disagreed (one model passed every attempt, another did not): t2, t3. t1: a and b both 2 of 2, c not run -> agreed.
"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
__import__("os").environ["MODEL_FIT_OFFLINE"] = "1"  # no test touches the network
from model_fit import results  # noqa: E402


def run_dir(models, tasks, attempts, rows, errors=()):
    d = Path(tempfile.mkdtemp(prefix="mf-results-")) / "run-test"
    d.mkdir()
    (d / "manifest.json").write_text(json.dumps({"arm_configs": {m: "x" for m in models}, "tasks": {t: "h" for t in tasks},
                                                 "attempts": attempts, "tasks_root": "/nowhere", "started_at": "2026-12-21T10:00:00+00:00"}))
    (d / "results.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    (d / "errors.jsonl").write_text("".join(json.dumps(r) + "\n" for r in errors))
    return d


def row(arm, task, attempt, solved, cost=0.01, sub=False):
    return {"arm": arm, "task": task, "attempt": attempt, "scored": True, "solved": solved, "class": "solved" if solved else "failed",
            "cost_billed": None if sub else cost, "prompt_tokens": 100, "cached_tokens": 50, "completion_tokens": 10,
            "reasoning_tokens": 5, "n_calls": 2, "flags": [{"cost_unknown": "subscription"}] if sub else []}


rows = ([row("a", "t1", i, True) for i in (1, 2)] + [row("a", "t2", 1, True), row("a", "t2", 2, False)]
        + [row("a", "t3", i, False) for i in (1, 2)] + [row("b", t, i, True, sub=True) for t in ("t1", "t2", "t3") for i in (1, 2)])
errors = [{"arm": "c", "task": "t1", "attempt": 1, "scored": False, "solved": False, "class": "infra_error", "flags": []}]
r = results.build(run_dir(["a", "b", "c"], ["t1", "t2", "t3"], 2, rows, errors))

# 2. Per-model totals.
a, b, c = (r["stats"][m] for m in "abc")
assert (a["attempts"], a["solved"], a["tasks_solved_every_attempt"]) == (6, 3, 1), a
assert (a["spend_usd"], a["usd_per_solve"], a["calls"]) == (0.06, 0.02, 12), a
assert a["tokens"] == {"prompt_tokens": 600, "cached_tokens": 300, "completion_tokens": 60, "reasoning_tokens": 30}, a["tokens"]
assert (b["solved"], b["attempts"], b["spend_usd"], b["cost"]) == (6, 6, None, "not measured"), b
assert (c["attempts"], c["unscored"]) == (0, 1), c

# 3. The task grid and the tasks where the models disagreed.
assert r["grid"]["t2"] == {"a": {"solved": 1, "attempts": 2}, "b": {"solved": 2, "attempts": 2}, "c": None}, r["grid"]["t2"]
assert r["disagreed"] == ["t2", "t3"], r["disagreed"]

# 5. The short view: one table, plain names, no $0 for an unknown cost, no advice, and nothing about tokens.
out = results.render(r)
lines = out.splitlines()
assert lines[0] == "nowhere: 3 tasks, 2 attempts each" and lines[1].startswith("INCOMPLETE: 12 of 18"), lines[:2]
arow = next(l for l in lines if l.startswith("  a "))
assert arow.split() == ["a", "3", "of", "6", "$0.06", "$0.02", "-"], arow
brow = next(l for l in lines if l.startswith("  b "))
assert "6 of 6" in brow and "unknown" in brow and "$0" not in brow, brow
assert "no result" in next(l for l in lines if l.startswith("  c ")), out
t2row = next(l for l in lines if l.startswith("  t2"))
assert t2row.split() == ["t2", "1", "of", "2", "2", "of", "2", "not", "run"] and not any(l.startswith("  t1") for l in lines), out
assert "luck" not in out.lower() and "The models differed" not in out, out  # an unfinished run gets no reading at all
assert "Couldn't run and not counted: 1 attempt (c 1)" in out, out
assert "Tokens" not in out and "--details" in lines[-1], out
for word in ("incumbent", "challenger", "keep", "switch", "verdict", "winner", "better"):
    assert word not in out.lower(), word
full = results.render(r, details=True)
assert "Tokens" in full and "Per task" in full and any(l.startswith("  t1") for l in full.splitlines()) and "$0.0600" in full, full

# 6. What a finished run can show: a gap in a small sample is named as weak evidence, whatever its size; nothing is ever
#    called bigger than luck (repeats of one task are not independent, and a person picked the tasks).
r1 = results.render(results.build(run_dir(["a", "b"], ["t1"], 30, [row("a", "t1", i, True) for i in range(30)] + [row("b", "t1", i, i % 2 == 0) for i in range(30)])))
assert "The models differed on 1 of 1 task. That's a small sample" in r1 and "Bigger" not in r1, r1
many = [f"t{i}" for i in range(20)]
r2 = results.render(results.build(run_dir(["a", "b"], many, 1, [row("a", t, 1, True) for t in many] + [row("b", t, 1, t != "t3") for t in many])))
assert "The models differed on 1 of 20 tasks." in r2 and "small sample" not in r2, r2
#    The case that misled: 50 easy tasks solved by both, 50 hard ones only one model got a result on -> no reading.
hundred = [f"t{i}" for i in range(100)]
r3 = results.render(results.build(run_dir(["a", "b"], hundred, 1, [row("a", t, 1, True) for t in hundred[:50]] + [row("b", t, 1, i < 50) for i, t in enumerate(hundred)])))
assert "INCOMPLETE: 150 of 200" in r3 and "luck" not in r3.lower() and "differed on" not in r3, r3
#    A try that crashed after it was billed is part of the cost ($0.10 + $0.40 = $0.50 for 1 solve) and never a failure; one
#    that crashed without a price makes the cost a lower bound, and the table says so.
crash = lambda t, c: {"arm": "a", "task": t, "attempt": 1, "scored": False, "solved": False, "class": "infra_error", "cost_billed": c, "flags": []}
r4 = results.build(run_dir(["a"], ["t1", "t2"], 1, [row("a", "t1", 1, True, cost=0.10)], [crash("t2", 0.40)]))
assert (r4["stats"]["a"]["spend_usd"], r4["stats"]["a"]["usd_per_solve"], r4["stats"]["a"]["attempts"]) == (0.5, 0.5, 1), r4["stats"]["a"]
r5 = results.render(results.build(run_dir(["a"], ["t1", "t2"], 1, [row("a", "t1", 1, True)], [crash("t2", None)])))
assert "the cost may be too low. 1 attempt crashed before reporting what it cost." in r5, r5
same = results.build(run_dir(["a", "b"], ["t1"], 1, [row("a", "t1", 1, True) | {"tests_edited": True}, row("b", "t1", 1, True)]))
assert "Every model solved every task, so this run can't tell them apart on quality." in results.render(same)
assert "Changed existing tests: a in 1 attempt." in results.render(same), results.render(same)

# 7. Saved results go stale when a pin or the task set changes.
pins = {"a": {"model": "x", "effort": "high", "harness": "mini", "harness_version": "2.4.6", "access": "openrouter"}}
saved = {"pins": pins, "task_set_hash": "h1"}
assert results.stale(saved, pins, "h1") == []
assert results.stale(saved, {"a": dict(pins["a"], effort="low")}, "h1") == ["a: effort changed from high to low"]
assert results.stale(saved, pins, "h2") == ["the task set changed"]

print("results tests: 7 checks passed")
