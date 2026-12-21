"""The receipt: the only verdict model-fit may print (locked-idea.md, "The receipt").

For each challenger against the incumbent, exactly one of:
  keep                     the incumbent is measurably better, or the challenger breaks a rule (bar, must-pass)
  switch                   for this task set, on this date, at this sample size: the challenger solves measurably more,
                           by at least the decision file's gain, meets the bar, and regresses on no must-pass task
  not enough to tell       no measurable difference; keep the incumbent
  cannot rank at this size the ceiling rule: no gap this run could produce can reach the noise threshold, so a null
                           here says nothing; keep the incumbent
  every arm passed         every attempt of every task: the comparison is cost and time

Rates count scored attempts only (infrastructure and grader errors are rerun, counted beside the rate, never in it).
A task "passes" for an arm when every attempt solved it. Per-task cells: fixed, unchanged, regression, still failing;
regressions are listed first. Dollars per success only for arms whose cost was measured; subscription arms show the
cost as unknown, never $0. Noise: one rate is about +/-1/sqrt(n); a gap about 1.4 times the larger of the two,
widened for the number of challengers compared (Bonferroni), as in the experiment's results.py.
"""
import hashlib
import json
import math
from collections import defaultdict

VERDICT_TEXT = {
    "keep": "keep the incumbent",
    "switch": "switch, for this task set, on this date, at this sample size",
    "not_enough": "not enough to tell, so keep the incumbent",
    "ceiling": "cannot rank at this size, so keep the incumbent",
    "all_passed": "every arm passed, so the comparison is cost and time",
}


def z_two_sided(alpha):
    lo, hi = 0.0, 10.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if 1 - math.erf(mid / math.sqrt(2)) > alpha:
            lo = mid
        else:
            hi = mid
    return mid


def gap_threshold(n_a, n_b, m):
    """Points a gap must exceed: 1.4 x the larger single-rate noise, widened for m comparisons."""
    return 100 * 1.4 * max(1 / math.sqrt(n_a), 1 / math.sqrt(n_b)) * (z_two_sided(0.05 / max(m, 1)) / 1.96)


def arm_stats(rows):
    scored = [r for r in rows if r.get("scored", True)]
    per_task = defaultdict(list)
    for r in scored:
        per_task[r["task"]].append(bool(r["solved"]))
    n, s = len(scored), sum(bool(r["solved"]) for r in scored)
    cost_known = all(r.get("cost_billed") is not None or r.get("cost_reported") is not None for r in scored) and not any(
        any("cost_unknown" in f for f in r.get("flags", [])) for r in scored)
    spend = sum((r.get("cost_reported") if r.get("cost_reported") is not None else r.get("cost_billed")) or 0 for r in scored) if cost_known else None
    return {"attempts": n, "solved": s, "rate": (100 * s / n) if n else None, "tasks": dict(per_task),
            "pass": {t: all(v) for t, v in per_task.items()}, "spend_usd": spend,
            "usd_per_success": (spend / s) if (spend is not None and s) else None,
            "cost": "measured" if cost_known else "unknown (subscription or missing usage)"}


def cells(inc, ch):
    out = {}
    for t in sorted(set(inc["pass"]) | set(ch["pass"])):
        a, b = inc["pass"].get(t), ch["pass"].get(t)
        if a is None or b is None:
            out[t] = "not run on both"
        else:
            out[t] = {(True, True): "unchanged", (False, False): "still failing", (False, True): "fixed",
                      (True, False): "regression"}[(a, b)]
    order = {"regression": 0, "fixed": 1, "still failing": 2, "unchanged": 3, "not run on both": 4}
    return dict(sorted(out.items(), key=lambda kv: (order[kv[1]], kv[0])))


