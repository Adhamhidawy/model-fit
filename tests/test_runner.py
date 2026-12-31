"""Offline tests of the runner's stop rules and bookkeeping (no Harbor, no model calls, no real key).
Ported from Part 1's harness/tests/test_run_arms.py; the free-model guard, free-run reconciliation, and
--skip-from scenarios were Part 1 features and did not come over. Run: python3 -I tests/test_runner.py"""
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
__import__("os").environ["MODEL_FIT_OFFLINE"] = "1"  # no test touches the network
TMP = Path(tempfile.mkdtemp(prefix="model-fit-test-runner-"))
os.environ["MODEL_FIT_HOME"] = str(TMP / "home")
os.environ["OPENROUTER_API_KEY"] = "sk-or-v1-fake-test-key-0000"
(TMP / "home" / "arms").mkdir(parents=True)
for arm in ("arm-a", "arm-b"):
    (TMP / "home" / "arms" / f"{arm}.yaml").write_text(f"model:\n  model_name: test/{arm}\n")

from model_fit import runner  # noqa: E402

PACK = ROOT / "src" / "model_fit" / "data" / "packs" / "demo"
runner.cmd_out = lambda cmd: "0.28.0" if cmd[:2] == ["harbor", "--version"] else "x"
runner.settled_key_usage = lambda expect_at_least, **k: STATE["key_after"]
runner.key_usage = lambda: STATE["key_before"]
STATE = {"key_before": 10.0, "key_after": 10.0}
ARGS = ["--arms", "arm-a,arm-b", "--tasks", "web-01-exact-payment-status,web-02-yearly-numbering",
        "--tasks-root", str(PACK), "--high-end", "arm-a=1.0,arm-b=1.0"]


def rows(d, name):
    p = TMP / d / name
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()] if p.exists() else []


def fake_factory(plan):
    """plan: list of dicts merged into each successive row (cycled); 'sleep' delays the episode."""
    n = {"i": 0}
    lock = threading.Lock()

    def fake(entry, run_id, out):
        with lock:
            i = n["i"]
            n["i"] += 1
        p = dict(plan[i % len(plan)])
        time.sleep(p.pop("sleep", 0))
        if p.pop("raise", False):
            raise RuntimeError("boom")
        row = {"arm": entry["arm"], "task": entry["task"], "attempt": entry["attempt"], "seq": entry["seq"],
               "scored": True, "solved": True, "class": "solved", "cost_billed": 1.0, "flags": []}
        row.update(p)
        return row
    return fake


# 1. A $0-cost empty call stops the run; the episode still running is finished and recorded.
runner.run_one = fake_factory([{"sleep": 0.0, "flags": [{"stop_zero_cost_empty": [3]}]}, {"sleep": 0.5}])
STATE["key_after"] = 10.0 + 2.0
fin = runner.main(["x", "--run-id", "t1", "--out", str(TMP / "t1"), "--attempts", "2", "--cap", "100", "--concurrency", "2"] + ARGS)
r = rows("t1", "results.jsonl")
assert len(r) == 2, f"expected the stopping row plus the in-flight one, got {len(r)}"
assert any({"finished_after_stop": True} in x["flags"] for x in r), r
assert "stop_zero_cost_empty" in (TMP / "t1/stops.jsonl").read_text()
assert fin["reconciled_with_key_usage"] and fin["spent_usd_from_rows"] == 2.0, fin
assert len(fin["not_run"]) == 6, fin["not_run"]

# 2. Cap: every paid episode reserves the per-attempt limit ($5) before it starts. Cap $6.5, $1 episodes, concurrency 2:
#    the first starts (0 + 5 <= 6.5); a second beside it needs 10, so it waits; it starts at $1 spent (1 + 5 <= 6.5) and
#    the third does not (2 + 5 > 6.5). Before 2026-12-22 only a $1 estimate was reserved, so the cap could be passed.
runner.run_one = fake_factory([{"sleep": 0.05}])
STATE["key_after"] = 10.0 + 2.0
fin = runner.main(["x", "--run-id", "t2", "--out", str(TMP / "t2"), "--attempts", "2", "--cap", "6.5", "--concurrency", "2"] + ARGS)
assert fin["spent_usd_from_rows"] == 2.0 and "could pass the $6.5 cap" in (TMP / "t2/stops.jsonl").read_text(), fin

