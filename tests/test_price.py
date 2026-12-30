"""The price step's smoke reservation and the provider-error message, with values worked out by hand.

Seen 2026-12-17 (price-20261217-142643): DeepSeek's endpoint answered "Insufficient Balance" (HTTP 502), Harbor filed it
as a rate limit, and the price step said only "no scored row". Under a $0.50 cap it also could not rerun the failed smoke
attempt, because it reserved a flat $0.50 per attempt: $0.0066 spent + $0.50 > $0.50.
"""
import json
import os
import sys
import tempfile
from pathlib import Path

HOME = Path(tempfile.mkdtemp(prefix="mf-price-home-"))
os.environ["MODEL_FIT_HOME"] = str(HOME)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
__import__("os").environ["MODEL_FIT_OFFLINE"] = "1"  # no test touches the network
os.environ["MODEL_FIT_DETECTED"] = str(Path(__file__).resolve().parent / "fixtures" / "detected.json")  # no real tool calls
from model_fit import classify, flow, paths  # noqa: E402

# 1. The provider's own words, from the real log line (request ids cut). The innermost message is the provider's.
LOG = ('Retrying <unknown> in 4 seconds as it raised OpenRouterAPIError: HTTP 502: {"error":{"message":"Provider returned '
       'error","code":502,"metadata":{"raw":"{\\"error\\":{\\"message\\":\\"Insufficient Balance (request_id: 1f78-x)\\",'
       '\\"type\\":\\"insufficient_balance_error\\"}}"}}}\n') * 2
assert classify.provider_errors(LOG) == {"http": 502, "message": "Insufficient Balance", "count": 2}, classify.provider_errors(LOG)
# 2. No nested provider body: the outer message. 3. No error: nothing.
outer = 'Retrying x as it raised OpenRouterAPIError: HTTP 429: {"error":{"message":"Rate limit exceeded","code":429}}\n'
assert classify.provider_errors(outer) == {"http": 429, "message": "Rate limit exceeded", "count": 1}
assert classify.provider_errors("Submitted\n") is None

# 4. The smoke reservation is the smoke attempt's own stop: half the cap, between $0.25 and $5.
#    With several paid models it is at most each one's share of the cap, so all of them can start.
assert (flow.smoke_limit(0.5), flow.smoke_limit(1.0), flow.smoke_limit(20)) == (0.25, 0.5, 5.0)
assert (flow.smoke_limit(0.10), flow.smoke_limit(0.9, 3)) == (0.10, 0.3)
#    A run's per-attempt limit: twice the worst case ($0.28 -> $0.56), but under a $0.50 cap with $0.20 projected (so $0.10
#    expected) it shrinks to the $0.40 left; never below the worst case, never above the cap.
assert flow.attempt_limit({"a": 0.28}) == 0.56 and flow.attempt_limit({"a": 0.28}, 0.5, 0.2) == 0.4
assert flow.attempt_limit({"a": 0.28}, 0.5, 0.5) == 0.28 and flow.attempt_limit({"a": 0.28}, 5.0, 1.0) == 0.56

# 5. flow.price under a $0.50 cap: each paid arm is reserved $0.25, so after one $0.0066 smoke attempt a rerun still
#    fits ($0.0066 + $0.25 <= $0.50). A failed arm is reported with the provider's words.
dec = HOME / "d.json"
flow.init(dec, ["deepseek-1214@high", "minimax-m3.1-flash@medium"], paths.packs_dir() / "demo",
          ["web-02-yearly-numbering", "web-04-overdue-fields"], cap_usd=0.5, attempts=1)
seen = {}


