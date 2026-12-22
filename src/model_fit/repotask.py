"""Tasks from a repository's own history (history replay), with no hand-written settings.

mine()    lists recent commits that changed both source and test files: each is a candidate task. No model calls.
detect()  reads the starting commit's own files: package manager and version, install command, test runner,
          vitest projects, Node version, config files to protect. It proposes candidate test commands.
build()   writes a Harbor task: the parent commit as one fresh tree (no history), the commit's test files as the
          hidden tests, its other changes as the reference fix. Ported from Part 1's make_repo_task.py.
probe()   tries the candidate commands inside the grader's own image, offline: the first one under which the
          reference fix passes the hidden tests and the starting code fails them (tests running, not crashing)
          becomes the task's command. Part 1 needed hono's `--project main` by hand; the probe finds it.
"""
import fnmatch
import json
import re
import shlex
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import paths

CANARY = "harbor-canary GUID 7c1e2a90-5b3d-4f8e-9a61-model-fit-repo"
DEFAULT_IMAGE = "node:24.23.0-bookworm-slim"
TEST_PATTERNS = ["*.test.*", "*.spec.*", "*/__tests__/*", "*/tests/*.ts", "*/tests/*.tsx"]
RUNNABLE = re.compile(r"\.(test|spec)\.(ts|tsx|js|jsx|mjs|cjs|mts|cts)$")
SOURCE = re.compile(r"\.(ts|tsx|js|jsx|mjs|cjs|mts|cts|vue|svelte)$")
CONFIG_GLOBS = ["package.json", "pnpm-lock.yaml", "yarn.lock", "package-lock.json", "pnpm-workspace.yaml",
                "vitest.config.*", "vitest.workspace.*", "vite.config.*", "jest.config.*", "setupTests.*",
                "tsconfig*.json"]
RUNNER_OK = re.compile(r"Test Files\s+.*\b(passed|failed)\b|Tests:\s+.*\b(passed|failed)\b")
ANSI = re.compile(r"\x1b\[[0-9;]*m")
TIMEOUTS = "--testTimeout=60000 --hookTimeout=60000"


def git(repo: Path, *args, binary=False, check=True):
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=not binary)
    if check and r.returncode != 0:
        raise SystemExit(f"git {' '.join(args)} failed: {(r.stderr if not binary else r.stderr.decode())[-400:]}")
    return r.stdout


def is_test(path: str) -> bool:
    return any(fnmatch.fnmatch(path, p) or fnmatch.fnmatch("/" + path, p) for p in TEST_PATTERNS)


def links(text: str) -> dict:
    return {"prs": sorted(set(re.findall(r"\(#(\d+)\)", text))),
            "issues": sorted(set(re.findall(r"(?i)\b(?:fix(?:es|ed)?|close[sd]?|resolve[sd]?)\s+#(\d+)", text)))}


# ---------------------------------------------------------------- mine

def mine(repo: Path, limit: int = 200, max_source_files: int = 10) -> dict:
    """Recent first-parent commits whose change touches runnable tests and source files."""
    log = git(repo, "log", "--first-parent", f"-n{limit}", "--format=%H%x1f%P%x1f%aI%x1f%s%x1f%b%x1e", "HEAD")
    scanned, out, reasons = 0, [], {}
    for rec in log.split("\x1e"):
        rec = rec.strip()
        if not rec:
            continue
        sha, parents, date, subject, body = (rec.split("\x1f") + [""] * 5)[:5]
        parent = parents.split()[0] if parents.split() else None
        scanned += 1
        if not parent:
            reasons["no parent (first commit or shallow edge)"] = reasons.get("no parent (first commit or shallow edge)", 0) + 1
            continue
        changed = [l for l in git(repo, "diff", "--name-only", parent, sha, check=False).splitlines() if l]
        tests = [p for p in changed if is_test(p)]
        runnable = [p for p in tests if RUNNABLE.search(p)]
        deleted = [l for l in git(repo, "diff", "--name-only", "--diff-filter=D", parent, sha, check=False).splitlines() if is_test(l)]
        src = [p for p in changed if not is_test(p) and SOURCE.search(p)]
        why = None
        if not runnable:
            why = "no runnable test file changed"
        elif deleted:
            why = "a test file was deleted"
        elif not src:
            why = "no source file changed"
        elif len(src) > max_source_files:
            why = f"more than {max_source_files} source files changed"
        elif "package.json" not in git(repo, "ls-tree", "--name-only", parent, check=False).split():
            why = "no package.json at the parent commit"
        if why:
            reasons[why] = reasons.get(why, 0) + 1
            continue
        out.append({"sha": sha, "parent": parent, "date": date, "subject": subject.strip(),
                    "tests": runnable, "source": src, **links(subject + "\n" + body)})
    return {"repo": str(repo), "scanned": scanned, "candidates": out, "skipped": reasons}


