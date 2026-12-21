"""Decision file: sealed before the run; any edit afterwards is refused. Run: python3 -I tests/test_decision.py"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from model_fit import decision  # noqa: E402

p = Path(tempfile.mkdtemp()) / "model-fit.decision.json"
doc = decision.write(p, "opus-high", ["deepseek-1214-high"], ["t1", "t2", "t3"], must_pass=["t2"], bar=80, min_gain=10, cap_usd=4,
                     tasks_root="/x/tasks", attempts=3)
assert decision.read(p) == {"incumbent": "opus-high", "challengers": ["deepseek-1214-high"], "must_pass": ["t2"], "bar": 80,
                            "min_gain": 10, "cap_usd": 4, "tasks": ["t1", "t2", "t3"], "tasks_root": "/x/tasks", "attempts": 3}

# A must-pass list widened after the results (the edit the hash exists to catch) is refused.
d = json.loads(p.read_text()); d["decision"]["must_pass"] = []; p.write_text(json.dumps(d))
try:
    decision.read(p); raise AssertionError("an edited decision file was accepted")
except SystemExit as e:
    assert "edited after it was sealed" in str(e)

# Bad inputs are refused when writing.
for kw, msg in ((dict(challengers=[]), "at least one"), (dict(challengers=["opus-high"]), "cannot also"),
                (dict(must_pass=["t9"]), "not in the task set"), (dict(bar=120), "percent")):
    args = {"incumbent": "opus-high", "challengers": ["x"], "tasks": ["t1"], **kw}
    try:
        decision.write(p, **args); raise AssertionError(f"{kw} was accepted")
    except ValueError as e:
        assert msg in str(e), (kw, e)
print("decision tests: 3 checks passed")
