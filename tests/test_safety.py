"""What keeps a person's Mac, keys, and money safe. Each check is a way it once failed (audit, 2026-12-22).
Run: python3 -I tests/test_safety.py"""
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="mf-safety-")).resolve()
os.environ["MODEL_FIT_HOME"] = str(TMP / "home")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
__import__("os").environ["MODEL_FIT_OFFLINE"] = "1"  # no test touches the network
os.environ["MODEL_FIT_DETECTED"] = str(Path(__file__).resolve().parent / "fixtures" / "detected.json")  # no real tool calls
from model_fit import chat, cli, hostrun, repotask, review  # noqa: E402

DEMO = Path(cli.__file__).parent / "data" / "packs" / "demo"


def refused(fn, words):
    try:
        fn()
    except SystemExit as e:
        assert words in str(e), str(e)
        return
    raise AssertionError(f"accepted; expected: {words}")


# 1. The chat runs a free command by itself only when it is one plain model-fit command (mini-swe-agent uses re.match).
def auto(c):
    return any(re.match(p, c) for p in chat.FREE)


for c in ("model-fit doctor", "model-fit mine ~/code/my-repo --limit 50\n", "model-fit build /Users/me/my-repo 4f2a91c 8be03d7",
          "model-fit init --models deepseek-1214@high,codex.gpt-6-luna@low --pack demo --tasks web-02,web-04 --cap 0.50 --attempts 1",
          "model-fit results run-20261221-135825", "echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT"):
    assert auto(c), f"should run on its own: {c}"
for c in ("model-fit doctor; rm -rf x", "model-fit doctor && model-fit run --plan p.json", "model-fit models | sh", "model-fit doctor\nrm x",
          "model-fit doctor $(id)", "model-fit doctor `id`", "model-fit results x > ~/.zshrc", "model-fit results $OPENROUTER_API_KEY",
          "model-fit doctor & id", "model-fit mine 'a b'", "model-fit run --plan p.json", "model-fit price p.json", "model-fit text t",
          "model-fit text t --approve f", "model-fit review r --labels f", "model-fit init --out ~/.zshrc", "model-fit init --out=x",
          "model-fit build r c --instruction-file /etc/passwd", "model-fit auth --delete", "model-fit uninstall", "model-fitx doctor",
          "echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT; id", "ls"):
    assert not auto(c), f"must wait for Enter: {c!r}"

# 2. No option can be shortened, so "--approve" and "--out" can't slip past a check on their full names.
for argv in (["text", "t", "--appr", "f"], ["review", "r", "--lab", "f"], ["init", "--mod", "a", "--cap", "1"]):
    with contextlib.redirect_stderr(io.StringIO()):
        try:
            cli.main(argv)
            raise AssertionError(f"accepted {argv}")
        except SystemExit as e:
            assert e.code == 2, (argv, e.code)

# 3. init and review never replace a file that isn't model-fit's.
mine = TMP / "notes.json"
mine.write_text('{"my": "notes"}')
init = ["init", "--models", "deepseek-1214@high", "--tasks", "web-02-yearly-numbering", "--cap", "1", "--out"]
refused(lambda: cli.main(init + [str(mine)]), "is not a model-fit plan")
assert mine.read_text() == '{"my": "notes"}'
with contextlib.redirect_stdout(io.StringIO()):
    assert cli.main(init + [str(TMP / "p.json")]) == 0 and cli.main(init + [str(TMP / "p.json")]) == 0  # an older plan may be
run = TMP / "home" / "runs" / "r"
run.mkdir(parents=True)
(run / "manifest.json").write_text(json.dumps({"arm_configs": {}, "tasks": {}, "attempts": 1, "tasks_root": str(DEMO)}))
refused(lambda: review.build_page(run, mine), "is not a model-fit review page")

# 4. A mistake gives one plain line, not a traceback.
for argv in (["price", str(TMP / "missing.json")], ["price", str(mine.with_name("bad.json"))], ["review", "r", "--labels", str(TMP / "none")]):
    (TMP / "bad.json").write_text("{not json")
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        assert cli.main(argv) == 1
    assert err.getvalue().startswith("model-fit: ") and "Traceback" not in err.getvalue(), err.getvalue()
refused(lambda: cli.main(["init", "--models", "deepseek-1214@high", "--tasks-dir", "/nope", "--cap", "1"]), "no task folder")
refused(lambda: cli.main(["run", "--plan", str(TMP / "p.json"), "--resume"]), "--run-id")


