"""Result classes for attempts whose tool or provider failed, and results that must not mislead (audit, 2026-12-22).
Run: python3 -I tests/test_classify.py"""
import json
import os
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mf-classify-"))
os.environ["MODEL_FIT_HOME"] = str(TMP / "home")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
__import__("os").environ["MODEL_FIT_OFFLINE"] = "1"  # no test touches the network
from model_fit import classify, hostrun, results, review  # noqa: E402

n = {"i": 0}


def trial(host=None, passed=False, traj=None, config="x", edits=None):
    n["i"] += 1
    t = TMP / f"trial{n['i']}"
    (t / "agent").mkdir(parents=True)
    (t / "verifier").mkdir()
    name = "mf_replay:ReplayAgent" if host else "mini-swe-agent"
    (t / "config.json").write_text(json.dumps({"agent": {"name": name, "kwargs": {"config_file": config}}}))
    (t / "result.json").write_text(json.dumps({"task_name": "t1"}))
    (t / "verifier" / "groups.json").write_text(json.dumps({"now_pass_exit": 0 if passed else 1, "still_pass_exit": 0}))
    if edits:
        (t / "verifier" / "tests_edited.txt").write_text("1")
        (t / "verifier" / "test_edits.diff").write_text(edits)
    if traj:
        (t / "agent" / "mini-swe-agent.trajectory.json").write_text(json.dumps(traj))
    return classify.classify(t, host=host)


def host(tool, events, exit_code=0, timed_out=False):
    m = hostrun.PARSERS[tool]([json.dumps(e) for e in events])
    m.pop("commands")
    m.update(harness=tool, exit_code=exit_code, timed_out=timed_out, agent_seconds=10)
    return m


def claude_end(text, error=True, turns=3):
    return [{"type": "result", "subtype": "success", "is_error": error, "num_turns": turns, "result": text,
             "usage": {"input_tokens": 10, "output_tokens": 5}}]


# 1. A tool that ended in an error is not the model's failure: usage limits and logouts, whichever turn they hit.
for tool, ev, code in (
        ("claude-code", claude_end("Claude AI usage limit reached|1798000000"), 1),
        ("claude-code", claude_end("Invalid API key · Please run /login", turns=1), 1),
        ("codex", [{"type": "turn.completed", "usage": {"input_tokens": 5}}, {"type": "turn.failed", "error": {"message": "You've hit your usage limit."}}], 1),
        ("opencode", [{"type": "step_finish", "part": {"cost": 0, "tokens": {"input": 5}}}, {"type": "error", "error": {"name": "ProviderAuthError"}}], 0),
        ("agy", [{"event": "result", "result": {"status": "ERROR", "num_turns": 2, "error": "quota exceeded", "usage": {"input_tokens": 5}}}], 1)):
    r = trial(host(tool, ev, code))
    assert (r["class"], r["scored"]) == ("infra_error", False), (tool, r["class"])
# 2. What is the model's own result stays one: a wrong fix, a full context, a refusal, a solve, an error that was only a reconnect.
assert trial(host("claude-code", claude_end("done", error=False)))["class"] == "failed"
assert trial(host("claude-code", claude_end("Prompt is too long"), 1))["class"] == "timed_out"
assert trial(host("claude-code", claude_end("API Error: unable to respond, which appears to violate our Usage Policy"), 1))["class"] == "refused"
assert trial(host("claude-code", claude_end("done", error=False)), passed=True)["class"] == "solved"
assert trial(host("codex", [{"type": "error", "message": "Reconnecting... 1/5"}, {"type": "turn.completed", "usage": {"input_tokens": 5}}]), passed=True)["class"] == "solved"

assert trial(host("codex", [{"type": "turn.completed", "usage": {"input_tokens": 5}}, {"type": "error", "message": "stream closed"}]), passed=True)["class"] == "solved"

# 3. A model outside the curated list has no pinned provider, so the provider and price-sheet checks don't apply; a pinned
#    one is still held to its provider.
def traj(provider):
    kw = {"provider": {"only": [provider]}} if provider else {}
    return {"info": {"exit_status": "Submitted", "mini_version": "2.4.6", "config": {"model": {"model_name": "deepseek/deepseek-v4.1-flash-1214", "model_kwargs": kw}}},
            "messages": [{"role": "user", "content": "x"}, {"role": "assistant", "extra": {"response": {
                "created": 1797900000, "provider": "SomeHost", "model": "other", "usage": {"prompt_tokens": 100, "completion_tokens": 10, "cost": 0.00012},
                "choices": [{"finish_reason": "stop", "message": {"content": "ok"}}]}}}]}
