"""Each installed tool's own model list, read from the tool itself. No prompt is sent and nothing is spent.

  claude-code  the initialize reply of `claude -p --input-format stream-json` (each model with its effort levels)
  codex        `codex app-server`, method model/list (each model with its reasoning efforts)
  opencode     `opencode models` (provider/model). OpenCode's variant names (effort) are not listed reliably, so any
               variant is accepted here.
  agy          `agy models` (the id carries the effort, e.g. gemini-4-neon-high)

A tool only lists the models its own version knows, so the kept copy (MODEL_FIT_HOME/detected-models.json) is dropped
after an hour, and at once when any tool was updated. MODEL_FIT_DETECTED names a JSON file to use
instead (tests).
"""
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from . import paths

TOOLS = ("claude-code", "codex", "opencode", "agy")
BINARY = {"claude-code": "claude", "codex": "codex", "opencode": "opencode", "agy": "agy"}
CACHE_SECONDS = 3600
CLAUDE_FAMILY = re.compile(r"^(Opus|Sonnet|Haiku|Fable) (\d+)(?:\.(\d+))?$")
SKIP_CODEX_EFFORTS = {"ultra", "persistent"}  # these change how Codex works (delegation, long-running), not just effort


def _jsonl(text):
    for line in text.splitlines():
        try:
            yield json.loads(line)
        except ValueError:
            continue


def claude_models() -> list:
    feed = '{"type":"control_request","request_id":"mf","request":{"subtype":"initialize"}}\n'
    p = subprocess.Popen(["claude", "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
                          "--setting-sources", "", "--strict-mcp-config", "--no-session-persistence"],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    p.stdin.write(feed)
    p.stdin.flush()
    out = []
    deadline = time.time() + 30
    for line in p.stdout:
        e = next(_jsonl(line), None)
        if e and e.get("type") == "control_response":
            for m in ((e.get("response") or {}).get("response") or {}).get("models") or []:
                mid, label = m.get("value") or "", m.get("displayName") or ""
                if mid == "default":
                    continue
                if not mid.startswith("claude-"):  # an alias such as "opus": name it by its version (checked at run time)
                    f = CLAUDE_FAMILY.match(label)
                    if not f:
                        continue
                    mid = f"claude-{f.group(1).lower()}-{f.group(2)}" + (f"-{f.group(3)}" if f.group(3) else "")
                out.append({"id": mid, "label": label, "efforts": m.get("supportedEffortLevels") or ["default"]})
            break
        if time.time() > deadline:
            break
    p.kill()
    seen, uniq = set(), []
    for m in out:
        if m["id"] not in seen:
            seen.add(m["id"])
            uniq.append(m)
    return uniq


def codex_models() -> list:
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"clientInfo": {"name": "model-fit", "version": "0"}}},
            {"jsonrpc": "2.0", "method": "initialized"}, {"jsonrpc": "2.0", "id": 2, "method": "model/list", "params": {}}]
    p = subprocess.Popen(["codex", "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    p.stdin.write("".join(json.dumps(m) + "\n" for m in msgs))
    p.stdin.flush()
    out = []
    deadline = time.time() + 30
    for line in p.stdout:
        e = next(_jsonl(line), None)
        if e and e.get("id") == 2:
            for m in (e.get("result") or {}).get("data") or []:
                eff = [x["reasoningEffort"] for x in m.get("supportedReasoningEfforts") or [] if x.get("reasoningEffort") not in SKIP_CODEX_EFFORTS]
                out.append({"id": m.get("id") or m.get("model"), "label": m.get("displayName") or m.get("id"), "efforts": eff or ["default"]})
            break
        if time.time() > deadline:
            break
    p.kill()
    return out


def opencode_models() -> list:
    r = subprocess.run(["opencode", "models"], capture_output=True, text=True, timeout=90, stdin=subprocess.DEVNULL)
    return [{"id": l.strip(), "label": l.strip(), "efforts": ["default"], "any_variant": True}
            for l in r.stdout.splitlines() if re.match(r"^[\w.-]+/[\w.:#-]+$", l.strip())]


def agy_models() -> list:
    r = subprocess.run(["agy", "models"], capture_output=True, text=True, timeout=90, stdin=subprocess.DEVNULL)
    out = []
    for l in r.stdout.splitlines():
        parts = l.split("\t")
        if len(parts) >= 2 and re.match(r"^[\w.-]+$", parts[0].strip()):
            out.append({"id": parts[0].strip(), "label": parts[1].strip(), "efforts": ["default"]})
    return out


READERS = {"claude-code": claude_models, "codex": codex_models, "opencode": opencode_models, "agy": agy_models}


def versions() -> dict:
    """What each tool's command really points at, and when that file changed: different after any update."""
    out = {}
    for tool in TOOLS:
        w = shutil.which(BINARY[tool])
        if w:
            real = os.path.realpath(w)
            out[tool] = [real, int(os.stat(real).st_mtime)]
    return out


def detect(refresh: bool = False) -> dict:
    """{tool: {"installed": bool, "models": [...], "error": str or None}} for every supported tool."""
    fixture = os.environ.get("MODEL_FIT_DETECTED")
    if fixture:
        return json.loads(Path(fixture).read_text())
    cache = paths.home() / "detected-models.json"
    try:
        if not refresh and cache.exists() and time.time() - cache.stat().st_mtime < CACHE_SECONDS:
            kept = json.loads(cache.read_text())
            if kept.get("versions") == versions():
                return kept["tools"]
    except (OSError, ValueError):
        pass  # an unreadable cache is no cache
    out, before = {}, versions()
    for tool in TOOLS:
        if not shutil.which(BINARY[tool]):
            out[tool] = {"installed": False, "models": [], "error": None}
            continue
        try:
            models = READERS[tool]()
            out[tool] = {"installed": True, "models": models, "error": None if models else "the tool listed no models (signed in?)"}
        except Exception as e:  # a tool that fails to answer is reported, never guessed
            out[tool] = {"installed": True, "models": [], "error": f"{type(e).__name__}: {e}"[:200]}
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"versions": before, "tools": out}, indent=2) + "\n")
    except OSError:
        pass
    return out


UPDATE = {"claude-code": "run `claude update`"}
NAMES = {"claude-code": "Claude Code", "codex": "Codex", "opencode": "OpenCode", "agy": "Antigravity"}


def outdated(tool: str, d: dict) -> str | None:
    """A line for the person when the tool's lab has a newer model than the tool lists."""
    from . import catalog
    new = catalog.newer_than(tool, d.get("models") or [])
    if not new:
        return None
    what = ", ".join(f"{m['name']} ({m['released']})" for m in new[:3])
    return f"{NAMES[tool]} doesn't list {what} yet. Update {NAMES[tool]}" + (f" ({UPDATE[tool]})" if tool in UPDATE else "") + " and check again."


def find(tool: str, model_id: str, detected: dict | None = None):
    d = (detected or detect()).get(tool) or {}
    return next((m for m in d.get("models", []) if m["id"] == model_id), None), d
