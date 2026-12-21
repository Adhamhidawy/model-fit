"""The seal (locked-idea.md, "The seal"): static checks on a built task before any model is billed. A failed check
drops the task. Checks what model-fit can see in the task folder; the runtime half (tool calls that probe git
objects or other paths) is the classifier's suspicious_commands and outside_paths flags.

  no_history         the starting tree carries no .git folder; the image makes one fresh commit and drops its logs
  tests_not_in_tree  no hidden test file, in its fixed version, is readable in the starting tree
  no_reference_in_tree  no file of the reference fix, in its fixed version, is in the starting tree
  no_gold_lines      no line the reference adds (a distinctive one: 24+ characters, not boilerplate) appears in the
                     instruction the agent reads
  no_own_package     the lockfile does not install the repository's own package from the registry in a version published
                     on or after the fix commit's date (such a copy may contain the fix). Earlier versions pass, with
                     the dates recorded; an unknown date fails.
  no_agent_skill     no framework skill file in the tree (.claude/skills, .agents/skills, .codex/skills)
"""
import json
import re
import subprocess
from datetime import datetime
from pathlib import Path

DISTINCT = re.compile(r"[A-Za-z_]\w{3,}")


def added_lines_by_file(solve: str) -> dict[str, list[str]]:
    """Distinctive lines the reference fix adds, per file (24+ characters, two or more identifiers, not comments)."""
    m = re.search(r"<<'PATCH_EOF'\n(.*?)\nPATCH_EOF", solve, re.S)
    out, cur = {}, None
    for line in (m.group(1) if m else "").splitlines():
        h = re.match(r"^diff --git a/(\S+) b/", line)
        if h:
            cur = h.group(1)
            out.setdefault(cur, [])
        elif cur and line.startswith("+") and not line.startswith("+++"):
            s = line[1:].strip()
            if len(s) >= 24 and len(DISTINCT.findall(s)) >= 2 and not s.startswith(("//", "*", "/*", "import ", "export {")):
                out[cur].append(s)
    return out


def own_package_versions(tree: Path):
    """(name, [versions]) of the repo's own package resolved from the registry in its lockfile, or (name, [])."""
    try:
        name = json.loads((tree / "package.json").read_text()).get("name")
    except (OSError, ValueError):
        return None, []
    if not name:
        return None, []
    esc = re.escape(name)
    pats = [("pnpm-lock.yaml", rf"(?m)^\s+'?/?{esc}@(\d[\w.\-]*)'?:"),
            ("yarn.lock", rf'(?m)^"?{esc}@[^\n]*:\n\s+version "?([\d][\w.\-]*)'),
            ("package-lock.json", rf'"node_modules/{esc}"\s*:\s*\{{\s*"version"\s*:\s*"([^"]+)"')]
    found = set()
    for lock, pat in pats:
        p = tree / lock
        if p.exists():
            found.update(re.findall(pat, p.read_text(errors="ignore")))
    return name, sorted(found)


def publish_times(name: str) -> dict:
    r = subprocess.run(["npm", "view", name, "time", "--json"], capture_output=True, text=True, timeout=60)
    try:
        return json.loads(r.stdout)
    except ValueError:
        return {}


def own_package_check(tree: Path, fix_date: str | None, times=publish_times):
    name, versions = own_package_versions(tree)
    if not versions:
        return True, "not installed from the registry"
    published = times(name) if fix_date else {}
    late = [v for v in versions if not published.get(v) or not fix_date
            or datetime.fromisoformat(published[v].replace("Z", "+00:00")) >= datetime.fromisoformat(fix_date)]
    detail = ", ".join(f"{name}@{v} published {published.get(v, 'unknown')}" for v in versions) + f"; fix committed {fix_date}"
    return (not late), detail


def check(task: Path) -> dict:
    task = Path(task)
    tree = task / "environment" / "repo"
    results = {}
    df = (task / "environment" / "Dockerfile").read_text() if (task / "environment" / "Dockerfile").exists() else ""
    results["no_history"] = (not (tree / ".git").exists() and "git init" in df and "rm -rf .git/logs" in df,
                             "starting tree has .git, or the image does not make one fresh commit" )
    hidden = task / "tests" / "hidden_files"
    leaked = [str(p.relative_to(hidden)) for p in hidden.rglob("*") if p.is_file()
              and (tree / p.relative_to(hidden)).is_file()
              and (tree / p.relative_to(hidden)).read_bytes() == p.read_bytes()] if hidden.exists() else []
    results["tests_not_in_tree"] = (not leaked, f"fixed test files readable in the tree: {leaked[:5]}")
    solve = (task / "solution" / "solve.sh").read_text() if (task / "solution" / "solve.sh").exists() else ""
    by_file = added_lines_by_file(solve)
    ref_in_tree = [f for f, lines in by_file.items()
                   if lines and (tree / f).is_file() and all(l in (tree / f).read_text(errors="ignore") for l in lines)]
    results["no_reference_in_tree"] = (not ref_in_tree, f"fixed source already in the tree: {ref_in_tree[:5]}")
    added = [l for lines in by_file.values() for l in lines]
    instr = (task / "instruction.md").read_text() if (task / "instruction.md").exists() else ""
    gold = [a for a in added if a in instr]
    results["no_gold_lines"] = (not gold, f"lines from the reference fix appear in the instruction: {gold[:3]}")
    meta = (task / "task.toml").read_text() if (task / "task.toml").exists() else ""
    fix = re.search(r'^fix_commit = "(\w+)"', meta, re.M)
    src = re.search(r'^source_repo = "([^"]+)"', meta, re.M)
    fix_date = None
    if fix and src and Path(src.group(1)).exists():
        fix_date = subprocess.run(["git", "-C", src.group(1), "show", "-s", "--format=%cI", fix.group(1)],
                                  capture_output=True, text=True).stdout.strip() or None
    ok, detail = own_package_check(tree, fix_date)
    results["no_own_package"] = (ok, f"the repo's own package from the registry may contain the fix: {detail}")
    notes = {"own_package": detail}
    skills = [str(p.relative_to(tree)) for d in (".claude/skills", ".agents/skills", ".codex/skills") for p in [tree / d] if p.exists()]
    results["no_agent_skill"] = (not skills, f"skill folders in the tree: {skills}")
    failed = {k: why for k, (ok, why) in results.items() if not ok}
    return {"task": task.name, "sealed": not failed, "checks": {k: ok for k, (ok, _) in results.items()},
            "problems": failed, "notes": notes}