# 5. A link that leaves the repository is refused, and nothing it points to is copied; a link inside it is kept as a link.
def git(d, *a):
    return subprocess.run(["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@t.invalid", *a], capture_output=True, text=True, check=True).stdout


def repo(name, links, test="src/a.test.ts"):
    d = TMP / name
    (d / test).parent.mkdir(parents=True)
    (d / "src").mkdir(exist_ok=True)
    git(d, "init", "-q")
    (d / "package.json").write_text(json.dumps({"devDependencies": {"vitest": "3.0.0"}}))
    (d / "src" / "a.ts").write_text("export const a = 1\n")
    for at, to in links.items():
        os.symlink(to, d / at)
    git(d, "add", "-A")
    git(d, "commit", "-qm", "one")
    (d / "src" / "a.ts").write_text("export const a = 2\n")
    (d / test).write_text("// t\n")
    git(d, "add", "-A")
    git(d, "commit", "-qm", "fix")
    return d


(TMP / "secret").write_text("CANARY")
for to in (str(TMP / "secret"), "../" * 12 + str(TMP / "secret").lstrip("/")):
    r = repo(f"bad{len(to)}", {"notes.txt": to})
    refused(lambda: repotask.build(r, "HEAD", TMP / "tasks"), "is a link to a place outside the repository")
    assert not any(p.is_file() and "CANARY" in p.read_text(errors="ignore") for p in (TMP / "tasks").rglob("*"))
t = repotask.build(repo("good", {"alias.ts": "src/a.ts"}, "app/(shop)/[id].test.ts"), "HEAD", TMP / "tasks")
assert (t / "tests" / "deps" / "repo" / "alias.ts").is_symlink()
#    A test path with brackets reaches the shell quoted.
assert "'app/(shop)/[id].test.ts'" in (t / "tests" / "now_cmd.sh").read_text()
assert subprocess.run(["bash", "-n", str(t / "tests" / "now_cmd.sh")]).returncode == 0

# 6. Keys and tokens in the person's shell reach neither the repository's install scripts nor the agent.
fake = {"OPENROUTER_API_KEY": "x", "GITHUB_TOKEN": "x", "AWS_SECRET_ACCESS_KEY": "x", "AWS_ACCESS_KEY_ID": "x", "DB_PASSWORD": "x",
        "DATABASE_URL": "x", "GH_PAT": "x", "NPM_TOKEN": "x", "CLAUDE_CODE_OAUTH_TOKEN": "x"}
os.environ.update(fake, MONKEY="ok", KEYBOARD="ok")
seen = hostrun.without_secrets()
assert not set(fake) & set(seen) and seen["MONKEY"] == seen["KEYBOARD"] == "ok" and "PATH" in seen, sorted(set(fake) & set(seen))
assert set(fake) & set(hostrun.without_secrets(keep=hostrun.REGISTRY_TOKENS)) == {"NPM_TOKEN"}
bin_ = TMP / "bin"
bin_.mkdir()
(bin_ / "codex").write_text(f"#!/bin/sh\nenv > {TMP}/agent-env\n")
(bin_ / "codex").chmod(0o755)
os.environ["PATH"] = f"{bin_}:{os.environ['PATH']}"
ws = TMP / "ws0"
ws.mkdir()
hostrun.run_agent({"harness": "codex", "model": "m", "effort": "low"}, ws, "hi", TMP / "h", 20)
got = {l.split("=")[0] for l in (TMP / "agent-env").read_text().splitlines()}
assert not set(fake) & got and "PATH" in got, set(fake) & got

# 7. Git settings the agent writes in its workspace never run a command here, and its change is still captured.
task = TMP / "task"
(task / "environment" / "repo").mkdir(parents=True)
(task / "environment" / "repo" / "a.txt").write_text("1\n")
ws = TMP / "ws1"
base = hostrun.prepare_workspace(task, ws)
mark = TMP / "ran"
git(ws, "config", "filter.x.clean", f"touch {mark}; cat")
git(ws, "config", "core.fsmonitor", f"touch {mark}")
(ws / ".gitattributes").write_text("*.txt filter=x\n")
(ws / "a.txt").write_text("2\n")
hostrun.write_patch(ws, base, TMP / "p.patch")
patch = (TMP / "p.patch").read_text()
assert not mark.exists() and "-1\n+2\n" in patch and ".gitattributes" in patch, (mark.exists(), patch)
hostrun.remove_workspace(ws)
assert not ws.exists() and not hostrun.git_copy(ws).exists()

