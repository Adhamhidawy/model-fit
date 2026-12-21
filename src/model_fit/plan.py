"""Price a run before it starts: one smoke episode per paid arm on one task, then a projection for the whole run
against the decision file's cap. A projection past the cap is refused. Subscription arms have no per-call bill: they
are listed, not priced. The projection is a rough guide (tasks differ in size), so it carries a margin, and the
runner's own cap still stops the run mid-way if real spend heads past it."""
import json

MARGIN = 2.0


def project(smoke_cost: dict, n_tasks: int, attempts: int, margin: float = MARGIN) -> dict:
    """smoke_cost: {arm: dollars for one smoke episode, or None for a subscription arm}."""
    per_arm, unpriced = {}, []
    for arm, c in smoke_cost.items():
        if c is None:
            unpriced.append(arm)
            continue
        per_arm[arm] = round(c * n_tasks * attempts * margin, 4)
    return {"per_arm": per_arm, "total": round(sum(per_arm.values()), 4), "episodes_per_arm": n_tasks * attempts,
            "margin": margin, "unpriced_subscription_arms": unpriced}


def check_cap(projection: dict, cap: float):
    if projection["total"] > cap:
        raise SystemExit(f"projected ${projection['total']:.2f} (with a {projection['margin']:g}x margin) is past the "
                         f"${cap:.2f} cap: run fewer tasks, attempts, or arms, or write a new decision file with a higher cap")
    return True


def high_end(smoke_cost: dict, factor: float = 4.0, floor: float = 0.05) -> dict:
    """The runner's per-episode worst case for its cap check: a multiple of the smoke episode."""
    return {arm: (0.0 if c is None else max(floor, round(c * factor, 4))) for arm, c in smoke_cost.items()}


def smoke_costs_from_rows(rows) -> dict:
    out = {}
    for r in rows:
        if any("cost_unknown" in f for f in r.get("flags", [])) and r.get("cost_billed") is None:
            out[r["arm"]] = None
        else:
            out[r["arm"]] = (out.get(r["arm"]) or 0) + (r.get("cost_billed") or 0)
    return out


def describe(projection: dict) -> str:
    n = projection["episodes_per_arm"]
    lines = [f"Projected spend: ${projection['total']:.2f} for {n} attempt{'s' * (n != 1)} per model "
             f"(one smoke attempt per paid model x {projection['margin']:g} margin; tasks differ in size)"]
    for arm, c in projection["per_arm"].items():
        lines.append(f"  {arm}: about ${c:.2f}")
    for arm in projection["unpriced_subscription_arms"]:
        lines.append(f"  {arm}: {n} attempt{'s' * (n != 1)} on your own plan (no per-call bill; an estimated cost at list "
                     "price is shown after the run)")
    return "\n".join(lines)
