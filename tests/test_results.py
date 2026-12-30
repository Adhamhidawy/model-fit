"""Results for a run, with values worked out by hand. Run: python3 -I tests/test_results.py

Hand arithmetic (threshold = 100 x 1.4 x max(1/sqrt(n_a), 1/sqrt(n_b)) x z(0.05/m)/1.96, m = number of model pairs):
  m = 1: z(0.05) = 1.95996 -> widen 1.0;     n = 30: 1.4/sqrt(30) = 0.255604 -> 25.56; n = 2: 98.99; n = 60: 18.07
  m = 3: z(0.016667) = 2.39398 -> widen 1.22145; n = 6: 1.4/sqrt(6) = 0.571548 x 1.22145 = 69.81

Fixture run (3 models, 3 tasks, 2 attempts per task):
  a  (OpenRouter, $0.01 per attempt): t1 2/2, t2 1/2, t3 0/2 -> 3 of 6 solved, $0.06, $0.02 per solve, 1 task every attempt
     tokens per attempt 100 in / 50 cached / 10 out / 5 reasoning -> 600 / 300 / 60 / 30; 2 calls each -> 12 calls
  b  (subscription, no per-call bill):     t1 2/2, t2 2/2, t3 2/2 -> 6 of 6, cost not measured
  c  one attempt that failed to run       -> none scored, 1 unscored
  Disagreed (one model passed every attempt, another did not): t2, t3. t1: a and b both 2 of 2, c not run -> agreed.
  Luck: k = 3 -> 3 pairs; attempts per model = min(6, 6) = 6 -> 69.81 -> "a gap under 70 points".
"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
__import__("os").environ["MODEL_FIT_OFFLINE"] = "1"  # no test touches the network
from model_fit import results  # noqa: E402

# 1. Thresholds match the hand arithmetic.
assert abs(results.gap_threshold(30, 30, 1) - 25.56) < 0.01
assert abs(results.gap_threshold(2, 2, 1) - 98.99) < 0.01
assert abs(results.gap_threshold(60, 60, 1) - 18.07) < 0.01
assert abs(results.gap_threshold(6, 6, 3) - 69.81) < 0.01, results.gap_threshold(6, 6, 3)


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

# 4. The luck line.
assert r["luck"] == {"attempts_per_model": 6, "pairs": 3, "gap_points": 69.8}, r["luck"]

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
assert "with 6 attempts per model, only a gap above 70 points says much" in out, out  # a 50%, b 100%: 50 < 69.8
assert "Couldn't run and not counted: 1 attempt (c 1)" in out, out
assert "Tokens" not in out and "--details" in lines[-1], out
for word in ("incumbent", "challenger", "keep", "switch", "verdict", "winner", "better"):
    assert word not in out.lower(), word
full = results.render(r, details=True)
assert "Tokens" in full and "Per task" in full and any(l.startswith("  t1") for l in full.splitlines()) and "$0.0600" in full, full

# 6. The sentence on luck: any gap at 1 attempt; a gap bigger than chance is named (30 attempts, 100% against 50%: 50 > 25.56);
#    models that did the same can't be told apart; changed tests are a note, not a failure.
r1 = results.build(run_dir(["a", "b"], ["t1"], 1, [row("a", "t1", 1, True), row("b", "t1", 1, False)]))
assert "With 1 attempt per model, any gap here could be luck." in results.render(r1), results.render(r1)
big = results.build(run_dir(["a", "b"], ["t1"], 30, [row("a", "t1", i, True) for i in range(30)] + [row("b", "t1", i, i % 2 == 0) for i in range(30)]))
assert "Bigger than luck would explain: the gap between a and b." in results.render(big), results.render(big)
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