def verdict(inc, ch, decision, m):
    """One verdict for a challenger against the incumbent, with the reasons."""
    reasons = []
    if not inc["attempts"] or not ch["attempts"]:
        return "not_enough", ["an arm has no scored attempts"]
    all_passed = inc["solved"] == inc["attempts"] and ch["solved"] == ch["attempts"]
    if all_passed:
        return "all_passed", ["both arms solved every attempt of every task"]
    thr = gap_threshold(inc["attempts"], ch["attempts"], m)
    gap = ch["rate"] - inc["rate"]
    max_possible = 100 - min(inc["rate"], ch["rate"])
    c = cells(inc, ch)
    must = decision.get("must_pass") or []
    regress_must = [t for t in must if c.get(t) == "regression"]
    bar = decision.get("bar")  # an absolute solve rate in percent, or None
    if bar is not None and ch["rate"] < bar:
        reasons.append(f"challenger solved {ch['rate']:.1f}%, below the bar of {bar:.0f}%")
    if regress_must:
        reasons.append(f"challenger regresses on must-pass task(s): {', '.join(regress_must)}")
    if gap <= -thr:
        return "keep", [f"incumbent solves {-gap:.1f} points more (threshold {thr:.1f})"] + reasons
    if max_possible < thr:
        return "ceiling", [f"the largest gap this run could show is {max_possible:.1f} points, below the "
                           f"{thr:.1f}-point threshold"] + reasons
    if gap >= thr:
        gain = decision.get("min_gain", 0)
        if gap < gain:
            return "not_enough", [f"gap {gap:.1f} points clears noise ({thr:.1f}) but not the decision file's gain of {gain}"] + reasons
        if reasons:
            return "keep", reasons
        return "switch", [f"challenger solves {gap:.1f} points more (threshold {thr:.1f}, gain needed {gain})"]
    return "not_enough", [f"gap {gap:+.1f} points is inside the {thr:.1f}-point threshold"] + reasons


def build(rows, decision, pins, task_set_hash, date):
    """rows: scored and unscored result rows. decision: incumbent, challengers, must_pass, bar, min_gain.
    pins: {arm: {model, effort, harness, harness_version, access}}."""
    by = defaultdict(list)
    unscored = defaultdict(int)
    for r in rows:
        if r.get("scored", True):
            by[r["arm"]].append(r)
        else:
            unscored[r["arm"]] += 1
    inc = decision["incumbent"]
    challengers = decision["challengers"]
    # Every arm in the decision is listed, including one whose attempts all failed to run (unscored only).
    stats = {a: arm_stats(by.get(a, [])) for a in [inc, *challengers, *[a for a in by if a not in [inc, *challengers]]]}
    m = len(challengers)
    out = {"date": date, "task_set_hash": task_set_hash, "pins": pins, "decision": decision,
           "arms": {a: {k: v for k, v in s.items() if k not in ("tasks", "pass")} | {"unscored": unscored.get(a, 0)}
                    for a, s in stats.items()},
           "comparisons": {}}
    for ch in challengers:
        v, why = verdict(stats.get(inc, arm_stats([])), stats.get(ch, arm_stats([])), decision, m)
        out["comparisons"][ch] = {"verdict": v, "sentence": VERDICT_TEXT[v], "reasons": why,
                                  "threshold_points": round(gap_threshold(max(stats.get(inc, {}).get("attempts", 1), 1),
                                                                          max(stats.get(ch, {}).get("attempts", 1), 1), m), 1),
                                  "cells": cells(stats.get(inc, arm_stats([])), stats.get(ch, arm_stats([])))}
    out["fingerprint"] = fingerprint(pins, task_set_hash)
    return out


def fingerprint(pins, task_set_hash):
    blob = json.dumps({"pins": pins, "tasks": task_set_hash}, sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def stale(receipt, pins, task_set_hash):
    """A receipt is stale when any arm's model, effort, harness, harness version, or access route changed, or the
    task set changed. Returns the reasons (empty when it still holds)."""
    why = []
    if receipt["task_set_hash"] != task_set_hash:
        why.append("the task set changed")
    for arm, p in receipt["pins"].items():
        cur = pins.get(arm)
        if cur is None:
            why.append(f"{arm} is no longer configured")
            continue
        for k in ("model", "effort", "harness", "harness_version", "access"):
            if p.get(k) != cur.get(k):
                why.append(f"{arm}: {k} changed from {p.get(k)} to {cur.get(k)}")
    return why