# 3. A harness crash becomes an unscored row with unknown cost, is rerun once, and never kills the run.
runner.run_one = fake_factory([{"raise": True}, {}, {}, {}, {}, {}, {}, {}, {}])
STATE["key_after"] = 10.0 + 8.0
fin = runner.main(["x", "--run-id", "t3", "--out", str(TMP / "t3"), "--attempts", "2", "--cap", "100", "--concurrency", "1"] + ARGS)
e = rows("t3", "errors.jsonl")
assert len(e) == 1 and e[0]["cost_billed"] is None and any("harness_exception" in f for f in e[0]["flags"]), e
assert len(rows("t3", "results.jsonl")) == 8, "all 8 cells scored, the crashed one on its rerun"

# 4. Resume: finished cells are not run (or paid for) again; an existing manifest without --resume is refused.
calls = {"n": 0}


def counting(entry, run_id, out):
    calls["n"] += 1
    return {"arm": entry["arm"], "task": entry["task"], "attempt": entry["attempt"], "seq": entry["seq"],
            "scored": True, "solved": True, "class": "solved", "cost_billed": 1.0, "flags": []}


runner.run_one = counting
STATE["key_after"] = 10.0 + 8.0
runner.main(["x", "--run-id", "t3", "--out", str(TMP / "t3"), "--attempts", "2", "--cap", "100", "--concurrency", "1", "--resume"] + ARGS)
assert calls["n"] == 0, f"resume re-ran {calls['n']} finished cells"
try:
    runner.main(["x", "--run-id", "t3", "--out", str(TMP / "t3"), "--attempts", "2", "--cap", "100"] + ARGS)
    raise AssertionError("an existing manifest without --resume must be refused")
except SystemExit as ex:
    assert "already has a manifest" in str(ex)

# 5. Unknown or misspelled arguments, and a missing high-end estimate, are refused before anything runs.
for bad in (["--attempt", "3"], ["--concurency", "2"]):
    try:
        runner.main(["x", "--run-id", "t5", "--out", str(TMP / "t5"), "--cap", "1"] + ARGS + bad)
        raise AssertionError(f"{bad} was accepted")
    except SystemExit as ex:
        assert "unknown" in str(ex), ex
try:
    runner.main(["x", "--run-id", "t6", "--out", str(TMP / "t6"), "--cap", "1", "--arms", "arm-a,arm-b",
                 "--tasks", "web-01-exact-payment-status", "--tasks-root", str(PACK), "--high-end", "arm-a=1.0"])
    raise AssertionError("a missing high-end estimate was accepted")
except SystemExit as ex:
    assert "high-end" in str(ex), ex

# 6. Spend that OpenRouter billed but no row shows fails the reconciliation and is logged as a stop.
runner.run_one = fake_factory([{}])
STATE["key_after"] = 10.0 + 8.0 + 0.40  # 40 cents more than the rows
fin = runner.main(["x", "--run-id", "t7", "--out", str(TMP / "t7"), "--attempts", "2", "--cap", "100", "--concurrency", "1"] + ARGS)
assert not fin["reconciled_with_key_usage"] and "does not reconcile" in (TMP / "t7/stops.jsonl").read_text(), fin

# 7. A stop time already past: nothing starts, the stop is logged, every cell is reported as not run.
calls = {"n": 0}
runner.run_one = counting
fin = runner.main(["x", "--run-id", "t8", "--out", str(TMP / "t8"), "--attempts", "1", "--cap", "100", "--concurrency", "1",
                   "--stop-at", "2000-01-01T00:00:00Z"] + ARGS)
assert calls["n"] == 0 and fin["halted_at_stop_time"] and len(fin["not_run"]) == 4, fin
assert "stop time" in (TMP / "t8/stops.jsonl").read_text()

# 8. The key leak check finds a planted copy of the key in a run folder, and the manifest never holds it.
(TMP / "t8" / "planted.txt").write_text("token=" + os.environ["OPENROUTER_API_KEY"])
from model_fit import keys  # noqa: E402
assert keys.leak_check([TMP / "t8"], os.environ["OPENROUTER_API_KEY"]) == "key leak check: 1 file(s) contain the key"
assert os.environ["OPENROUTER_API_KEY"] not in (TMP / "t1" / "manifest.json").read_text()

# 9. A task whose instruction is still pending (a mined commit before the person approves the text) never runs.
pend = TMP / "pack" / "repo-abc"
shutil.copytree(PACK / "web-01-exact-payment-status", pend)
(pend / "task.toml").write_text((pend / "task.toml").read_text().replace("[metadata]\n", '[metadata]\ninstruction_status = "pending"\n'))
calls = {"n": 0}
runner.run_one = counting
try:
    runner.main(["x", "--run-id", "t9", "--out", str(TMP / "t9"), "--cap", "100", "--arms", "arm-a", "--tasks", "repo-abc",
                 "--tasks-root", str(TMP / "pack"), "--high-end", "arm-a=1.0"])
    raise AssertionError("a pending instruction was accepted")
