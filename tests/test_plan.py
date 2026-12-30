"""Cost projection and the cap. Run: python3 -I tests/test_plan.py
Hand arithmetic: smoke $0.02 x 5 tasks x 3 attempts x 2.0 margin = $0.60; smoke $0.10 -> $3.00; total $3.60."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
__import__("os").environ["MODEL_FIT_OFFLINE"] = "1"  # no test touches the network
from model_fit import plan  # noqa: E402

p = plan.project({"deepseek-1214@high": 0.02, "opus-5.5@high": 0.10, "claude-code.claude-haiku-5-5@low": None}, n_tasks=5, attempts=3)
assert p["per_arm"] == {"deepseek-1214@high": 0.6, "opus-5.5@high": 3.0} and p["total"] == 3.6, p
assert p["unpriced_subscription_arms"] == ["claude-code.claude-haiku-5-5@low"] and p["episodes_per_arm"] == 15

assert plan.check_cap(p, 4.0)
try:
    plan.check_cap(p, 3.5)
    raise AssertionError("a projection past the cap was accepted")
except SystemExit as e:
    assert "past the $3.50 cap" in str(e), e

assert plan.high_end({"a": 0.02, "b": 0.001, "c": None}) == {"a": 0.08, "b": 0.05, "c": 0.0}
rows = [{"arm": "a", "cost_billed": 0.02, "flags": []},
        {"arm": "c", "cost_billed": None, "flags": [{"cost_unknown": "subscription (native login): no per-call bill"}]}]
assert plan.smoke_costs_from_rows(rows) == {"a": 0.02, "c": None}
print("plan tests: 4 checks passed")
