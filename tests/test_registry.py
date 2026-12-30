"""Effort table: arm names resolve, refusals hold, URLs parse, and a generated config matches Part 1's hand-written one.
Run: python3 -I tests/test_registry.py"""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
__import__("os").environ["MODEL_FIT_OFFLINE"] = "1"  # no test touches the network
os.environ["MODEL_FIT_DETECTED"] = str(Path(__file__).resolve().parent / "fixtures" / "detected.json")  # no real tool calls
os.environ["MODEL_FIT_HOME"] = tempfile.mkdtemp(prefix="mf-reg-")
# A user-level row with a candidate level that no probe has checked yet (rows in MODEL_FIT_HOME/models.json win).
import json  # noqa: E402
Path(os.environ["MODEL_FIT_HOME"], "models.json").write_text(json.dumps({"openrouter": [
    {"key": "new-model", "label": "New Model", "tier": "mid", "id": "x/new-model-20261201", "price_id": "x/new-model",
     "provider": "x", "provider_name": "X", "served": "x/new-model", "efforts": [], "candidate_efforts": ["low", "high"],
     "default": "high", "checked": None, "evidence": None}]}))
from model_fit import registry  # noqa: E402


def refused(arm, words):
    try:
        registry.resolve(arm)
    except SystemExit as e:
        assert all(w in str(e) for w in words), (arm, str(e))
        return
    raise AssertionError(f"{arm} was accepted")


# 1. Valid arms of each kind.
assert registry.resolve("deepseek-1214@high")["provider"] == "deepseek"
assert registry.resolve("claude-code.claude-haiku-5-5@low")["kind"] == "host"
assert registry.resolve("or.qwen/qwen3.8-flash-next@default")["effort"] is None  # no list to check it against: default only

# 2. Refusals: an unlisted level, a candidate level not yet checked, a floating alias, an unknown model, and a
#    non-default effort on an uncurated model.
refused("deepseek-1214@low", ["not listed", "allowed: high, max"])
refused("new-model@high", ["not yet checked", "probe-efforts"])
refused("or.openai/gpt-latest@default", ["floating"])
refused("deepseek-latest@high", ["floating"])
refused("nosuch@high", ["no model named", "or.<id>@<effort>"])
refused("or.qwen/qwen3.8-flash-next@high", ["not listed", "allowed: default"])
refused("codex.gpt-6-luna@ultra", ["not listed"])
refused("agy.gemini-4-neon-high@default", ["not installed"])
refused("claude-code.claude-sonnet-9@low", ["lists no model"])
assert registry.resolve("opencode.opencode-go/deepseek-v4.1-flash@high")["effort"] == "high"  # OpenCode refuses unknown variants itself

# 3. Model page URLs and ids parse; junk and aliases do not.
assert registry.parse_model_input("https://openrouter.ai/deepseek/deepseek-v4.1-flash-1214") == "deepseek/deepseek-v4.1-flash-1214"
assert registry.parse_model_input("https://openrouter.ai/meta/muse-ember-1.1:free") == "meta/muse-ember-1.1:free"
assert registry.parse_model_input("openrouter.ai/x/y".replace("openrouter.ai/", "")) == "x/y"
for bad in ("not a model", "https://example.com/a/b", "openai/gpt:latest"):
    try:
        registry.parse_model_input(bad)
        raise AssertionError(f"{bad} parsed")
    except SystemExit:
        pass

# 4. The generated config for opus-5.5@high has the same settings as Part 1's O2-opus-high.yaml (comments aside).
part1 = """model:
  model_class: openrouter
  model_name: anthropic/claude-opus-5.5-20260921
  cost_tracking: ignore_errors
  set_cache_control: default_end
  model_kwargs:
    max_tokens: 64000
    provider:
      only: ["anthropic"]
      allow_fallbacks: false
    reasoning:
      effort: high
agent:
  step_limit: 100
environment:
  env:
    OPENROUTER_API_KEY: ""
"""
gen = registry.write_config("opus-5.5@high").read_text()
assert "\n".join(l for l in gen.splitlines() if not l.startswith("#")) + "\n" == part1, gen

# 5. The classifier's expectations come from the table: provider name and served id for a dated id.
assert registry.expected("openai/gpt-6.2-sol-20261117") == ("OpenAI", "openai/gpt-6.2-sol")
assert registry.expected("not/in-table") is None
# 6. Config writes are atomic: a reader racing a writer never sees an empty or partial file (seen on 2026-12-17:
#    two episodes of one run rewrote and read the same arm config at once).
import threading  # noqa: E402
target = Path(os.environ["MODEL_FIT_HOME"]) / "race.yaml"
texts = ["model:\n  model_name: a/one\n" + "x" * 4000 + "\n", "model:\n  model_name: b/two\n" + "y" * 4000 + "\n"]
target.write_text(texts[0])
bad, stop = [], threading.Event()


def writer():
    i = 0
    while not stop.is_set():
        registry._write_atomic(target, texts[i % 2])
        i += 1


def reader():
    for _ in range(3000):
        t = target.read_text()
        if t not in texts:
            bad.append(len(t))


w = threading.Thread(target=writer); w.start()
reader(); stop.set(); w.join()
assert not bad, f"{len(bad)} partial reads (lengths {bad[:5]})"
print("registry tests: 6 checks passed")
