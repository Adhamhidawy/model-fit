"""Put the model-fit skill and its three commands into every installed AI tool, the same way for all of them.

One source (the skill and commands shipped in the package) and each tool's own place for skills and commands. The desktop
apps read the same folders as their CLIs (Claude Code, Codex, OpenCode) or a shared one (Antigravity), so one install
covers both. What was written is recorded in MODEL_FIT_HOME/installed.json, and `model-fit uninstall` removes exactly that.

  Claude Code  ~/.claude/skills/model-fit/SKILL.md, ~/.claude/commands/model-fit-*.md (they pre-approve model-fit's free, read-only commands)
  Codex        ~/.codex/skills/model-fit/SKILL.md, and each command as a skill ~/.codex/skills/model-fit-*/
  OpenCode     ~/.config/opencode/skills/model-fit/SKILL.md, ~/.config/opencode/commands/model-fit-*.md
  Antigravity  ~/.gemini/config/skills/model-fit/SKILL.md, and each command as a skill ~/.gemini/config/skills/model-fit-*/
               (Antigravity has no commands folder: a skill is its slash command)
"""
import json
import re
from pathlib import Path

from . import detect, paths

NAMES = {"claude-code": "Claude Code", "codex": "Codex", "opencode": "OpenCode", "agy": "Antigravity"}


PRE_APPROVED = ", ".join(f"Bash(model-fit {c}:*)" for c in ("doctor", "models", "mine", "results"))


def _home() -> Path:
    return Path.home()


def targets(tool: str) -> tuple:
    h = _home()
    return {"claude-code": (h / ".claude" / "skills", h / ".claude" / "commands"),
            "codex": (h / ".codex" / "skills", None),
            "opencode": (h / ".config" / "opencode" / "skills", h / ".config" / "opencode" / "commands"),
            "agy": (h / ".gemini" / "config" / "skills", None)}[tool]


def commands() -> dict:
    return {p.stem: p.read_text() for p in sorted((paths.DATA / "commands").glob("model-fit-*.md"))}


def _frontmatter(text: str) -> tuple:
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.S)
    return (m.group(1), m.group(2)) if m else ("", text)


def files_for(tool: str) -> dict:
    """{path: text} this tool gets."""
    skills, cmds = targets(tool)
    skill = (paths.DATA / "skill" / "SKILL.md").read_text()
    out = {skills / "model-fit" / "SKILL.md": skill}
    for name, text in commands().items():
        front, body = _frontmatter(text)
        if cmds is None:  # Codex and Antigravity: a command becomes a skill, with no $ARGUMENTS substitution
            body = body.replace("$ARGUMENTS", "whatever the person typed after the command")
            out[skills / name / "SKILL.md"] = f"---\nname: {name}\n{front}\n---\n{body}"
        elif tool == "claude-code":  # anything that spends, writes, or approves still asks the person
            out[cmds / f"{name}.md"] = f"---\n{front}\nallowed-tools: {PRE_APPROVED}\n---\n{body}"
        else:
            out[cmds / f"{name}.md"] = text
    return out


REPO = "https://github.com/Adhamhidawy/model-fit"
ABOUT = "Compare coding models on your own repository: each one's solves, cost, time, and tokens. Drives the model-fit command."


def plugin_files(version: str) -> dict:
    """{path in the repository: text} of the plugin that Claude Code, Codex, and Antigravity add straight from GitHub.

    The three tools read the same skills/ folder, and each has its own manifest. A command is a skill here (all three
    offer a skill as a command), with no $ARGUMENTS, which only Claude Code replaces. scripts/build_plugin.py writes
    these files; tests/test_install.py fails when they differ from the packaged skill and commands."""
    def js(d):
        return json.dumps(d, indent=2) + "\n"
    base = {"name": "model-fit", "version": version, "description": ABOUT, "author": {"name": "Adham Khaled"}, "license": "MIT"}
    out = {
        "plugin/.claude-plugin/plugin.json": js({**base, "repository": REPO}),
        "plugin/.codex-plugin/plugin.json": js({**base, "repository": REPO, "skills": "./skills/", "interface": {
            "displayName": "model-fit", "shortDescription": "Compare coding models on your own repository",
            "longDescription": ABOUT, "developerName": "Adham Khaled", "category": "Developer Tools"}}),
        "plugin/.antigravity-plugin/plugin.json": js(base),
        ".claude-plugin/marketplace.json": js({"name": "model-fit", "owner": {"name": "Adham Khaled"},
            "metadata": {"description": ABOUT, "version": version},
            "plugins": [{**base, "source": "./plugin"}]}),
        ".agents/plugins/marketplace.json": js({"name": "model-fit", "interface": {"displayName": "model-fit"},
            "plugins": [{"name": "model-fit", "source": {"source": "local", "path": "./plugin"},
                         "policy": {"installation": "AVAILABLE", "authentication": "ON_INSTALL"}, "category": "Developer Tools"}]}),
        "plugin/skills/model-fit/SKILL.md": (paths.DATA / "skill" / "SKILL.md").read_text()}
    for name, text in commands().items():
        front, body = _frontmatter(text)
        body = body.replace("$ARGUMENTS", "whatever the person typed after the command")
        out[f"plugin/skills/{name}/SKILL.md"] = f"---\nname: {name}\n{front}\n---\n{body}"
    return out


def manifest_path() -> Path:
    return paths.home() / "installed.json"


def install(tools=None) -> dict:
    found = detect.detect()
    chosen = tools or [t for t in detect.TOOLS if (found.get(t) or {}).get("installed")]
    done = json.loads(manifest_path().read_text()) if manifest_path().exists() else {}
    theirs = [str(p) for tool in chosen for p, text in files_for(tool).items()
              if p.exists() and str(p) not in done.get(tool, []) and p.read_text(errors="ignore") != text]
    if theirs:  # checked before anything is written
        raise SystemExit("model-fit didn't write these files, so it won't replace them:\n  " + "\n  ".join(theirs)
                         + "\nMove or rename them, then run model-fit install again.")
    for tool in chosen:
        written = []
        for path, text in files_for(tool).items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            written.append(str(path))
        _remove(set(done.get(tool, [])) - set(written))  # files an earlier version wrote and this one doesn't
        done[tool] = written
    manifest_path().parent.mkdir(parents=True, exist_ok=True)
    manifest_path().write_text(json.dumps(done, indent=2) + "\n")
    return {t: done[t] for t in chosen}


def _remove(files) -> list:
    gone = []
    for p in map(Path, files):
        if p.exists():
            p.unlink()
            gone.append(str(p))
        parent = p.parent
        if parent.name.startswith("model-fit") and parent.exists() and not any(parent.iterdir()):
            parent.rmdir()
    return gone


def uninstall(tools=None) -> dict:
    done = json.loads(manifest_path().read_text()) if manifest_path().exists() else {}
    removed = {}
    for tool in list(tools or done):
        removed[tool] = _remove(done.pop(tool, []))
    manifest_path().write_text(json.dumps(done, indent=2) + "\n") if done else manifest_path().unlink(missing_ok=True)
    return removed


def claude_plugin() -> bool:
    """True when the Claude Code plugin (model-fit@model-fit) is installed too: the skill would show twice."""
    p = _home() / ".claude" / "plugins" / "installed_plugins.json"
    try:
        return "model-fit@model-fit" in p.read_text()
    except OSError:
        return False
