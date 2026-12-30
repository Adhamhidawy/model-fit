"""Hand-worked expected values for model_fit.reconcile (ported from Part 1's harness/tests/test_reconcile.py).
Run: python3 -I tests/test_reconcile.py"""
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
__import__("os").environ["MODEL_FIT_OFFLINE"] = "1"  # no test touches the network
os.environ["MODEL_FIT_HOME"] = "/nonexistent-model-fit-home"  # only the sheets that ship with the package
from model_fit.reconcile import price_sheet, rates, call_cost

def close(a, b): return abs(a - b) < 1e-12

# Opus @ anthropic: 1,000 fresh x $4/M + 8,000 cached x $0.20/M + 1,000 written x $5/M + 500 out x $20/M
#   = 0.004 + 0.0016 + 0.005 + 0.010 = 0.0206
p, _ = price_sheet("anthropic/claude-opus-5.5", "anthropic")
u = {"prompt_tokens": 10000, "prompt_tokens_details": {"cached_tokens": 8000, "cache_write_tokens": 1000}, "completion_tokens": 500}
c = call_cost(rates(p, 10000, datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)), u)
assert close(c, 0.0206), c

# DeepSeek @ deepseek, Monday 02:00Z is inside the 01:00-04:00 weekday window: $0.30/M in, $1.20/M out
#   1,000 in x 0.30/M + 100 out x 1.20/M = 0.0003 + 0.00012 = 0.00042
p, _ = price_sheet("deepseek/deepseek-v4.1-flash-1017", "deepseek")
u = {"prompt_tokens": 1000, "completion_tokens": 100}
c = call_cost(rates(p, 1000, datetime(2026, 12, 7, 2, 0, tzinfo=timezone.utc)), u)
assert close(c, 0.00042), c
# Same call Monday 05:00Z (outside the windows): 0.00015 + 0.00006 = 0.00021
c = call_cost(rates(p, 1000, datetime(2026, 12, 7, 5, 0, tzinfo=timezone.utc)), u)
assert close(c, 0.00021), c
# Saturday 02:00Z: weekend rate is the base rate -> 0.00021
c = call_cost(rates(p, 1000, datetime(2026, 12, 5, 2, 0, tzinfo=timezone.utc)), u)
assert close(c, 0.00021), c

# DeepSeek 1017 @ google-vertex/global (2026-12-15 sheet; no time windows), Monday 02:00Z:
#   900 fresh x 0.30/M + 100 cached x 0.006/M + 100 out x 1.20/M = 0.00027 + 0.0000006 + 0.00012 = 0.0003906
p, sheet = price_sheet("deepseek/deepseek-v4.1-flash-20261017", "google-vertex/global")
assert sheet.endswith("2026-12-15.json"), sheet
u = {"prompt_tokens": 1000, "prompt_tokens_details": {"cached_tokens": 100}, "completion_tokens": 100}
c = call_cost(rates(p, 1000, datetime(2026, 12, 7, 2, 0, tzinfo=timezone.utc)), u)
assert close(c, 0.0003906), c
# DeepSeek's own endpoint is gone from the newest sheet; the lookup falls back to the sheet that lists it
_, sheet = price_sheet("deepseek/deepseek-v4.1-flash-1017", "deepseek")
assert sheet.endswith("2026-12-07.json"), sheet

# Haiku @ anthropic, 150,000 fresh prompt tokens triggers the >=100k tier at $0.50/M -> 0.075
p, _ = price_sheet("anthropic/claude-haiku-5.5", "anthropic")
c = call_cost(rates(p, 150000, datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)), {"prompt_tokens": 150000, "completion_tokens": 0})
assert close(c, 0.075), c
print("reconcile tests: 7 passed")