# ---------------------------------------------------------------- detect

def _show(repo, sha, path):
    return git(repo, "show", f"{sha}:{path}", check=False)


def detect(repo: Path, start: str) -> dict:
    files = set(git(repo, "ls-tree", "-r", "--name-only", start).splitlines())
    root = {f for f in files if "/" not in f}
    pkg = json.loads(_show(repo, start, "package.json") or "{}")
    deps = {**(pkg.get("dependencies") or {}), **(pkg.get("devDependencies") or {})}
    pm_field = pkg.get("packageManager") or ""
    m = re.match(r"^(pnpm|yarn|npm)@([\w.\-+]+)", pm_field)
    if m:
        pm, pm_version = m.group(1), m.group(2).split("+")[0]
    elif "pnpm-lock.yaml" in root:
        pm, pm_version = "pnpm", None
    elif "yarn.lock" in root:
        pm, pm_version = "yarn", None
    else:
        pm, pm_version = "npm", None
    yarn_berry = pm == "yarn" and not (_show(repo, start, "yarn.lock") or "").lstrip().startswith("# THIS IS AN AUTOGENERATED FILE")
    install = {"pnpm": "pnpm install --frozen-lockfile", "npm": "npm ci --no-audit --no-fund" if "package-lock.json" in root else "npm install --no-audit --no-fund",
               "yarn": "yarn install --immutable" if yarn_berry else "yarn install --frozen-lockfile"}[pm]
    run = {"pnpm": "pnpm exec", "yarn": "yarn", "npm": "npx --no-install"}[pm]
    scripts = pkg.get("scripts") or {}
    vitest_cfgs = sorted(f for f in root if re.match(r"(vitest|vite)\.(config|workspace)\.[cm]?[jt]s$", f))
    jest_cfgs = sorted(f for f in root if re.match(r"jest\.config\.[cm]?[jt]s(on)?$", f))
    if "vitest" in deps or any(f.startswith("vitest.") for f in vitest_cfgs) or "vitest" in scripts.get("test", ""):
        runner = "vitest"
    elif "jest" in deps or jest_cfgs or "jest" in scripts.get("test", ""):
        runner = "jest"
    else:
        runner = None
    projects = []
    for f in vitest_cfgs:
        txt = _show(repo, start, f) or ""
        if "projects" in txt or "workspace" in f:
            projects += [n for n in re.findall(r"""\bname:\s*['"]([\w@./-]+)['"]""", txt) if n not in projects]
    node = None
    for f in (".nvmrc", ".node-version"):
        if f in root:
            mm = re.search(r"(\d+)", _show(repo, start, f) or "")
            node = node or (mm.group(1) if mm else None)
    node = node or (re.search(r"(\d+)", ((pkg.get("volta") or {}).get("node") or "")) or [None])[0]
    image = DEFAULT_IMAGE if node in (None, "24") else f"node:{node}-bookworm-slim"
    protect = sorted(f for f in root if any(fnmatch.fnmatch(f, g) for g in CONFIG_GLOBS))
    return {"pm": pm, "pm_version": pm_version, "install": install, "run": run, "runner": runner,
            "vitest_version": deps.get("vitest"), "projects": projects, "node_major": node, "image": image,
            "protect_config": protect, "test_scripts": {k: v for k, v in scripts.items() if "test" in k}}