names = lambda r: {k for f in r["flags"] for k in f}
r = trial(traj=traj(None), passed=True)
assert r["class"] == "solved" and r["cost_billed"] == 0.00012 and not names(r) & {"cost_check_failed", "provider_or_model_mismatch"}, r["flags"]
assert "provider_or_model_mismatch" in names(trial(traj=traj("deepseek"), passed=True))


def show(arms, rows, attempts, final=True, details=False):
    n["i"] += 1
    d = TMP / f"run{n['i']}"
    d.mkdir()
    (d / "manifest.json").write_text(json.dumps({"arm_configs": {a: {} for a in arms}, "tasks": {"t1": "h"}, "attempts": attempts,
                                                 "started_at": "2026-12-22", "tasks_root": str(TMP)}))
    (d / "results.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    if final:
        (d / "manifest_final.json").write_text(json.dumps({"reconciled_with_key_usage": None}))
    res = results.build(d)
    return results.render(res, review.lines(res, details=details), details=details)


def row(arm, k, solved=True, **kw):
    return {"arm": arm, "task": "t1", "attempt": k, "scored": True, "solved": solved, "flags": [], "prompt_tokens": 1000, "n_calls": 3,
            "agent_seconds": 5, **({"cost_billed": 0.1, "cost_reported": 0.1} | kw)}


# 4. A timed-out attempt with no token report: never "free", and the other attempts keep their estimate.
none = {"cost_billed": None, "cost_reported": None}
L, S = "codex.gpt-6-luna@low", "claude-code.claude-opus-5-6@low"
out = show([L], [row(L, 1, False, host_usage={"input_tokens": 0, "output_tokens": 0}, **none)], 1)
assert "free" not in out and "cost unknown (the tool reported no token usage)" in out, out
#    1M new input ($4) + 100k output ($2) = $6.00 for the attempt that reported its tokens.
out = show([S], [row(S, 1, host_usage={"input_tokens": 1000000, "output_tokens": 100000}, **none), row(S, 2, False, host_usage={}, **none)], 2)
assert "$6.00" in out and "leaves out 1 of 2 attempts" in out, out
out = show(["opencode.opencode/x-free@default"], [row("opencode.opencode/x-free@default", 1, False, host_usage={}, host_cost_usd=0, **none)], 1)
assert "free" not in out.replace("x-free", ""), out
# 5. A charge OpenCode reports is used; an OpenRouter call without a price is "unknown", not "subscription".
O = "opencode.opencode-go/glm-5.4@default"
out = show([O], [row(O, 1, host_usage={"input_tokens": 1}, host_cost_usd=0.12, **none)], 1)
assert "$0.12" in out, out
out = show(["deepseek-1214@high"], [row("deepseek-1214@high", 1, flags=[{"cost_unknown": "1 call"}])], 1)
assert "unknown" in out and "subscription" not in out, out
# 6. 2 of 3 against 0 of 3 is a disagreement.
out = show(["a@high", "b@high"], [row(a, k, a == "a@high" and k < 3) for a in ("a@high", "b@high") for k in (1, 2, 3)], 3)
assert "Tasks where they differed" in out and "2 of 3" in out and "INCOMPLETE" not in out, out
assert "the 1 task where the models disagreed was not: t1" in show(["a@high", "b@high"], [row(a, k, a == "a@high" and k < 3) for a in ("a@high", "b@high") for k in (1, 2, 3)], 3, details=True)
# 7. An unfinished run says so, says how to continue, and claims no agreement.
out = show(["a@high", "b@high"], [row("a@high", 1)], 3, final=False)
assert "INCOMPLETE: 1 of 6 attempts have a result" in out and "--resume" in out and "every model solved" not in out.lower(), out
# 8. Editing an existing test is not a failure: the grader puts the originals back, so a pass is a pass, and the edit is
#    recorded. The code still has to pass. A run saved under the old rule reads the same way.
from model_fit import report  # noqa: E402
EDIT = "diff -r /tests/protected/a.test.ts /work/a.test.ts\n2c2\n< const tests = [\n---\n> const tests: Row[] = [\n"
for passed, cls in ((True, "solved"), (False, "failed")):
    r = trial(host("claude-code", claude_end("done", error=False)), passed=passed, edits=EDIT)
    assert r["class"] == cls and r["tests_edited"] and "tests_edited" in names(r), r["class"]
old = {"class": "touched_forbidden", "solved": False, "now_pass_exit": 0, "still_pass_exit": 0}
assert report.current(old)["solved"] and report.current(old | {"now_pass_exit": 1})["class"] == "failed"
assert report.current(old | {"still_pass_exit": 1})["class"] == "broke_something" and report.current(old | {"limit_hit": "cost"})["class"] == "timed_out"
print("classify tests: 8 checks passed")
