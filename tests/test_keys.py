"""Keychain round trip with a throwaway value under a separate service name (never the real key).
macOS only. Run: python3 -I tests/test_keys.py"""
import os
import platform
import subprocess
import sys
from pathlib import Path

if platform.system() != "Darwin":
    print("keys tests: skipped (not macOS)")
    sys.exit(0)
os.environ["MODEL_FIT_KEYCHAIN_SERVICE"] = "model-fit-selftest"
os.environ.pop("OPENROUTER_API_KEY", None)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
__import__("os").environ["MODEL_FIT_OFFLINE"] = "1"  # no test touches the network
from model_fit import keys  # noqa: E402

fake = "sk-or-v1-selftest-0123456789abcdef"
keys.delete()
assert keys.get_key() == (None, "none")
keys.store(fake)
assert keys.get_key() == (fake, "keychain"), "stored value did not read back"
# The value never appears in argv (the process list): `security` gets it on stdin. Record every argv during a store.
seen = []
real_run = subprocess.run
keys.subprocess.run = lambda cmd, *a, **k: (seen.append(list(cmd)), real_run(cmd, *a, **k))[1]
keys.store(fake)
keys.subprocess.run = real_run
assert seen and all(fake not in " ".join(c) for c in seen), "the key appeared in a command line"
assert any(c == ["security", "-i"] for c in seen)
for bad in ("", "has space", 'quote"'):
    try:
        keys.store(bad)
        raise AssertionError(f"{bad!r} was accepted")
    except SystemExit:
        pass
assert keys.get_key() == (fake, "keychain"), "a rejected value must not replace the stored key"
os.environ["OPENROUTER_API_KEY"] = "sk-or-v1-from-env"
assert keys.get_key() == ("sk-or-v1-from-env", "environment"), "the environment variable wins"
os.environ.pop("OPENROUTER_API_KEY")
assert keys.delete() and keys.get_key() == (None, "none")
r = subprocess.run(["security", "find-generic-password", "-s", "model-fit-selftest"], capture_output=True)
assert r.returncode != 0, "the self-test item was not removed"
print("keys tests: 5 checks passed")