except SystemExit as ex:
    assert "pending" in str(ex) and calls["n"] == 0, ex

# 10. An episode that raises SystemExit (seen 2026-12-17: "host arm is missing 'harness'") becomes an unscored row;
#     the run goes on and writes its final manifest instead of aborting.
n10 = {"i": 0}


def sysexit_once(entry, run_id, out):
    n10["i"] += 1
    if n10["i"] == 1:
        raise SystemExit("host arm is missing 'harness'")
    return {"arm": entry["arm"], "task": entry["task"], "attempt": entry["attempt"], "seq": entry["seq"],
            "scored": True, "solved": True, "class": "solved", "cost_billed": 1.0, "flags": []}


runner.run_one = sysexit_once
STATE["key_after"] = STATE["key_before"] + 4.0
fin = runner.main(["x", "--run-id", "t10", "--out", str(TMP / "t10"), "--attempts", "1", "--cap", "100", "--concurrency", "2"] + ARGS)
e = rows("t10", "errors.jsonl")
assert len(e) == 1 and "harness_exception" in json.dumps(e[0]["flags"]) and len(rows("t10", "results.jsonl")) == 4, (e, fin)
assert (TMP / "t10" / "manifest_final.json").exists()

# 11. A long episode is not silent: a start line naming the image build, then "still working" heartbeats.
import contextlib, io  # noqa: E402
runner.HEARTBEAT_S = 0.05
runner.run_one = fake_factory([{"sleep": 0.3}])
STATE["key_after"] = 10.0 + 1.0
err = io.StringIO()
with contextlib.redirect_stderr(err):
    runner.main(["x", "--run-id", "t11", "--out", str(TMP / "t11"), "--attempts", "1", "--cap", "100", "--concurrency", "1",
                 "--arms", "arm-a", "--tasks", "web-01-exact-payment-status", "--tasks-root", str(PACK), "--high-end", "arm-a=1.0"])
log = err.getvalue()
assert "started 1: arm-a web-01-exact-payment-status a1 (its first attempt builds the task's Docker image" in log, log
assert log.count("still working: 1 episode(s) running") >= 3, log
runner.HEARTBEAT_S = 60

# 12. A resumed run counts what the key was billed for an attempt the interruption cut off (no row): the cap still holds.
#     $1 in rows, but the key moved $6: with a $5 limit and a $10 cap, nothing more may start (6 + 5 > 10).
one = ["--arms", "arm-a", "--tasks", "web-01-exact-payment-status,web-02-yearly-numbering", "--tasks-root", str(PACK), "--high-end", "arm-a=1.0"]
runner.run_one = fake_factory([{}])
STATE["key_after"] = 11.0
runner.main(["x", "--run-id", "t12", "--out", str(TMP / "t12"), "--cap", "10"] + one)
kept = (TMP / "t12" / "results.jsonl").read_text().splitlines()[0]
(TMP / "t12" / "results.jsonl").write_text(kept + "\n")
calls = {"n": 0}
runner.run_one = counting
STATE.update(key_before=16.0, key_after=16.0)
runner.main(["x", "--run-id", "t12", "--out", str(TMP / "t12"), "--cap", "10", "--resume"] + one)
assert calls["n"] == 0, "the resumed run ignored the $6 already billed"
runner.main(["x", "--run-id", "t12", "--out", str(TMP / "t12"), "--cap", "20", "--resume"] + one)
assert calls["n"] == 1, calls

# 13. A second try of the same attempt gets its own folder, so the interrupted try is never read as its result.
(TMP / "jobs" / "0001-a").mkdir(parents=True)
assert runner.fresh(TMP / "jobs" / "0001-a").name == "0001-a-try2" and runner.fresh(TMP / "jobs" / "0002-a").name == "0002-a"

# 14. Resuming after a stop for errors: what failed is tried again, and the old errors don't stop the run a second time.
#     First session: 10 attempts, all fail to run -> stopped. Second session: they work -> the run finishes.
bad = lambda e, run_id, out: {"arm": e["arm"], "task": e["task"], "attempt": e["attempt"], "seq": e["seq"], "scored": False, "solved": False,
                              "class": "infra_error", "cost_billed": None, "flags": []}
ten = ["--arms", "arm-a", "--tasks", "web-01-exact-payment-status", "--tasks-root", str(PACK), "--high-end", "arm-a=1.0", "--attempts", "12", "--concurrency", "1"]
runner.run_one = bad
STATE.update(key_before=0.0, key_after=0.0)
fin = runner.main(["x", "--run-id", "t14", "--out", str(TMP / "t14"), "--cap", "500"] + ten)
assert fin["stopped"] and "could not run" in (TMP / "t14" / "stops.jsonl").read_text(), fin
runner.run_one = fake_factory([{}])
fin = runner.main(["x", "--run-id", "t14", "--out", str(TMP / "t14"), "--cap", "500", "--resume"] + ten)
assert len(rows("t14", "results.jsonl")) == 12 and not fin["stopped"], fin

