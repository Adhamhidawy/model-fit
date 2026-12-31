"""The same install for every tool: the skill and three commands, each tool in its own place; uninstall removes exactly
what was written. Run: python3 -I tests/test_install.py"""
import json
import os
import re
import sys
import tempfile
from pathlib import Path

HOME = Path(tempfile.mkdtemp(prefix="mf-install-home-"))
os.environ["HOME"] = str(HOME)
os.environ["MODEL_FIT_HOME"] = str(HOME / ".model-fit")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
__import__("os").environ["MODEL_FIT_OFFLINE"] = "1"  # no test touches the network
fx = HOME / "detected.json"
fx.write_text(json.dumps({t: {"installed": True, "models": [], "error": None} for t in ("claude-code", "codex", "opencode", "agy")}))
os.environ["MODEL_FIT_DETECTED"] = str(fx)
from model_fit import install  # noqa: E402

res = install.install()
expect = {
    "claude-code": [".claude/skills/model-fit/SKILL.md"] + [f".claude/commands/model-fit-{c}.md" for c in ("compare", "results", "setup")],
    "codex": [".codex/skills/model-fit/SKILL.md"] + [f".codex/skills/model-fit-{c}/SKILL.md" for c in ("compare", "results", "setup")],
    "opencode": [".config/opencode/skills/model-fit/SKILL.md"] + [f".config/opencode/commands/model-fit-{c}.md" for c in ("compare", "results", "setup")],
    "agy": [".gemini/config/skills/model-fit/SKILL.md"] + [f".gemini/config/skills/model-fit-{c}/SKILL.md" for c in ("compare", "results", "setup")],
}
# 1. Every tool gets the skill and the three commands in its own place.
for tool, rel in expect.items():
    assert sorted(res[tool]) == sorted(str(HOME / r) for r in rel), (tool, res[tool])

# 2. One skill text everywhere; frontmatter is valid simple YAML (quoted values: OpenCode and Antigravity skip a file
#    whose frontmatter doesn't parse, seen with the old argument-hint line).
skill = (HOME / ".claude/skills/model-fit/SKILL.md").read_text()
for tool in expect:
    assert Path(res[tool][0]).read_text() == skill
for p in (Path(x) for paths_ in res.values() for x in paths_):
    front = re.match(r"^---\n(.*?)\n---\n", p.read_text(), re.S).group(1)
    for line in front.splitlines():
        k, v = line.split(":", 1)
        assert re.match(r"^[a-z-]+$", k) and (v.strip().startswith('"') or k in ("name", "allowed-tools") or "\n" not in v), (p, line)

# 3. Per-tool differences: Claude commands pre-approve only the free, read-only commands; Codex's and Antigravity's command skills are named
#    and carry no $ARGUMENTS; OpenCode keeps $ARGUMENTS.
cc = (HOME / ".claude/commands/model-fit-compare.md").read_text()
assert ("allowed-tools: Bash(model-fit doctor:*), Bash(model-fit models:*), Bash(model-fit mine:*), Bash(model-fit results:*)\n") in cc, cc
ag = (HOME / ".gemini/config/skills/model-fit-compare/SKILL.md").read_text()
assert ag.startswith("---\nname: model-fit-compare\n") and "$ARGUMENTS" not in ag
cx = (HOME / ".codex/skills/model-fit-compare/SKILL.md").read_text()
assert cx == ag
assert "$ARGUMENTS" in (HOME / ".config/opencode/commands/model-fit-compare.md").read_text()

#    A re-install removes files an earlier version recorded and this one no longer writes (Codex prompts, 2026-12-22).
stale = HOME / ".codex/prompts/model-fit-setup.md"
stale.parent.mkdir(parents=True)
stale.write_text("old")
rec = json.loads(install.manifest_path().read_text())
rec["codex"].append(str(stale))
install.manifest_path().write_text(json.dumps(rec))
install.install(["codex"])
assert not stale.exists() and (HOME / ".codex/skills/model-fit/SKILL.md").exists()

#    A file with the same name that model-fit didn't write is never replaced, and nothing else is written either.
mine = HOME / ".codex/skills/model-fit-results/SKILL.md"
rec = json.loads(install.manifest_path().read_text())
rec["codex"].remove(str(mine))
install.manifest_path().write_text(json.dumps(rec))
mine.write_text("my own skill")
try:
    install.install(["codex"])
    raise AssertionError("someone else's file was replaced")
except SystemExit as e:
    assert str(mine) in str(e) and mine.read_text() == "my own skill"
mine.unlink()
install.install(["codex"])

# 4. Uninstall removes exactly what was written (a file the user added next to it stays) and empty model-fit folders.
keep = HOME / ".claude/commands/my-own.md"
keep.write_text("mine")
gone = install.uninstall()
assert sum(len(v) for v in gone.values()) == 16 and keep.exists()
assert not (HOME / ".gemini/config/skills/model-fit-compare").exists() and not install.manifest_path().exists()

# 5. The plugin folder in the repository is exactly what the packaged skill and commands generate (no stale copy, no extra
#    skill). Rebuild with: python3 -I scripts/build_plugin.py
from model_fit import __version__  # noqa: E402
REPO = Path(__file__).resolve().parent.parent
want = install.plugin_files(__version__)
for rel, text in want.items():
    assert (REPO / rel).exists() and (REPO / rel).read_text() == text, f"{rel} is stale: run scripts/build_plugin.py"
have = {p.relative_to(REPO).as_posix() for p in (REPO / "plugin").rglob("*") if p.is_file() and p.name != ".DS_Store"}
assert have == {r for r in want if r.startswith("plugin/")}, have
assert all("$ARGUMENTS" not in t for t in want.values())
assert f'version = "{__version__}"' in (REPO / "pyproject.toml").read_text()
print("install tests: 5 checks passed")