def candidates(d: dict) -> list[dict]:
    """Test commands to try, simplest first. {files} is replaced by the hidden test files."""
    if d["runner"] == "vitest":
        base = f"{d['run']} vitest run {TIMEOUTS} --maxWorkers=3"
        out = []
        for workers in ("", " --minWorkers=1"):
            out.append(base + workers)
            out.append(base + workers + " --coverage.enabled=false")
            out += [base + workers + f" --project {p} --coverage.enabled=false" for p in d["projects"]]
        return [{"now": c + " {files}", "still": c.replace("--maxWorkers=3", "--retry=2 --maxWorkers=3"),
                 "rerun": c.replace("--maxWorkers=3", "--maxWorkers=1") + " {files}"} for c in out]
    if d["runner"] == "jest":
        base = f"{d['run']} jest --testTimeout=60000"
        # --runTestsByPath: jest reads a bare path as a pattern, and "(shop)" or "[id]" in one would not match itself.
        by_path = " --runTestsByPath {files}"
        return [{"now": base + " --maxWorkers=3" + by_path, "still": base + " --maxWorkers=3", "rerun": base + " --runInBand" + by_path},
                {"now": base + " --runInBand" + by_path, "still": base + " --runInBand", "rerun": base + " --runInBand" + by_path}]
    return []


# ---------------------------------------------------------------- build

AGENT_TOOLCHAIN = (
    # The same install Harbor runs per trial for mini-swe-agent, baked once so setup is an offline no-op.
    "RUN curl -LsSf https://astral.sh/uv/0.13.13/install.sh | sh \\\n"
    " && echo 'export PATH=\"$HOME/.local/bin:$PATH\"' >> /root/.bashrc \\\n"
    " && /root/.local/bin/uv python install 3.12 \\\n"
    " && /root/.local/bin/uv tool install --python 3.12 mini-swe-agent==2.4.6 --with 'litellm[mcp]==1.114.0' --with orjson==3.13.0 --with fastapi==0.168.1 --exclude-newer 2026-12-18T00:00:00Z\n"
    'ENV PATH="/root/.local/bin:$PATH"\n'
)


def pm_step(pm: str, version: str | None, berry: bool = False) -> str:
    if pm == "yarn" and (berry or (version and not version.startswith("1."))):
        # npm's "yarn" package stops at version 1; corepack fetches the rest, and keeps it for the offline test runs.
        return ("ENV COREPACK_ENABLE_DOWNLOAD_PROMPT=0\n"
                f"RUN npm install -g --force corepack --no-audit --no-fund && corepack enable && corepack prepare yarn@{version or 'stable'} --activate\n")
    if pm == "npm" and not version:
        return ""
    spec = f"{pm}@{version}" if version else f"{pm}@latest"
    if version:
        return (f'RUN if [ "$({pm} --version 2>/dev/null)" != "{version}" ]; then '
                f"npm install -g --force {spec} --no-audit --no-fund; fi\n")
    return f"RUN npm install -g --force {spec} --no-audit --no-fund\n"


def task_id(repo: Path, sha: str) -> str:
    name = re.sub(r"[^a-z0-9-]+", "-", repo.resolve().name.lower()).strip("-") or "repo"
    return f"{name}-{sha[:8]}"


