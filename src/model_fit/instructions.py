"""Task text for mined tasks (locked-idea.md: "The prompt is text dated before the fix. The commit message stays out of
the prompt. A human approves the case. The model that drafts a prompt does so without the diff.").

  1. A linked issue opened before the fix: its title and body, verbatim.
  2. Otherwise a draft from the PR's title and description and the test files the fix adds or changes, never the fix's
     source diff or the commit message. The AI tool driving model-fit writes it, or, only when asked (--draft), a cheap
     model (DeepSeek on the user's OpenRouter key).
  3. A person approves or edits the text; approval writes instruction.md and marks the task approved, then the seal runs
     again (a draft must not quote a line of the fix).
GitHub's public API is used without a login (60 requests an hour for public repositories)."""
import json
import re
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path

from . import keys

DRAFT_PROMPT = """You write the task text for a coding agent: a bug report as a user of this library would file it.
Describe what goes wrong and what should happen instead, in the user's terms, with a short example if the material has
one. Do not describe how to fix it. Do not name internal functions, files, or tests unless the material's own problem
statement names them. Do not mention that tests exist. When the expected behaviour is an exact value, format, or message, give it
exactly: the agent can't guess it, and it will be checked. 80 to 200 words, plain text, no headings.

Material (the pull request's own description of the problem, and the test that shows the expected behaviour):
"""


def github_slug(repo: Path) -> str | None:
    url = subprocess.run(["git", "-C", str(repo), "remote", "get-url", "origin"], capture_output=True, text=True).stdout.strip()
    m = re.search(r"github\.com[:/]([\w.-]+/[\w.-]+?)(?:\.git)?$", url)
    return m.group(1) if m else None


def fetch_issue(slug: str, number: str) -> dict | None:
    r = subprocess.run(["curl", "-sS", "--max-time", "20", "-H", "Accept: application/vnd.github+json",
                        f"https://api.github.com/repos/{slug}/issues/{number}"], capture_output=True, text=True)
    try:
        d = json.loads(r.stdout)
        return {"title": d["title"], "body": d.get("body") or "", "created_at": d["created_at"],
                "is_pr": "pull_request" in d, "url": d.get("html_url")}
    except (ValueError, KeyError):
        return None


def material(repo: Path, task: Path, issues: list[str], prs: list[str]) -> dict:
    """What the instruction may be built from, in the lock's order of preference."""
    meta = (task / "task.toml").read_text()
    fix = re.search(r'^fix_commit = "(\w+)"', meta, re.M).group(1)
    fix_date = subprocess.run(["git", "-C", str(repo), "show", "-s", "--format=%cI", fix], capture_output=True, text=True).stdout.strip()
    slug = github_slug(repo)
    for n in issues:
        it = fetch_issue(slug, n) if slug else None
        if it and not it["is_pr"] and datetime.fromisoformat(it["created_at"].replace("Z", "+00:00")) < datetime.fromisoformat(fix_date):
            return {"kind": "issue", "text": f"{it['title']}\n\n{it['body']}".strip(), "source": it["url"], "fix_date": fix_date}
    pr = next((it for n in prs for it in [fetch_issue(slug, n) if slug else None] if it), None)
    tests = []
    for f in (task / "tests" / "hidden_tests.txt").read_text().splitlines():
        p = task / "tests" / "hidden_files" / f
        if p.is_file():
            tests.append(f"--- {f}\n{p.read_text(errors='ignore')[:6000]}")
    return {"kind": "draft", "pr": pr, "tests": tests, "source": pr["url"] if pr else None, "fix_date": fix_date}


def draft_source(mat: dict) -> str:
    """What a draft may use: the PR description and the new tests (never the fix's source diff or the commit message)."""
    pr = mat.get("pr")
    return (f"Pull request title: {pr['title']}\nPull request description:\n{pr['body'][:4000]}\n\n" if pr else "") + "\n\n".join(mat["tests"])


def draft(mat: dict) -> dict:
    """A draft by the cheap model from draft_source() alone."""
    key = keys.get_key()[0]
    if not key:
        raise SystemExit("no OpenRouter key: run `model-fit auth`")
    src = draft_source(mat)
    from . import registry
    m = registry.resolve(registry.cheap_model())
    body = {"model": m["id"], "messages": [{"role": "user", "content": DRAFT_PROMPT + src}], "max_tokens": 4000,
            **({"provider": {"only": [m["provider"]], "allow_fallbacks": False}} if m["provider"] else {}), "usage": {"include": True}}
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(body, f)
    r = subprocess.run(["curl", "-s", "--max-time", "300", "-H", "@-", "-H", "Content-Type: application/json",
                        "--data-binary", f"@{f.name}", "https://openrouter.ai/api/v1/chat/completions"],
                       input=f"Authorization: Bearer {key}\n", capture_output=True, text=True)
    Path(f.name).unlink()
    d = json.loads(r.stdout or "{}")
    text = (((d.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
    if not text:
        raise SystemExit(f"the draft model returned nothing: {str(d.get('error'))[:200]}")
    u = d.get("usage") or {}
    return {"text": text, "model": d.get("model"), "provider": d.get("provider"), "cost_billed": u.get("cost")}


def approve(task: Path, text: str, source: str | None, kind: str) -> None:
    """Write the approved text and mark the task approved. The test-command hint line is kept from the build."""
    instr = task / "instruction.md"
    old = instr.read_text()
    hint = old[old.index("\n\nThe code is in /app."):] if "\n\nThe code is in /app." in old else ""
    instr.write_text(text.strip() + hint)
    toml = (task / "task.toml").read_text()
    toml = re.sub(r'^instruction_status = "pending"$', 'instruction_status = "approved"', toml, flags=re.M)
    toml = toml.replace("[metadata]\n", f"[metadata]\ninstruction_source = {json.dumps(kind + (': ' + source if source else ''))}\n", 1)
    (task / "task.toml").write_text(toml)
