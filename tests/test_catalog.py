"""Live model lists and prices, read from a small saved copy (no network). Run: python3 -I tests/test_catalog.py

Hand arithmetic, the 9 DeepSeek attempts of a real run (2026-12-30, OpenCode Go, which reports $0): 193,453 new input x
0.15 + 964,096 cache reads x 0.003 + (15,409 output + 11,367 reasoning) x 0.60 = 29,017.95 + 2,892.29 + 16,065.6 = 47,975.84
per 1M = $0.047976
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import time
from datetime import date
from pathlib import Path

HOME = Path(tempfile.mkdtemp(prefix="mf-catalog-"))
os.environ.update(MODEL_FIT_HOME=str(HOME), MODEL_FIT_OFFLINE="1")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from model_fit import catalog, cli, detect, estimate, flow, paths, prices, registry  # noqa: E402


def m(mid, released, efforts=("high", "low"), coding=True, slug=None, out=1.0):
    return {"id": mid, "slug": slug or f"{mid}-{released.replace('-', '')}", "name": mid.split("/")[1], "released": released, "input": 0.5,
            "output": out, "efforts": list(efforts), "max_tokens": 32000, "coding": coding}


MODELS = [m("anthropic/claude-opus-5.6", "2026-12-21"), m("anthropic/claude-opus-5.5", "2026-09-21"), m("anthropic/claude-haiku-5.5", "2026-10-07"),
          m("anthropic/claude-mythos-5.2", "2026-11-09"), m("anthropic/claude-sonnet-5.6", "2026-12-21"), m("anthropic/claude-opus-5.6:batch", "2026-12-21"),
          m("deepseek/deepseek-v4.1-flash-1214", "2026-12-14"), m("tiny/one-1", "2026-12-24"), m("~anthropic/claude-latest", "2026-12-21")]


def save(models, live_prices=None):
    (HOME / "catalog").mkdir(exist_ok=True)
    (HOME / "catalog" / "openrouter.json").write_text(json.dumps({"at": time.time(), "data": {x["id"]: x for x in models}}))
    if live_prices:
        (HOME / "catalog" / "models-dev.json").write_text(json.dumps({"at": time.time(), "data": live_prices}))
    catalog._MEMORY.clear()


def refused(fn, *words):
    try:
        fn()
    except SystemExit as e:
        assert all(w in str(e) for w in words), str(e)
        return
    raise AssertionError(f"accepted; expected {words}")


day = date.today().isoformat()
(HOME / "prices").mkdir()
for mid, tags in (("anthropic/claude-opus-5.6", [("google-vertex/global", "Google"), ("anthropic", "Anthropic")]),
                  ("google/gemini-x", [("google-ai-studio/flex", "G"), ("google-vertex/global", "Google"), ("google-ai-studio", "Google AI Studio")]),
                  ("qwen/qwen-x", [("deepinfra/fp4", "DeepInfra"), ("alibaba", "Alibaba")]), ("tiny/one-1", [("deepinfra/fp4", "DeepInfra")]),
                  ("google/gemini-y", [("google-ai-studio/flex", "G"), ("google-vertex/global", "Google")]),
                  ("mistralai/m-5", [("mistral/contributor", "Mistral"), ("mistral/zdr", "Mistral")])):
    (HOME / "prices" / f"endpoints-{mid.replace('/', '_')}-{prices.datetime.now(prices.timezone.utc).date()}.json").write_text(
        json.dumps({"data": {"endpoints": [{"tag": t, "provider_name": n, "pricing": {}} for t, n in tags]}}))
save(MODELS)

# 1. Families and versions, whatever the spelling.
for a in ("claude-opus-5-6", "anthropic/claude-opus-5.6", "claude-opus-5-6-20261221"):
    assert catalog.family(a) == ("claude-opus", (5, 6)), (a, catalog.family(a))
assert catalog.family("gemini-4-neon-high") == ("gemini-neon", (4,)) and catalog.family("gpt-6.2-sol") == ("gpt-sol", (6, 2))
assert catalog.family("deepseek/deepseek-v4.1-flash-1214") == ("deepseek-flash", (4, 1))

# 2. The short list: the newest of each family, from labs with 5 or more models, inside the window; a year on, today's
#    models are gone from it instead of being shown as new.
ids = [x["id"] for x in catalog.recent(date(2026, 12, 30))]
assert ids[:2] == ["anthropic/claude-opus-5.6", "anthropic/claude-sonnet-5.6"] and "anthropic/claude-opus-5.5" not in ids, ids
assert not any(i.startswith(("tiny/", "~")) or ":" in i for i in ids) and catalog.recent(date(2027, 12, 30)) == [], ids

# 3. A tool too old to know the newest model is reported (the real case: Claude Code 2.1.353 stopped at Opus 5.5). A family
#    the tool never lists is not.
have = [{"id": "claude-opus-5-5"}, {"id": "claude-haiku-5-5"}, {"id": "claude-sonnet-5-6"}]
assert [x["id"] for x in catalog.newer_than("claude-code", have)] == ["anthropic/claude-opus-5.6"]
line = detect.outdated("claude-code", {"models": have})
assert "claude-opus-5.6 (2026-12-21)" in line and "claude update" in line, line
assert detect.outdated("claude-code", {"models": [{"id": "claude-opus-5-6"}]}) is None and detect.outdated("opencode", {"models": have}) is None

# 4. The kept tool list is dropped as soon as a tool is updated, not an hour later.
bin_ = HOME / "bin"
bin_.mkdir()
os.environ["PATH"] = f"{bin_}:/usr/bin:/bin"


def agy(model):
    (bin_ / "agy").unlink(missing_ok=True)
    (bin_ / f"agy-{model}").write_text(f"#!/bin/sh\nprintf '{model}\\tLabel\\n'\n")
    (bin_ / f"agy-{model}").chmod(0o755)
    (bin_ / "agy").symlink_to(bin_ / f"agy-{model}")


agy("gemini-4-neon-high")
assert detect.detect()["agy"]["models"][0]["id"] == "gemini-4-neon-high"
agy("gemini-5-neon-high")
assert detect.detect()["agy"]["models"][0]["id"] == "gemini-5-neon-high", "a stale list survived an update"

#    A tool that never answers is stopped at the time limit, with whatever it started.
(bin_ / "slow").write_text("#!/bin/sh\nsleep 30\n")
(bin_ / "slow").chmod(0o755)
t0 = time.time()
assert list(detect._lines([str(bin_ / "slow")], "hi\n", seconds=0.5)) == [] and time.time() - t0 < 5

# 5. OpenRouter names: the listed efforts, the dated name sent, the maker's own endpoint, the model's own output limit.
s = registry.resolve("or.anthropic/claude-opus-5.6@high")
assert (s["id"], s["effort"], s["provider"], s["price_id"]) == ("anthropic/claude-opus-5.6-20261221", "high", "anthropic", "anthropic/claude-opus-5.6"), s
assert "max_tokens: 32000" in registry.write_config("or.anthropic/claude-opus-5.6@high").read_text()
refused(lambda: registry.resolve("or.anthropic/claude-opus-5.6@ultra"), "not listed", "default, low, high")
refused(lambda: registry.resolve("or.anthropic/claude-opus-9@high"), "lists no model", "did you mean", "anthropic/claude-opus-5.6")
assert prices.maker_endpoint("mistralai/m-5") == ("mistral/zdr", "Mistral")  # never one that may use the person's code
assert prices.maker_endpoint("google/gemini-y") == ("google-vertex/global", "Google")  # never a flex or priority queue
assert prices.maker_endpoint("google/gemini-x") == ("google-ai-studio", "Google AI Studio")
assert prices.maker_endpoint("qwen/qwen-x") == ("alibaba", "Alibaba") and prices.maker_endpoint("tiny/one-1") is None

# 6. The chat's cheap model: today's while it is listed, then the newest DeepSeek Flash.
assert registry.cheap_model() == "deepseek-1214@high"
save([m("deepseek/deepseek-v5-flash", "2027-09-01"), m("deepseek/deepseek-v5-pro", "2027-10-01")])
assert registry.cheap_model() == "or.deepseek/deepseek-v5-flash@default", registry.cheap_model()

# 7. List prices. A plan that reports $0 (OpenCode Go) gets an estimate; a coding plan is priced where the model is sold; only
#    a free model, or one on this Mac, is free. The live price wins over the sheet that ships with model-fit.
c = lambda i, o, r=0: {"cost": {"input": i, "output": o, "cache_read": r}}
save(MODELS, {"opencode-go": {"deepseek-v4.1-flash": c(0.15, 0.6, 0.003), "x-free": c(0, 0)}, "opencode": {"big-pickle": c(0, 0)},
              "zai-coding-plan": {"glm-5.4": c(0, 0), "glm-9": c(0, 0)}, "openrouter": {"z-ai/glm-5.4": c(1.4, 4.4, 0.26)},
              "anthropic": {"claude-haiku-5-5": c(0.2, 1.0, 0.02), "claude-opus-7": c(3, 15, 0.3)}})
go = "opencode.opencode-go/deepseek-v4.1-flash@max"
usage = {"input_tokens": 193453, "cache_read_input_tokens": 964096, "cache_creation_input_tokens": 0, "output_tokens": 15409, "reasoning_output_tokens": 11367}
e = estimate.estimate({"arm": go, "host_cost_usd": 0.0, "host_usage": usage})
assert e["usd"] == 0.047976, e
assert estimate.estimate({"arm": go, "host_cost_usd": 0.01, "host_usage": usage})["usd"] == 0.01  # a real charge
kind = lambda arm: estimate.arm_price(arm)["kind"]
assert [kind(f"opencode.{x}@default") for x in ("opencode-go/x-free", "opencode/big-pickle", "ollama/qwen", "zai-coding-plan/glm-9", "opencode-go/new")] \
    == ["free", "free", "free", "none", "none"]
assert estimate.arm_price("opencode.zai-coding-plan/glm-5.4@high")["rates"]["output"] == 4.4
assert estimate.arm_price("claude-code.claude-haiku-5-5@low")["rates"]["input"] == 0.2 and kind("claude-code.claude-opus-7@low") == "list"
#    A finished run keeps the prices it started with.
assert estimate.estimate({"arm": go, "host_cost_usd": 0, "host_usage": {"input_tokens": 1000000}},
                         {go: {"kind": "list", "rates": {"input": 9, "output": 9, "cache_read": 0}, "basis": "then"}})["usd"] == 9

# 8. Names people read.
for arm, want in (("claude-code.claude-opus-5-6@medium", "Opus 5.6, medium (Claude Code)"), ("codex.gpt-6.2-sol@low", "GPT-6.2 Sol, low (Codex)"),
                  (go, "DeepSeek V4.1 Flash, max (OpenCode)"), ("agy.gemini-4-neon-high@default", "Gemini 4 Neon, high (Antigravity)"),
                  ("or.z-ai/glm-5.4@default", "GLM-5.4 (OpenRouter)"), ("claude-code.claude-haiku-4-5-20251001@default", "Haiku 4.5 (Claude Code)")):
    assert registry.label(arm) == want, (arm, registry.label(arm))
two = ["opencode.a/glm-5.4@high", "opencode.b/glm-5.4@high"]
assert registry.labels(two) == {a: a for a in two}  # the same name twice: show the exact ones

# 9. Own-plan plans: no cap asked, nothing to price, no price file needed; a paid model still needs a cap.
os.environ["MODEL_FIT_DETECTED"] = str(Path(__file__).resolve().parent / "fixtures" / "detected.json")
demo, plan = paths.packs_dir() / "demo", HOME / "p.json"
refused(lambda: flow.init(plan, ["or.anthropic/claude-opus-5.6@high"], demo, ["web-02-yearly-numbering"]), "--cap")
out = io.StringIO()
with contextlib.redirect_stdout(out):
    assert cli.main(["init", "--models", f"claude-code.claude-haiku-5-5@low,{go}", "--tasks", "web-02-yearly-numbering,web-01-exact-payment-status", "--out", str(plan)]) == 0
    assert cli.main(["price", str(plan)]) == 0
assert "Claude Code: 6 attempts on your plan (Haiku 5.5, low)" in out.getvalue() and "Nothing to price" in out.getvalue() and "$0.00" not in out.getvalue(), out.getvalue()
seen = {}
flow.runner.main = lambda argv: seen.update(argv=argv) or (_ for _ in ()).throw(KeyboardInterrupt())
refused(lambda: flow.run(plan, run_id="r", log=lambda x: None), "Stopped")
assert seen["argv"][seen["argv"].index("--cap") + 1] == "0.0"

# 10. `model-fit models`: every list, a search, and a plain note when OpenRouter can't be reached.
def printed(*a):
    b = io.StringIO()
    with contextlib.redirect_stdout(b):
        assert cli.main(["models", *a]) == 0
    return b.getvalue()


os.environ["OPENROUTER_API_KEY"] = "dummy"
text = printed()
assert "claude-code.claude-haiku-5-5" in text and "or.anthropic/claude-opus-5.6" in text and "NOTE: Claude Code doesn't list" in text, text
assert "or.anthropic/claude-opus-5.5" in printed("opus-5.5") and "codex." not in printed("opus-5.5")
(HOME / "catalog" / "openrouter.json").unlink()
catalog._MEMORY.clear()
assert "couldn't be reached" in printed()
print("catalog tests: 10 checks passed")