def refuse_outside_links(tree: Path, tid: str):
    """A repository can hold a symbolic link to any path, and following one would copy that file into the task."""
    root = tree.resolve()
    for p in tree.rglob("*"):
        if p.is_symlink() and not p.resolve().is_relative_to(root):
            shutil.rmtree(tree.parent.parent)
            raise SystemExit(f"{tid}: {p.relative_to(tree)} is a link to a place outside the repository, so model-fit won't use this commit")


def build(repo: Path, sha: str, out_root: Path, instruction: str | None = None, cmd: dict | None = None,
          detected: dict | None = None, agent_timeout_sec: int = 1800) -> Path:
    """Write the Harbor task for one commit. `cmd` is a chosen candidate (else the first)."""
    repo = repo.resolve()
    parent = git(repo, "rev-parse", f"{sha}^").strip()
    sha = git(repo, "rev-parse", sha).strip()
    d = detected or detect(repo, parent)
    if not d["runner"]:
        raise SystemExit(f"{sha[:8]}: no vitest or jest found at the parent commit")
    cmd = cmd or candidates(d)[0]
    tid = task_id(repo, sha)
    out = out_root / tid
    if out.exists():
        shutil.rmtree(out)
    env = out / "environment"
    src_tree = env / "repo"
    src_tree.mkdir(parents=True)
    subprocess.run(["tar", "-x", "-C", str(src_tree)], input=git(repo, "archive", parent, binary=True), check=True)
    refuse_outside_links(src_tree, tid)
    changed = [l for l in git(repo, "diff", "--name-only", parent, sha).splitlines() if l]
    test_files = [p for p in changed if is_test(p)]
    runnable = [p for p in test_files if RUNNABLE.search(p)]
    src_files = [p for p in changed if not is_test(p)]
    if not runnable or not src_files:
        raise SystemExit(f"{tid}: the commit must change both runnable tests and other files")
    if any(is_test(p) for p in git(repo, "diff", "--name-only", "--diff-filter=D", parent, sha).splitlines()):
        raise SystemExit(f"{tid}: the commit deletes a test file, so the old and new tests can't be compared")
    start_tests = [p for p in git(repo, "ls-tree", "-r", "--name-only", parent).splitlines() if is_test(p)]
    (env / "Dockerfile").write_text(
        f"FROM {d['image']}\n"
        "RUN apt-get update && apt-get install -y --no-install-recommends python3 make g++ git ca-certificates curl \\\n"
        " && rm -rf /var/lib/apt/lists/*\n" + AGENT_TOOLCHAIN + pm_step(d["pm"], d["pm_version"], "--immutable" in d["install"]) +
        "WORKDIR /app\nCOPY repo/ ./\n" + f"RUN {d['install']}\n"
        "RUN git init -q -b main && git add -A && git -c user.name=dev -c user.email=dev@localhost commit -q -m 'start' \\\n"
        " && rm -rf .git/logs\n")
    hint = cmd["now"].replace(" {files}", " <test file>").replace(f" {TIMEOUTS}", "").replace(" --maxWorkers=3", "").replace(" --minWorkers=1", "")
    body = instruction.rstrip() if instruction else "MODEL-FIT: INSTRUCTION PENDING. Write or approve the task text before any run."
    (out / "instruction.md").write_text(body + f"\n\nThe code is in /app. Run tests with `{hint}`.\n")
    tests = out / "tests"
    tests.mkdir()
    shutil.copytree(src_tree, tests / "deps" / "repo", symlinks=True)
    for f in start_tests:
        dst = tests / "protected" / f
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(src_tree / f, dst)
    (tests / "protected_tests.txt").write_text("".join(f + "\n" for f in start_tests))
    for f in d["protect_config"]:
        dst = tests / "protected_config" / f
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(src_tree / f, dst)
    (tests / "protected_config.txt").write_text("".join(f + "\n" for f in d["protect_config"]))
    for f in test_files:
        dst = tests / "hidden_files" / f
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(git(repo, "show", f"{sha}:{f}", binary=True))
    (tests / "hidden_tests.txt").write_text("".join(f + "\n" for f in test_files))
    write_commands(out, cmd, runnable)
    shutil.copy(paths.DATA / "templates" / "repo" / "test.sh", tests / "test.sh")
    (tests / "Dockerfile").write_text(
        f"FROM {d['image']}\n"
        "RUN apt-get update && apt-get install -y --no-install-recommends python3 make g++ git ca-certificates rsync \\\n"
        " && rm -rf /var/lib/apt/lists/*\n" + pm_step(d["pm"], d["pm_version"], "--immutable" in d["install"]) +
        "COPY deps/repo/ /deps/work/\nWORKDIR /deps/work\n" + f"RUN {d['install']}\n"
        "COPY . /tests/\nRUN rm -rf /tests/deps && chmod +x /tests/*.sh\nWORKDIR /deps/work\n")
    sol = out / "solution"
    sol.mkdir()
    patch = git(repo, "diff", "--binary", parent, sha, "--", *src_files)
    if "PATCH_EOF" in patch:
        raise SystemExit("patch contains the heredoc marker")
    (sol / "solve.sh").write_text(f"#!/bin/bash\n# {CANARY}\n# reference solution: the commit minus its tests\nset -e\ncd /app\n"
                                  f"git apply --whitespace=nowarn <<'PATCH_EOF'\n{patch}PATCH_EOF\n")
    for p in out.rglob("*.sh"):
        p.chmod(0o755)
    meta = {"source_repo": str(repo), "start_commit": parent, "fix_commit": sha,
            "instruction_status": "approved" if instruction else "pending", "detected": json.dumps(d),
            "now_cmd": cmd["now"], "drafted_by": "model-fit commit replay"}
    (out / "task.toml").write_text(
        f'# {CANARY}\nschema_version = "1.4"\n'
        'artifacts = [{ source = "/app", exclude = ["node_modules", "dist", "coverage"] }]\n\n[metadata]\n'
        + "".join(f"{k} = {json.dumps(v)}\n" for k, v in meta.items())
        + '\n[verifier]\ntimeout_sec = 1800.0\nnetwork_mode = "no-network"\nenvironment_mode = "separate"\ncollect = []\n\n[verifier.env]\n\n'
        f'[agent]\ntimeout_sec = {agent_timeout_sec}.0\nnetwork_mode = "allowlist"\nallowed_hosts = ["openrouter.ai"]\n\n'
        '[environment]\nnetwork_mode = "public"\nbuild_timeout_sec = 2400.0\nos = "linux"\nmcp_servers = []\n\n[environment.env]\n\n[solution.env]\n')
    return out


