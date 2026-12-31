"""The run plan: sealed before the run; any edit afterwards is refused. Run: python3 -I tests/test_decision.py"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
__import__("os").environ["MODEL_FIT_OFFLINE"] = "1"  # no test touches the network
from model_fit import decision  # noqa: E402

p = Path(tempfile.mkdtemp()) / "model-fit.plan.json"
decision.write(p, ["opus-5.5@high", "deepseek-1214@max"], ["t2", "t1"], cap_usd=4, tasks_root="/x/tasks", attempts=3)
assert decision.read(p) == {"models": ["opus-5.5@high", "deepseek-1214@max"], "tasks": ["t1", "t2"], "tasks_root": "/x/tasks",
                            "attempts": 3, "cap_usd": 4.0}

# 1. A plan widened after the results (another model, a dropped task) is refused.
d = json.loads(p.read_text()); d["plan"]["tasks"] = ["t1"]; p.write_text(json.dumps(d))
try:
    decision.read(p); raise AssertionError("an edited plan was accepted")
except SystemExit as e:
    assert "edited after it was sealed" in str(e)

# 2. Bad inputs are refused when writing.
for kw, msg in ((dict(models=[]), "at least one model"), (dict(models=["a", "a"]), "listed twice"),
                (dict(tasks=[]), "at least one task"), (dict(cap_usd=0), "above $0"), (dict(attempts=0), "at least 1")):
    args = {"models": ["a", "b"], "tasks": ["t1"], **kw}
    try:
        decision.write(p, **args); raise AssertionError(f"{kw} was accepted")
    except ValueError as e:
        assert msg in str(e), (kw, e)

# 3. An old decision file (incumbent and challengers) is not a plan.
old = Path(tempfile.mkdtemp()) / "model-fit.decision.json"
old.write_text(json.dumps({"decision": {"incumbent": "a", "challengers": ["b"]}, "sealed": {}}))
try:
    decision.read(old); raise AssertionError("an old decision file was read as a plan")
except SystemExit as e:
    assert "not a model-fit plan file" in str(e)

# 4. A plan holds its tasks' contents; one from before 0.1.1 has none and still reads.
decision.write(p2 := p.with_name("b.json"), ["a"], ["t1"], tasks_root="/x", task_hashes={"t1": "abc"})
assert decision.read(p2)["task_hashes"] == {"t1": "abc"}
print("plan tests: 4 checks passed")
