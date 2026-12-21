"""The OpenRouter key: stored in the macOS keychain, never printed, never written to a file.

Lookup order: the OPENROUTER_API_KEY environment variable (for CI or a user who prefers it), then the
keychain item (service "model-fit", account "openrouter"). The key reaches `security` on stdin, never in argv,
so it does not show in the process list.
"""
import os
import subprocess

SERVICE = os.environ.get("MODEL_FIT_KEYCHAIN_SERVICE", "model-fit")
ACCOUNT = "openrouter"
_SAFE = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_.")


def from_keychain() -> str | None:
    r = subprocess.run(["security", "find-generic-password", "-s", SERVICE, "-a", ACCOUNT, "-w"],
                       capture_output=True, text=True)
    return r.stdout.strip() or None if r.returncode == 0 else None


def get_key() -> tuple[str | None, str]:
    """The key and where it came from ("environment", "keychain", or "none")."""
    env = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if env:
        return env, "environment"
    k = from_keychain()
    return (k, "keychain") if k else (None, "none")


def store(key: str) -> None:
    key = key.strip()
    if not key or not set(key) <= _SAFE:
        raise SystemExit("that does not look like an API key (empty, or it has spaces or quote characters); nothing stored")
    r = subprocess.run(["security", "-i"], input=f'add-generic-password -U -s "{SERVICE}" -a "{ACCOUNT}" -w "{key}"\n',
                       capture_output=True, text=True)
    if r.returncode != 0 or from_keychain() != key:
        raise SystemExit("the keychain did not accept the key (security exited "
                         f"{r.returncode}); nothing stored")


def delete() -> bool:
    r = subprocess.run(["security", "delete-generic-password", "-s", SERVICE, "-a", ACCOUNT],
                       capture_output=True, text=True)
    return r.returncode == 0


def leak_check(folders, key: str | None) -> str:
    """Count files under the folders that contain the key. Prints counts only, never the key."""
    if not key:
        return "key leak check: no key to check against"
    hits = 0
    needle = key.encode()
    for folder in folders:
        for root, _dirs, files in os.walk(folder):
            for name in files:
                try:
                    with open(os.path.join(root, name), "rb") as f:
                        if needle in f.read():
                            hits += 1
                except OSError:
                    continue
    return f"key leak check: {hits} file(s) contain the key"
