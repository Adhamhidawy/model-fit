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
fx = HOME / "detected.json"
fx.write_text(json.dumps({t: {"installed": True, "models": [], "error": None} for t in ("claude-code", "codex", "opencode", "agy")}))
os.environ["MODEL_FIT_DETECTED"] = str(fx)
from model_fit import install  # noqa: E402

res = install.install()
expect = {
    "claude-code": [".claude/skills/model-fit/SKILL.md"] + [f".claude/commands/model-fit-{c}.md" for c in ("compare", "results", "setup")],
    "codex": [".codex/skills/model-fit/SKILL.md"] + [f".codex/prompts/model-fit-{c}.md" for c in ("compare", "results", "setup")],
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

# 3. Per-tool differences: Claude commands pre-approve model-fit only; Antigravity's command skills are named and carry
#    no $ARGUMENTS (it documents no substitution); OpenCode and Codex keep $ARGUMENTS.
assert "allowed-tools: Bash(model-fit:*)" in (HOME / ".claude/commands/model-fit-compare.md").read_text()
ag = (HOME / ".gemini/config/skills/model-fit-compare/SKILL.md").read_text()
assert ag.startswith("---\nname: model-fit-compare\n") and "$ARGUMENTS" not in ag
assert "$ARGUMENTS" in (HOME / ".config/opencode/commands/model-fit-compare.md").read_text()

# 4. Uninstall removes exactly what was written (a file the user added next to it stays) and empty model-fit folders.
keep = HOME / ".claude/commands/my-own.md"
keep.write_text("mine")
gone = install.uninstall()
assert sum(len(v) for v in gone.values()) == 16 and keep.exists()
assert not (HOME / ".gemini/config/skills/model-fit-compare").exists() and not install.manifest_path().exists()
print("install tests: 4 checks passed")