def write_commands(task: Path, cmd: dict, runnable: list[str]):
    tests = task / "tests"
    (tests / "now_cmd.sh").write_text(f"#!/bin/bash\n# {CANARY}\ncd /deps/work\n" + cmd["now"].replace("{files}", " ".join(map(shlex.quote, runnable))) + "\n")
    (tests / "still_rerun.sh").write_text(f"#!/bin/bash\n# {CANARY}\ncd /deps/work\n" + cmd["rerun"].replace("{files}", '"$@"') + "\n")
    (tests / "still_cmd.sh").write_text(f"#!/bin/bash\n# {CANARY}\ncd /deps/work\n" + cmd["still"] + "\n")
    for p in tests.glob("*.sh"):
        p.chmod(0o755)


# ---------------------------------------------------------------- probe

TEST_FILE = re.compile(r"[\w./@()\[\]$+-]+\.(?:test|spec)\.(?:tsx|ts|jsx|js|mts|cts|mjs|cjs)\b")


def failing_files(output: str) -> list[str]:
    """Test files named on FAIL lines, or as the origin of an unhandled error (the grader's own rule)."""
    out = set()
    for line in ANSI.sub("", output).splitlines():
        if re.match(r"^\s*(FAIL|×)\s", line) or "originated in" in line:
            out.update(TEST_FILE.findall(line))
    return sorted(out)