def fake_runner(fail_deepseek):
    def main(argv):
        seen["argv"] = argv
        out = Path(argv[argv.index("--out") + 1])
        out.mkdir(parents=True, exist_ok=True)
        ok = {"arm": "minimax-m3.1-flash@medium", "task": "web-02-yearly-numbering", "class": "solved", "scored": True,
              "solved": True, "cost_billed": 0.0066, "flags": []}
        ds = {"arm": "deepseek-1214@high", "task": "web-02-yearly-numbering", "class": "solved", "scored": True,
              "solved": True, "cost_billed": 0.0071, "flags": []}
        err = {"arm": "deepseek-1214@high", "task": "web-02-yearly-numbering", "class": "infra_error", "scored": False,
               "solved": False, "harbor_exception": "ApiRateLimitError",
               "flags": [{"provider_error": {"http": 502, "message": "Insufficient Balance", "count": 2}}]}
        (out / "results.jsonl").write_text(json.dumps(ok) + "\n" + ("" if fail_deepseek else json.dumps(ds) + "\n"))
        (out / "errors.jsonl").write_text(json.dumps(err) + "\n" if fail_deepseek else "")
        return {}
    return main


flow.runner.main = fake_runner(fail_deepseek=True)
try:
    flow.price(dec, log=lambda *a: None)
    raise AssertionError("price accepted a smoke run with no scored row for an arm")
except SystemExit as e:
    msg = str(e)
    assert "deepseek-1214@high: the provider answered HTTP 502: Insufficient Balance" in msg, msg
argv = seen["argv"]
high = dict(x.split("=") for x in argv[argv.index("--high-end") + 1].split(","))
assert high == {"deepseek-1214@high": "0.25", "minimax-m3.1-flash@medium": "0.25"}, high
assert argv[argv.index("--attempt-cost-limit") + 1] == "0.25"
assert 0.0066 + float(high["deepseek-1214@high"]) <= 0.5  # the rerun fits under the cap

# 6. Both arms scored: the projection is smoke x 2 tasks x 1 attempt x 2 margin = 0.0071*4 + 0.0066*4 = 0.0548.
flow.runner.main = fake_runner(fail_deepseek=False)
rec = flow.price(dec, log=lambda *a: None)
assert abs(rec["projection"]["total"] - 0.0548) < 1e-9, rec["projection"]

# 7. A projection past the cap ($4.80 against $2.00) is refused and not saved; an edited plan is refused before the run.
#    $0.40 x 2 tasks x 3 attempts x 2 = $4.80; the model on the person's own plan is listed, not priced.
dec2 = HOME / "d2.json"
flow.init(dec2, ["deepseek-1214@high", "claude-code.claude-haiku-5-5@low"], paths.packs_dir() / "demo",
          ["web-01-exact-payment-status", "web-02-yearly-numbering"], cap_usd=2.0, attempts=3)


def costly(argv):
    out = Path(argv[argv.index("--out") + 1])
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.jsonl").write_text(json.dumps({"arm": "deepseek-1214@high", "task": "web-01-exact-payment-status",
                                                   "scored": True, "solved": True, "cost_billed": 0.40, "flags": []}) + "\n")


def refused(fn, words):
    try:
        fn()
    except SystemExit as e:
        assert words in str(e), str(e)
        return
    raise AssertionError(f"accepted; expected: {words}")


flow.runner.main = costly
refused(lambda: flow.price(dec2, log=lambda m: None), "past the $2.00 cap")
assert not dec2.with_suffix(".price.json").exists()
refused(lambda: flow.run(dec2, log=lambda m: None), "price the run first")
refused(lambda: flow.run(dec, run_id="nope", log=lambda m: None, resume=True), "nothing to resume")
#    Ctrl-C during a run says how to continue it.
def interrupted(argv):
    raise KeyboardInterrupt
flow.runner.main = interrupted
refused(lambda: flow.run(dec, run_id="r9", log=lambda m: None), "--run-id r9 --resume")
d = json.loads(dec2.read_text())
d["plan"]["cap_usd"] = 50.0
dec2.write_text(json.dumps(d))
refused(lambda: flow.price(dec2, log=lambda m: None), "edited after it was sealed")

print("price tests: 7 checks passed")