# 15. A task that can't be installed on this Mac stops the run before any attempt, and says which and why.
own = TMP / "home-arms"
runner.is_host_arm, real = (lambda arm: True), runner.is_host_arm
runner.hostrun.check_installs = lambda tasks, run_id, log: {tasks[0].name: "pnpm said no"}
calls = {"n": 0}
runner.run_one = counting
try:
    runner.main(["x", "--run-id", "t15", "--out", str(TMP / "t15"), "--cap", "0"] + one)
    raise AssertionError("a broken install was accepted")
except SystemExit as ex:
    assert "No attempt was started" in str(ex) and "pnpm said no" in str(ex) and calls["n"] == 0 and not (TMP / "t15").exists(), ex
runner.is_host_arm = real

# 16. A resumed run is the run that was started: an edited task is refused, and so are changed model settings.
pack16 = TMP / "pack16"
shutil.copytree(PACK / "web-01-exact-payment-status", pack16 / "web-01-exact-payment-status")
two = ["--arms", "arm-a", "--tasks", "web-01-exact-payment-status", "--tasks-root", str(pack16), "--high-end", "arm-a=1.0", "--attempts", "2", "--concurrency", "1", "--cap", "50"]
runner.run_one = fake_factory([{}])
STATE.update(key_before=0.0, key_after=2.0)
runner.main(["x", "--run-id", "t16", "--out", str(TMP / "t16")] + two)
f16 = TMP / "t16" / "results.jsonl"
f16.write_text(f16.read_text().splitlines()[0] + "\n")
text16 = pack16 / "web-01-exact-payment-status" / "instruction.md"
orig = text16.read_text()
text16.write_text(orig + "\nedited\n")
calls = {"n": 0}
runner.run_one = counting
try:
    runner.main(["x", "--run-id", "t16", "--out", str(TMP / "t16"), "--resume"] + two)
    raise AssertionError("a changed task was accepted on resume")
except SystemExit as ex:
    assert "task web-01-exact-payment-status changed since it started" in str(ex) and calls["n"] == 0, ex
text16.write_text(orig)
(pack16 / "web-01-exact-payment-status" / "gate.json").write_text("{}")  # gating it again is not a change
runner.main(["x", "--run-id", "t16", "--out", str(TMP / "t16"), "--resume"] + two)
assert calls["n"] == 1, calls

# 17. An attempt whose cost is unknown counts at its full limit ($5) until the key says what it cost. Cap $8: after one
#     such attempt, $5 held + $5 for the next > $8, so nothing starts until the key reports $1 -> 1 + 5 <= 8 and it goes on.
runner.SETTLE_S = 0.2
blind = lambda e, run_id, out: {"arm": e["arm"], "task": e["task"], "attempt": e["attempt"], "seq": e["seq"], "scored": True, "solved": True,
                                "class": "solved", "cost_billed": None, "flags": [{"cost_unknown": "no price"}]}
cell = ["--arms", "arm-a", "--tasks", "web-01-exact-payment-status", "--tasks-root", str(PACK), "--high-end", "arm-a=1.0", "--concurrency", "1", "--cap", "8"]
usage = iter([0.0, 1.0, 1.0, 1.0, 1.0])
runner.key_usage, real_usage = (lambda: next(usage)), runner.key_usage
runner.run_one = blind
runner.main(["x", "--run-id", "t17", "--out", str(TMP / "t17"), "--attempts", "2"] + cell)
assert len(rows("t17", "results.jsonl")) == 2, rows("t17", "results.jsonl")
usage = iter([0.0] + [4.0] * 9)  # the key reports $4: 4 + 5 > 8, so the second attempt must not start
fin = runner.main(["x", "--run-id", "t18", "--out", str(TMP / "t18"), "--attempts", "2"] + cell)
assert len(rows("t18", "results.jsonl")) == 1 and fin["stopped"], fin
usage = iter([0.0] * 10)  # the key reports nothing new: the cost stays unknown, so the run stops and says why
runner.main(["x", "--run-id", "t19", "--out", str(TMP / "t19"), "--attempts", "2"] + cell)
assert len(rows("t19", "results.jsonl")) == 1 and "hasn't reported" in (TMP / "t19" / "stops.jsonl").read_text()
runner.key_usage = real_usage

shutil.rmtree(TMP, ignore_errors=True)
print("runner tests: 17 scenarios passed")