def exclude_flags(d: dict, files: list[str], start_tests: list[str] | None = None) -> str:
    """Leave pre-existing failures out of the must-still-pass group. jest: ignore patterns. vitest: its --exclude does
    not reach per-project configs (seen on hono, vitest 5), so the group is named explicitly instead: every runnable
    test file the starting commit had, minus the excluded ones."""
    if not files:
        return ""
    if d["runner"] == "jest":
        return " " + " ".join(f"--testPathIgnorePatterns={shlex.quote(re.escape(f))}" for f in files)
    keep = [f for f in (start_tests or []) if RUNNABLE.search(f) and f not in files]
    if not keep:
        raise ValueError("no test files left in the must-still-pass group")
    return " " + " ".join(shlex.quote(f) for f in keep)


PROBE_RUN_TIMEOUT = 600  # one probe run (a test command in the grader image); a hang counts as a failed candidate


def _docker(*args, input_text=None, timeout=3600):
    try:
        return subprocess.run(["docker", *args], capture_output=True, text=True, input=input_text, timeout=timeout)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(args, 124, "", f"model-fit: timed out after {timeout} s; MF_EXIT=124")


def probe(task: Path, repo: Path, d: dict, log=print) -> dict | None:
    """Pick the first candidate command under which the reference passes and the start fails, tests running."""
    t = task.name
    image = f"model-fit-probe-{t}"
    r = _docker("build", "-q", "-t", image, str(task / "tests"), timeout=3600)
    if r.returncode != 0:
        raise RuntimeError(f"grader image did not build: {r.stderr[-800:]}")
    meta = {l.split(" = ")[0]: json.loads(l.split(" = ", 1)[1]) for l in (task / "task.toml").read_text().splitlines()
            if l.startswith(("start_commit", "fix_commit"))}
    runnable = [l for l in (task / "tests" / "hidden_tests.txt").read_text().splitlines() if RUNNABLE.search(l)]
    start_tests = (task / "tests" / "protected_tests.txt").read_text().splitlines()
    src_files = [l for l in git(repo, "diff", "--name-only", meta["start_commit"], meta["fix_commit"]).splitlines() if l and not is_test(l)]
    patch = git(repo, "diff", "--binary", meta["start_commit"], meta["fix_commit"], "--", *src_files)
    tried = []
    with tempfile.TemporaryDirectory(prefix="mf-probe-") as tmp:
        Path(tmp, "ref.patch").write_text(patch)
        for i, c in enumerate(candidates(d)):
            cmd = c["now"].replace("{files}", " ".join(map(shlex.quote, runnable)))
            res = {}
            for side in ("reference", "start"):
                apply = "git apply --whitespace=nowarn /probe/ref.patch && " if side == "reference" else ""
                script = f"set -e; cp -r /tests/hidden_files/. /deps/work/; cd /deps/work; {apply}set +e; CI=1 {cmd}; echo MF_EXIT=$?"
                rr = _docker("run", "--rm", "--network", "none", "-v", f"{tmp}:/probe:ro", image, "bash", "-c", script, timeout=PROBE_RUN_TIMEOUT)
                outp = ANSI.sub("", rr.stdout + rr.stderr)
                code = int((re.findall(r"MF_EXIT=(\d+)", outp) or ["-1"])[-1])
                res[side] = {"exit": code, "tests_ran": bool(RUNNER_OK.search(outp)), "tail": outp[-600:]}
            ok = (res["reference"]["exit"] == 0 and res["reference"]["tests_ran"]
                  and res["start"]["exit"] != 0 and res["start"]["tests_ran"])
            still = None
            if ok:
                still, c = _still_group(image, tmp, c, d, log, start_tests, runnable)
                ok = still["ok"]
            tried.append({"command": c["now"], "ok": ok, "reference_exit": res["reference"]["exit"],
                          "reference_tests_ran": res["reference"]["tests_ran"], "start_exit": res["start"]["exit"],
                          "start_tests_ran": res["start"]["tests_ran"], "still_with_reference": still})
            log(f"  probe {i + 1}: {'OK ' if ok else 'no '} ref exit {res['reference']['exit']} (tests ran {res['reference']['tests_ran']}), "
                f"start exit {res['start']['exit']} (tests ran {res['start']['tests_ran']})"
                + (f", existing suite with ref {'passes' if still['ok'] else 'fails'}" if still else "") + f" :: {c['now']}")
            if ok:
                (task / "probe.json").write_text(json.dumps({"chosen": c, "tried": tried}, indent=2) + "\n")
                return c
    (task / "probe.json").write_text(json.dumps({"chosen": None, "tried": tried}, indent=2) + "\n")
    return None


