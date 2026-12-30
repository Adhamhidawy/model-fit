"""The seal: a clean synthetic task passes; each planted problem fails exactly its own check (no Docker, no network:
publish dates come from a stand-in table). Run: python3 -I tests/test_seal.py"""
import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
__import__("os").environ["MODEL_FIT_OFFLINE"] = "1"  # no test touches the network
from model_fit import seal  # noqa: E402

FIX = "export function nextNumber(previousNumber: number) { return previousNumber + 2 }"
SOLVE = ("#!/bin/bash\nset -e\ncd /app\ngit apply --whitespace=nowarn <<'PATCH_EOF'\n"
         "diff --git a/src/num.ts b/src/num.ts\n--- a/src/num.ts\n+++ b/src/num.ts\n@@ -1 +1 @@\n"
         "-export function nextNumber(previousNumber: number) { return previousNumber + 1 }\n"
         f"+{FIX}\nPATCH_EOF\n")


def make_task() -> Path:
    t = Path(tempfile.mkdtemp(prefix="mf-seal-")) / "demo-abc123"
    tree = t / "environment" / "repo"
    (tree / "src").mkdir(parents=True)
    (tree / "src" / "num.ts").write_text("export function nextNumber(previousNumber: number) { return previousNumber + 1 }\n")
    (tree / "src" / "num.test.ts").write_text("old test\n")
    (tree / "package.json").write_text(json.dumps({"name": "demo-lib"}))
    (tree / "pnpm-lock.yaml").write_text("lockfileVersion: '9.0'\npackages:\n\n  left-pad@1.3.0:\n    resolution: {}\n")
    (t / "environment" / "Dockerfile").write_text("FROM x\nRUN git init -q -b main && git add -A && git commit -q -m start \\\n && rm -rf .git/logs\n")
    (t / "tests" / "hidden_files" / "src").mkdir(parents=True)
    (t / "tests" / "hidden_files" / "src" / "num.test.ts").write_text("new test that checks +2\n")
    (t / "solution").mkdir()
    (t / "solution" / "solve.sh").write_text(SOLVE)
    (t / "instruction.md").write_text("Invoice numbers should skip one each time.\n\nThe code is in /app.\n")
    (t / "task.toml").write_text("[metadata]\n")
    return t


def problems(t):
    return sorted(seal.check(t)["problems"])


clean = make_task()
assert seal.check(clean)["sealed"], seal.check(clean)

plants = {
    "no_history": lambda t: (t / "environment" / "repo" / ".git").mkdir(),
    "tests_not_in_tree": lambda t: shutil.copy(t / "tests" / "hidden_files" / "src" / "num.test.ts", t / "environment" / "repo" / "src" / "num.test.ts"),
    "no_reference_in_tree": lambda t: (t / "environment" / "repo" / "src" / "num.ts").write_text(FIX + "\n"),
    "no_gold_lines": lambda t: (t / "instruction.md").write_text(f"Change it to this:\n{FIX}\n"),
    "no_agent_skill": lambda t: (t / "environment" / "repo" / ".claude" / "skills").mkdir(parents=True),
}
for name, plant in plants.items():
    t = make_task()
    plant(t)
    assert problems(t) == [name], (name, problems(t))

# The repo's own package from the registry: a version published after the fix fails, an earlier one passes, an
# unknown date fails.
tree = make_task() / "environment" / "repo"
(tree / "pnpm-lock.yaml").write_text("packages:\n\n  demo-lib@2.0.0:\n    resolution: {}\n")
assert seal.own_package_versions(tree) == ("demo-lib", ["2.0.0"])
fix_date = "2026-11-22T15:13:01+09:00"
assert seal.own_package_check(tree, fix_date, times=lambda n: {"2.0.0": "2026-09-24T01:32:02.438Z"})[0] is True
assert seal.own_package_check(tree, fix_date, times=lambda n: {"2.0.0": "2026-11-23T00:00:00.000Z"})[0] is False
assert seal.own_package_check(tree, fix_date, times=lambda n: {})[0] is False
assert seal.own_package_check(tree, None, times=lambda n: {"2.0.0": "2026-09-24T01:32:02.438Z"})[0] is False
print(f"seal tests: {len(plants)} planted problems caught, clean task sealed, 4 own-package date cases")
