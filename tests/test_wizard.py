"""The wizard's refusals, through its own steps (no model calls: the price step's smoke run is a stand-in).
Run: python3 -I tests/test_wizard.py"""
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
os.environ["MODEL_FIT_DETECTED"] = str(Path(__file__).resolve().parent / "fixtures" / "detected.json")  # no real tool calls
os.environ["MODEL_FIT_HOME"] = tempfile.mkdtemp(prefix="mf-wiz-")
from model_fit import flow, runner, wizard  # noqa: E402

tmp = Path(tempfile.mkdtemp())


def answers(**kw):
    p = tmp / f"a{len(list(tmp.iterdir()))}.json"
    p.write_text(json.dumps(kw))
    return wizard.Answers(str(p))


def refused(fn, words):
    try:
        fn()
    except SystemExit as e:
        assert all(w in str(e) for w in words), str(e)
        return
    raise AssertionError("accepted")


# 1. An unlisted effort and a floating alias are refused at the model step.
refused(lambda: wizard.models_step(answers(models=["deepseek-1214@high", "deepseek-1214@low"])), ["not listed"])
refused(lambda: wizard.models_step(answers(models=["deepseek-1214@high", "or.openai/gpt-latest@default"])), ["floating"])
refused(lambda: wizard.models_step(answers(models=["deepseek-1214@high"])), ["at least two"])
assert wizard.models_step(answers(models=["deepseek-1214@high", "muse-ember-1.1@xhigh"])) == ["deepseek-1214@high", "muse-ember-1.1@xhigh"]

# 2. A projection past the cap is refused at the price step (stand-in smoke: $0.40 per episode for the paid arm).
root = Path(__file__).resolve().parent.parent / "src" / "model_fit" / "data" / "packs" / "demo"
dec = tmp / "d.json"
flow.init(dec, ["deepseek-1214@high", "claude-code.claude-haiku-5-5@low"], root,
          ["web-01-exact-payment-status", "web-02-yearly-numbering"], cap_usd=2.0, attempts=3)


def fake_runner(argv):
    out = Path(argv[argv.index("--out") + 1])
    out.mkdir(parents=True, exist_ok=True)
    arms = argv[argv.index("--arms") + 1].split(",")
    (out / "results.jsonl").write_text("".join(json.dumps({"arm": a, "task": "web-01-exact-payment-status", "attempt": 1,
                                                            "scored": True, "solved": True, "cost_billed": 0.40, "flags": []}) + "\n" for a in arms))
    return {"reconciled_with_key_usage": True}


runner.main = fake_runner
flow.runner.main = fake_runner
# $0.40 x 2 tasks x 3 attempts x 2.0 margin = $4.80 > $2.00 (the subscription arm is listed, not priced)
refused(lambda: flow.price(dec, log=lambda m: None), ["past the $2.00 cap"])
assert not dec.with_suffix(".price.json").exists(), "a refused price must not be saved"

# 3. An edited decision file is refused before the run, and a run without a price is refused.
refused(lambda: flow.run(dec, log=lambda m: None), ["price the run first"])
d = json.loads(dec.read_text())
d["plan"]["cap_usd"] = 50.0
dec.write_text(json.dumps(d))
refused(lambda: flow.run(dec, log=lambda m: None), ["edited after it was sealed"])
# 4. Typed answers (no answers file): the demo pack with spaced names, "none" lists, and a typed repo path that lists
#    its candidate commits and then asks which ones (seen 2026-12-21: a typed path used to crash the repo step).
import builtins  # noqa: E402
typed = iter(["demo", "web-02-yearly-numbering, web-04-overdue-fields"])
builtins.input = lambda prompt="": next(typed)
r, names = wizard.tasks_step(wizard.Answers(None))
assert names == ["web-02-yearly-numbering", "web-04-overdue-fields"] and r.name == "demo", names
assert wizard.split_list("a, b ,none") == ["a", "b"] and wizard.split_list("none") == [] and wizard.split_list("") == []
assert wizard.parse_commits("3") == 3 and wizard.parse_commits("4f2a91c, 8be03d7") == ["4f2a91c", "8be03d7"]
typed = iter(["demo", "web-02-yearly-numbering,not-a-task"])
refused(lambda: wizard.tasks_step(wizard.Answers(None)), ["not demo tasks: not-a-task"])
repo = tmp / "somerepo"
(repo / ".git").mkdir(parents=True)
asked = []
wizard.repotask.mine = lambda path: {"scanned": 5, "candidates": [{"sha": "4f2a91c0aaaa", "subject": "fix: a thing"}]}
def stop_after_ask(prompt=""):
    asked.append(prompt)
    if len(asked) == 1:
        return str(repo)
    raise KeyboardInterrupt  # stop once the commits question is asked; building is covered elsewhere
builtins.input = stop_after_ask
try:
    wizard.tasks_step(wizard.Answers(None))
except KeyboardInterrupt:
    pass
assert len(asked) == 2 and "Which commits?" in asked[1], asked
typed = iter([str(tmp)])
builtins.input = lambda prompt="": next(typed)
refused(lambda: wizard.tasks_step(wizard.Answers(None)), ["is not a git repository"])

print("wizard tests: 4 checks passed (unlisted effort, alias, past-cap projection, edited decision, unpriced run, typed answers)")
