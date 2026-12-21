"""Receipt rules with hand-worked fixtures. Run: python3 -I tests/test_receipt.py

Hand arithmetic used below (threshold = 100 x 1.4 x max(1/sqrt(n_a), 1/sqrt(n_b)) x z(0.05/m)/1.96):
  m = 1: z(0.05) = 1.95996 -> widen 1.0000; n = 30 each: 1.4/sqrt(30) = 0.255604 -> 25.56 points
  m = 2: z(0.025) = 2.24140 -> widen 1.14360; n = 30: 25.56 x 1.14360 = 29.23 points
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from model_fit import receipt  # noqa: E402


def rows(arm, solved_by_task, attempts=3, cost=0.01, cost_unknown=False, unscored=0):
    out = []
    for t, k in solved_by_task.items():
        for i in range(attempts):
            r = {"arm": arm, "task": t, "attempt": i + 1, "scored": True, "solved": i < k,
                 "cost_billed": None if cost_unknown else cost, "flags": []}
            if cost_unknown:
                r["flags"].append({"cost_unknown": "subscription (native login): no per-call bill"})
            out.append(r)
    out += [{"arm": arm, "task": "t0", "attempt": 9, "scored": False, "solved": False, "cost_billed": 0.5, "flags": []}] * unscored
    return out


T10 = [f"t{i}" for i in range(10)]
D = {"incumbent": "inc", "challengers": ["ch"], "must_pass": ["t0"], "bar": 50, "min_gain": 0}
pins = {"inc": {"model": "a", "effort": "high", "harness": "mini", "harness_version": "2.4.6", "access": "openrouter"},
        "ch": {"model": "b", "effort": "low", "harness": "mini", "harness_version": "2.4.6", "access": "openrouter"}}

# 1. Thresholds match the hand arithmetic.
assert abs(receipt.gap_threshold(30, 30, 1) - 25.56) < 0.01, receipt.gap_threshold(30, 30, 1)
assert abs(receipt.gap_threshold(30, 30, 2) - 29.23) < 0.01, receipt.gap_threshold(30, 30, 2)

# 2. Every arm passed every attempt -> cost and time.
r = receipt.build(rows("inc", {t: 3 for t in T10}) + rows("ch", {t: 3 for t in T10}), D, pins, "h", "2026-12-16")
assert r["comparisons"]["ch"]["verdict"] == "all_passed", r["comparisons"]

# 3. Ceiling: incumbent 30/30, challenger 27/30 (90%). Largest possible gap 10 < 25.56 -> "cannot rank", never "keep".
r = receipt.build(rows("inc", {t: 3 for t in T10}) + rows("ch", {**{t: 3 for t in T10[:7]}, **{t: 2 for t in T10[7:]}}), D, pins, "h", "d")
c = r["comparisons"]["ch"]
assert c["verdict"] == "ceiling" and c["sentence"] == "cannot rank at this size, so keep the incumbent", c

# 4. Switch: incumbent 9/30 (30%), challenger 30/30 (100%): gap 70 >= 25.56, bar met, no must-pass regression.
inc_rows = rows("inc", {**{t: 3 for t in T10[:3]}, **{t: 0 for t in T10[3:]}})
r = receipt.build(inc_rows + rows("ch", {t: 3 for t in T10}), D, pins, "h", "d")
assert r["comparisons"]["ch"]["verdict"] == "switch", r["comparisons"]["ch"]
cells = list(r["comparisons"]["ch"]["cells"].items())
assert cells[0] == ("t3", "fixed") and dict(cells)["t0"] == "unchanged", cells

# 5. Same gap but the challenger regresses on a must-pass task -> keep (a better rate with a new regression is no switch).
ch_rows = rows("ch", {**{"t0": 0}, **{t: 3 for t in T10[1:]}})
r = receipt.build(inc_rows + ch_rows, D, pins, "h", "d")
c = r["comparisons"]["ch"]
assert c["verdict"] == "keep" and "must-pass" in c["reasons"][0], c
assert list(c["cells"].items())[0] == ("t0", "regression"), "regressions are listed first"

# 6. A gain set in the decision file that the gap does not reach -> not enough to tell.
r = receipt.build(inc_rows + rows("ch", {t: 3 for t in T10}), dict(D, min_gain=80), pins, "h", "d")
assert r["comparisons"]["ch"]["verdict"] == "not_enough", r["comparisons"]["ch"]

# 7. Incumbent measurably better -> keep.
r = receipt.build(rows("inc", {t: 3 for t in T10}) + rows("ch", {**{t: 0 for t in T10[:6]}, **{t: 3 for t in T10[6:]}}), D, pins, "h", "d")
assert r["comparisons"]["ch"]["verdict"] == "keep", r["comparisons"]["ch"]

# 8. Denominator: infrastructure errors are counted beside the rate, never in it (planted: 5 unscored rows).
r = receipt.build(rows("inc", {t: 3 for t in T10}, unscored=5) + rows("ch", {t: 3 for t in T10}), D, pins, "h", "d")
a = r["arms"]["inc"]
assert (a["attempts"], a["solved"], a["rate"], a["unscored"]) == (30, 30, 100.0, 5), a
assert abs(a["spend_usd"] - 0.30) < 1e-9, "unscored rows' spend is reported elsewhere, not per success"

# 9. Subscription arm: cost unknown, never $0.
r = receipt.build(rows("inc", {t: 3 for t in T10}) + rows("ch", {t: 3 for t in T10}, cost_unknown=True), D, pins, "h", "d")
assert r["arms"]["ch"]["spend_usd"] is None and r["arms"]["ch"]["usd_per_success"] is None, r["arms"]["ch"]
assert r["arms"]["ch"]["cost"].startswith("unknown"), r["arms"]["ch"]

# 10. Stale: a changed effort, harness version, or task set makes the receipt stale; unchanged pins do not.
assert receipt.stale(r, pins, "h") == []
assert receipt.stale(r, {**pins, "ch": dict(pins["ch"], effort="high")}, "h") == ["ch: effort changed from low to high"]
assert receipt.stale(r, {**pins, "inc": dict(pins["inc"], harness_version="2.5.0")}, "h2") == [
    "the task set changed", "inc: harness_version changed from 2.4.6 to 2.5.0"]
print("receipt tests: 10 checks passed")