def _suite(image, tmp, cmd, apply_ref):
    apply = "git apply --whitespace=nowarn /probe/ref.patch && " if apply_ref else ""
    script = f"cd /deps/work && {apply}set +e; CI=1 {cmd}; echo MF_EXIT=$?"
    rr = _docker("run", "--rm", "--network", "none", "-v", f"{tmp}:/probe:ro", image, "bash", "-c", script, timeout=PROBE_RUN_TIMEOUT)
    outp = ANSI.sub("", rr.stdout + rr.stderr)
    return int((re.findall(r"MF_EXIT=(\d+)", outp) or ["-1"])[-1]), bool(RUNNER_OK.search(outp)), failing_files(outp)


def _still_group(image, tmp, c, d, log, start_tests=None, changed_tests=None):
    """The "must still pass" group is the existing suite as it behaves before the change. Test files that fail at the
    starting commit in this environment, and fail again when rerun alone, are pre-existing failures: they leave the
    group (recorded and disclosed). Files that fail only in the full run and pass alone are flaky; they stay, and the
    grader's isolation rerun handles them. Then the reference must pass the group."""
    orig_still = c["still"]
    code, ran, failing = _suite(image, tmp, c["still"], apply_ref=False)
    pre_existing, flaky = [], []
    if code != 0 and ran:
        for f in failing:
            rc, rran, _ = _suite(image, tmp, c["rerun"].replace("{files}", shlex_quote(f)), apply_ref=False)
            (flaky if rc == 0 and rran else pre_existing).append(f)
    if pre_existing:
        log(f"    pre-existing failures at the start commit, left out of the must-still-pass group: {pre_existing}")
        c = dict(c, still=c["still"] + exclude_flags(d, pre_existing, start_tests), excluded_pre_existing=pre_existing)
    code, ran, failing = _suite(image, tmp, c["still"], apply_ref=True)
    # An old test file the fix rewrote may assert the old behavior; its new version is graded in the hidden group.
    superseded = [f for f in failing if f in (changed_tests or []) and f in (start_tests or [])]
    if code != 0 and ran and superseded:
        log(f"    old versions of test files the fix rewrote fail with the fix; graded in their new version instead: {superseded}")
        c = dict(c, still=orig_still + exclude_flags(d, sorted(set(pre_existing) | set(superseded)), start_tests),
                 superseded_by_fix=superseded)
        code, ran, failing = _suite(image, tmp, c["still"], apply_ref=True)
    rescued = []
    if code != 0 and ran and failing:
        rescued = [f for f in failing if _suite(image, tmp, c["rerun"].replace("{files}", shlex_quote(f)), apply_ref=True)[0] == 0]
    ok = ran and (code == 0 or (failing and len(rescued) == len(failing)))
    return {"ok": bool(ok), "exit": code, "tests_ran": ran, "pre_existing_excluded": pre_existing,
            "superseded_by_fix": c.get("superseded_by_fix", []),
            "flaky_at_start": flaky, "failing_with_reference": failing, "passed_alone": rescued}, c