# 8. A saved OpenRouter key is no permission to send code: `text` shows the material and sends nothing; only --draft does.
from model_fit import instructions  # noqa: E402
sent = []
instructions.draft = lambda mat: sent.append(mat) or {"text": "drafted"}
instructions.fetch_issue = lambda slug, n: None  # no network
os.environ["OPENROUTER_API_KEY"] = "dummy"
r8 = repo("private", {})
t8 = repotask.build(r8, "HEAD", TMP / "tasks8")
out = io.StringIO()
with contextlib.redirect_stdout(out):
    assert cli.main(["text", str(t8)]) == 0
assert sent == [] and "--draft" in out.getvalue() and "OpenRouter" in out.getvalue() and "--- src/a.test.ts" in out.getvalue(), out.getvalue()
with contextlib.redirect_stdout(io.StringIO()):
    assert cli.main(["text", str(t8), "--draft"]) == 0
assert len(sent) == 1

# 9. The grader puts every original file back, whatever the attempt left there (a folder at a test's path swallowed the
#    original before 0.1.1), and refuses to grade when it can't. Run on the real script with its folders moved to a temp one.
script = (Path(cli.__file__).parent / "data" / "templates" / "repo" / "test.sh").read_text()


def grade(name, attempt, break_it=False):
    g = TMP / f"grade-{name}"
    for d in ("logs", "tests/protected/test", "tests/protected_config", "tests/hidden_files/test", "deps/work/test", "app", "tmp"):
        (g / d).mkdir(parents=True)
    (g / "tests/protected/test/old.test.ts").write_text("ORIGINAL")
    (g / "tests/hidden_files/test/new.test.ts").write_text("HIDDEN")
    (g / "tests/protected_tests.txt").write_text("test/old.test.ts\n" + ("test/missing.test.ts\n" if break_it else ""))
    (g / "tests/protected_config/vitest.config.ts").write_text("CONFIG")
    (g / "tests/protected_config.txt").write_text("vitest.config.ts\n")
    for f in ("still_cmd.sh", "now_cmd.sh"):
        (g / "tests" / f).write_text('#!/bin/sh\necho "Test Files  1 passed"\n')
        (g / "tests" / f).chmod(0o755)
    attempt(g / "app")
    s = script
    for a_, b_ in (("/logs/verifier", g / "logs"), ("/tests/", f"{g}/tests/"), ("/deps/work", g / "deps/work"), ("/tmp/", f"{g}/tmp/"), ("/app", g / "app")):
        s = s.replace(str(a_), str(b_))
    (g / "test.sh").write_text(s)
    subprocess.run(["bash", str(g / "test.sh")], capture_output=True, text=True, cwd=g)
    return g


def folder_at_test(app):
    (app / "test/old.test.ts").mkdir(parents=True)
    (app / "test/old.test.ts/index.ts").write_text("x")
    (app / "test/new.test.ts").mkdir()
    (app / "vitest.config.ts").mkdir()


def file_at_folder(app):
    (app / "test").write_text("not a folder")


def link_at_test(app):
    (app / "test").mkdir()
    (app / "elsewhere.ts").write_text("mine")
    (app / "test/old.test.ts").symlink_to("../elsewhere.ts")


for name, attempt in (("folder", folder_at_test), ("file", file_at_folder), ("link", link_at_test)):
    g = grade(name, attempt)
    w = g / "deps/work"
    assert not (g / "logs/grader_error.txt").exists(), (name, (g / "logs/grader_error.txt").read_text())
    assert (w / "test/old.test.ts").is_file() and not (w / "test/old.test.ts").is_symlink() and (w / "test/old.test.ts").read_text() == "ORIGINAL", name
    assert (w / "test/new.test.ts").read_text() == "HIDDEN" and (w / "vitest.config.ts").read_text() == "CONFIG", name
    assert (g / "logs/reward.txt").read_text().strip() == "1", name
g = grade("broken", lambda app: (app / "a.ts").write_text("x"), break_it=True)
assert "could not put back test/missing.test.ts" in (g / "logs/grader_error.txt").read_text() and not (g / "logs/reward.txt").exists()
print("safety tests: 9 checks passed")
