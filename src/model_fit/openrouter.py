"""OpenRouter's record for the key (usage, limit). The key goes to curl on stdin, never in argv."""
import json
import subprocess
import sys
import time

from . import keys


def key_info(key: str | None = None):
    key = key or keys.get_key()[0]
    if not key:
        return None
    r = subprocess.run(["curl", "-s", "--max-time", "20", "-H", "@-", "https://openrouter.ai/api/v1/key"],
                       input=f"Authorization: Bearer {key}\n", capture_output=True, text=True)
    try:
        return json.loads(r.stdout)["data"]
    except Exception as e:
        print(f"key lookup failed: {type(e).__name__}", file=sys.stderr)
        return None


def key_usage():
    d = key_info()
    try:
        return float(d["usage"])
    except Exception:
        return None


def settled_key_usage(expect_at_least, tries=12, wait=15):
    """OpenRouter's usage lags. Poll until it reaches the expected spend and stops moving, or give up."""
    last = None
    for _ in range(tries):
        u = key_usage()
        if u is not None and last is not None and abs(u - last) < 1e-9 and u + 1e-9 >= expect_at_least:
            return u
        last = u
        time.sleep(wait)
    return last
