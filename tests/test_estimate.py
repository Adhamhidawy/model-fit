"""Estimated cost for subscription setups, with values worked out by hand. Run: python3 -I tests/test_estimate.py

Prices (USD per 1M tokens, official sheet 2026-12-21):
  claude-haiku-5-5  input 0.10, cache write 5m 0.125 / 1h 0.20, cache read 0.01, output 0.50
  claude-opus-5-5   cache write 5m 5.00 / 1h 8.00
  gpt-6-luna        input 0.10, cached input 0.01, output 0.50
  gemini-4-neon     input 3.00, cache read 0.15, output 15.00
Hand arithmetic:
  Claude Code, Haiku (a real row: valtio run-20261217-131328): 26 x 0.10 + 17,625 (all 1h) x 0.20 + 228,481 x 0.01
      + 6,049 x 0.50 = 2.6 + 3,525 + 2,284.81 + 3,024.5 = 8,836.91 per 1M = $0.008837
  Codex, Luna (a real row: pathe run-20261217-123844): (179,577 - 167,846) x 0.10 + 167,846 x 0.01 + 1,453 x 0.50
      = 1,173.1 + 1,678.46 + 726.5 = 3,578.06 per 1M = $0.003578
  Antigravity, Neon (its docs' example usage; input is new tokens only, cache reads on top): 10,415 x 3 + 8,113 x 0.15
      + 657 x 15 = 31,245 + 1,216.95 + 9,855 = 42,316.95 per 1M = $0.042317
  Opus, 1,000 cache-write tokens: all 5m -> $0.005; all 1h -> $0.008
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
__import__("os").environ["MODEL_FIT_OFFLINE"] = "1"  # no test touches the network
__import__("os").environ["MODEL_FIT_HOME"] = __import__("tempfile").mkdtemp(prefix="mf-est-")
from model_fit import estimate  # noqa: E402

P = None  # offline: the sheet that ships with model-fit

# 1. Claude Code (real row) and the 5-minute vs 1-hour cache-write split.
haiku = {"arm": "claude-code.claude-haiku-5-5@low", "host_usage": {"input_tokens": 26, "cache_creation_input_tokens": 17625,
         "cache_read_input_tokens": 228481, "output_tokens": 6049,
         "cache_creation": {"ephemeral_1h_input_tokens": 17625, "ephemeral_5m_input_tokens": 0}}}
assert estimate.estimate(haiku, P)["usd"] == 0.008837, estimate.estimate(haiku, P)
w5 = {"arm": "claude-code.claude-opus-5-5@high", "host_usage": {"cache_creation_input_tokens": 1000,
      "cache_creation": {"ephemeral_1h_input_tokens": 0}}}
w1 = {"arm": "claude-code.claude-opus-5-5@high", "host_usage": {"cache_creation_input_tokens": 1000,
      "cache_creation": {"ephemeral_1h_input_tokens": 1000}}}
assert (estimate.estimate(w5, P)["usd"], estimate.estimate(w1, P)["usd"]) == (0.005, 0.008)

# 2. Codex (real row): cached input is part of input and priced at the cached rate.
luna = {"arm": "codex.gpt-6-luna@low", "host_usage": {"input_tokens": 179577, "cached_input_tokens": 167846,
        "output_tokens": 1453, "reasoning_output_tokens": 0}}
assert estimate.estimate(luna, P)["usd"] == 0.003578, estimate.estimate(luna, P)

# 3. Antigravity: the id carries the effort (gemini-4-neon-high) and maps to the Gemini 4 Neon price.
neon = {"arm": "agy.gemini-4-neon-high@default", "host_usage": {"input_tokens": 10415, "output_tokens": 657,
        "thinking_tokens": 616, "cache_read_tokens": 8113, "total_tokens": 11072}}
e = estimate.estimate(neon, P)
assert e["usd"] == 0.042317 and e["basis"] == "gemini-4-neon at the public list price (2026-12-21)", e

# 4. No published price -> no estimate (never $0); a charge OpenCode reports is used as it is.
miss = estimate.estimate({"arm": "codex.gpt-6-sol@low", "host_usage": {"input_tokens": 10}}, P)
assert miss == {"usd": None, "basis": "codex", "missing": "no published price for gpt-6-sol"}, miss
assert estimate.estimate({"arm": "opencode.opencode-go/glm-5.4@default", "host_cost_usd": 0.0123}, P)["usd"] == 0.0123
assert estimate.estimate({"arm": "claude-code.claude-haiku-5-5@low", "host_usage": {}}, P)["missing"] == "the tool reported no token usage"

# 5. Names: tool prefixes only for the four tools; OpenRouter names may contain dots.
assert estimate.split_arm("minimax-m3.1-flash@medium") == ("openrouter", "minimax-m3.1-flash")
assert estimate.split_arm("opencode.opencode-go/deepseek-v4.1-flash#high@default") == ("opencode", "opencode-go/deepseek-v4.1-flash#high")
print("estimate tests: 5 checks passed")
