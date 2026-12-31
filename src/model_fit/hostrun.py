"""Delegated (native-login) episodes: the user's own Claude Code or Codex CLI, under the user's own login, on the
user's machine. model-fit never reads, copies, or mounts their credentials; it only launches the official binary,
the way the user would, with per-run flags that hold the episode to a fresh workspace.

Isolation, checked on Claude Code 2.1.330 and Codex CLI 0.171.0 (build notes, 2026-12-16):
- Claude Code: OS sandbox for shell commands with no unsandboxed retries, blockReads/WritesOutsideWorkingDirectories,
  dontAsk with six allowed tools, every other tool removed (subagents, web search and fetch, skills, ...), auto
  memory off, no user setting sources or MCP. Built-in mods cannot be switched off; each episode records them.
- Codex: a permission profile that reads only the minimal runtime paths and the toolchain folders, writes only the
  workspace, has no network; web search off; user config and rules files ignored; nothing persisted.
After the episode, the workspace's changes become a patch, graded in the task's own container (replay agent).
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import tomllib
from pathlib import Path

from . import paths

ALLOWED_CLAUDE_TOOLS = ["Bash", "Read", "Edit", "Write", "Glob", "Grep"]
# Removed by bare name (removes them from the session). Any other tool the session still reports is flagged.
DENIED_CLAUDE_TOOLS = ["Agent", "Task", "WebSearch", "WebFetch", "Skill", "Workflow", "CronCreate", "CronDelete",
                       "CronList", "PushNotification", "Artifact", "ArtifactComments", "ArtifactData", "RemoteTrigger",
                       "ScheduleWakeup", "SendMessage", "ListAgents", "Monitor", "NotebookEdit", "TaskCreate", "TaskGet",
                       "TaskList", "TaskUpdate", "TaskStop", "TodoWrite", "ToolSearch", "DesignSync", "PublishPlugin",
                       "ReportFindings", "ShareOnboardingGuide", "mcp__*"]
# allowLocalBinding: test suites that start a server on 127.0.0.1 must run on the host as they do in the container;
# outside hosts stay blocked (the allowlist is empty and dontAsk refuses everything else).
CLAUDE_SETTINGS = {"sandbox": {"enabled": True, "failIfUnavailable": True, "allowUnsandboxedCommands": False,
                               "network": {"allowLocalBinding": True}},
                   "permissions": {"blockReadsOutsideWorkingDirectories": True,
                                   "blockWritesOutsideWorkingDirectories": True}}
# npm checks the registry for updates on every run; with no network allowed that check is blocked, and Codex kills a
# command whose network attempt is blocked (seen: `npm test` exit -1). The container has no registry access either.
QUIET_TOOL_ENV = {"NPM_CONFIG_UPDATE_NOTIFIER": "false", "NO_UPDATE_NOTIFIER": "1", "NPM_CONFIG_FUND": "false",
                  "NPM_CONFIG_AUDIT": "false"}
# The repository's install scripts and the agents run code model-fit does not control, so keys and tokens set in the
# person's shell stay out of their environment. Installs keep the npm registry tokens a private package needs; Claude Code
# keeps its own login token.
SECRET_ENV = re.compile(r"(^|_)(API_?KEY|KEY|TOKEN|PAT|SECRETS?|PASSWORD|PASSWD|PASSPHRASE|CREDENTIALS?|PRIVATE)(_|$)|"
                        r"^(DATABASE|REDIS|MONGO\w*|POSTGRES\w*)_UR[IL]$", re.I)
REGISTRY_TOKENS = ("NPM_TOKEN", "NODE_AUTH_TOKEN")
OWN_LOGIN = {"claude-code": ("CLAUDE_CODE_OAUTH_TOKEN",)}


def without_secrets(keep=()) -> dict:
    return {k: v for k, v in os.environ.items() if k in keep or not SECRET_ENV.search(k)}


TOOLCHAIN = ["node", "npm", "npx", "pnpm", "yarn", "corepack", "git", "python3"]
PRIVATE = ".model-fit-host"  # per-episode temp, npm cache and logs, inside the workspace and outside the patch
IGNORE_IN_DIFF = ["node_modules/", "dist/", "coverage/", ".vite/", ".turbo/", PRIVATE + "/"]
SYSTEM_PREFIXES = ("/usr/", "/bin/", "/sbin/", "/System/", "/Library/Developer/", "/opt/", "/dev/", "/etc/",
                   "/private/etc/", "/var/folders/", "/private/var/folders/", "/tmp/", "/private/tmp/")


def arm_spec(text: str) -> dict:
    """A host arm's YAML (flat `key: value` lines; no YAML library needed)."""
    spec = {}
    for line in text.splitlines():
        m = re.match(r"^([a-z_]+):\s*(.+?)\s*$", line)
        if m:
            spec[m.group(1)] = m.group(2).strip("\"'")
    for k in ("harness", "model", "effort", "access"):
        if k not in spec:
            raise SystemExit(f"host arm is missing `{k}`")
    if spec["harness"] not in HARNESSES:
        raise SystemExit(f"unknown harness {spec['harness']!r}")
    if spec["access"] != "native-login":
        raise SystemExit("host arms run only with access: native-login (API-key arms run in Harbor)")
    return spec


def _git(ws, *args, **kw):
    return subprocess.run(["git", "-C", str(ws), *args], capture_output=True, text=True, **kw)


def host_version(tool: str) -> str | None:
    """The version really installed. Asked from an empty place: inside a project that pins a version, pnpm answers with
    the pinned one (seen 2026-12-30: started in the ufo folder, every task pinned to ufo's current pnpm ran on the wrong
    one and its install failed)."""
    try:
        r = subprocess.run([tool, "--version"], capture_output=True, text=True, timeout=30, cwd=tempfile.gettempdir())
        return r.stdout.strip().splitlines()[-1] if r.returncode == 0 and r.stdout.strip() else None
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None


def install_command(ws: Path, version_of=host_version):
    """The install for a host workspace, and any extra environment. A pinned package manager (package.json
    "packageManager") that the host does not have runs from npm's plain JavaScript package through npx, with the
    manager's own version switching off: pnpm's switch downloads a native build that may not exist for the host (seen:
    @pnpm/exe 11.9.0 has no darwin-x64 build, under Rosetta)."""
    try:
        pm_field = json.loads((ws / "package.json").read_text()).get("packageManager") or ""
    except (OSError, ValueError):
        pm_field = ""
    m = re.match(r"^(pnpm|yarn|npm)@([\w.\-]+)", pm_field)
    pinned = (m.group(1), m.group(2).split("+")[0]) if m else None
    if (ws / "pnpm-lock.yaml").exists():
        name, args = "pnpm", ["install", "--frozen-lockfile"]
    elif (ws / "yarn.lock").exists():
        name, args = "yarn", ["install", "--frozen-lockfile"]
    elif (ws / "package-lock.json").exists():
        return ["npm", "ci", "--no-audit", "--no-fund"], {}
    elif (ws / "package.json").exists():
        return ["npm", "install", "--no-audit", "--no-fund"], {}
    else:
        return None, {}
    env = {"npm_config_manage_package_manager_versions": "false", "npm_config_pm_on_fail": "ignore"}
    if name == "yarn" and pinned and pinned[0] == "yarn" and not pinned[1].startswith("1."):
        # Yarn 2 and later are not on npm under this name; corepack (from npm) fetches the pinned one.
        return ["npx", "--yes", "corepack", f"yarn@{pinned[1]}", "install", "--immutable"], {"COREPACK_ENABLE_DOWNLOAD_PROMPT": "0"}
    if pinned and pinned[0] == name and version_of(name) != pinned[1]:
        return ["npx", "--yes", f"{name}@{pinned[1]}", *args], env
    return [name, *args], env


def prepare_workspace(task_dir: Path, ws: Path) -> str:
    """A fresh tree from the task's starting code: one base commit, no history, no tests from the grader, then the
    dependencies installed (outside the agent's time). Returns the base commit."""
    src = task_dir / "environment" / "repo"
    if not src.is_dir():
        raise SystemExit(f"{task_dir.name}: no environment/repo to run on the host")
    if ws.exists():
        shutil.rmtree(ws)
    shutil.copytree(src, ws, symlinks=True)
    _git(ws, "init", "-q", "-b", "main")
    (ws / ".git" / "info").mkdir(parents=True, exist_ok=True)
    (ws / ".git" / "info" / "exclude").write_text("\n".join(IGNORE_IN_DIFF) + "\n")
    _git(ws, "add", "-A")
    r = _git(ws, "-c", "user.name=dev", "-c", "user.email=dev@localhost", "commit", "-q", "-m", "start")
    if r.returncode != 0:
        raise SystemExit(f"base commit failed: {r.stderr[-300:]}")
    base = _git(ws, "rev-parse", "HEAD").stdout.strip()
    shutil.rmtree(git_copy(ws), ignore_errors=True)
    shutil.copytree(ws / ".git", git_copy(ws), symlinks=True)
    cmd, extra = install_command(ws)
    if cmd:
        r = subprocess.run(cmd, cwd=ws, capture_output=True, text=True, timeout=1200,
                           env={**without_secrets(keep=REGISTRY_TOKENS), **QUIET_TOOL_ENV, **extra})
        if r.returncode != 0:
            raise RuntimeError(f"dependency install failed ({' '.join(cmd)}): {(r.stderr or r.stdout)[-600:]}")
    return base


def check_installs(tasks: list, run_id: str, workers: int = 4, log=lambda line: None, every: float = 30) -> dict:
    """{task name: why} for every task whose dependencies can't be installed on this Mac. Free, and done before the first
    attempt, so a broken install is found before any model has worked on anything. The first task goes alone: it
    downloads the package manager and most packages, and the others then find them on disk."""
    def one(task):
        ws = workspace_dir(run_id, f"check-{task.name}")
        try:
            prepare_workspace(task, ws)
        except (Exception, SystemExit) as e:
            return task.name, str(e)
        finally:
            remove_workspace(ws)
        return None
    bad, done, began = {}, 0, time.time()
    with ThreadPoolExecutor(workers) as pool:
        for group in (tasks[:1], tasks[1:]):
            waiting = {pool.submit(one, t): t.name for t in group}
            while waiting:
                finished, _ = wait(list(waiting), timeout=every, return_when=FIRST_COMPLETED)
                if not finished:
                    log(f"still installing {', '.join(sorted(waiting.values()))} ({(time.time() - began) / 60:.1f} min so far)")
                for f in finished:
                    name, failed = waiting.pop(f), f.result()
                    done += 1
                    log(f"{done} of {len(tasks)}: {name} " + ("can't be installed" if failed else "installs"))
                    if failed:
                        bad[name] = failed[1]
    return bad


def git_copy(ws: Path) -> Path:
    """model-fit's own copy of the workspace's git folder, next to the workspace. The agent can edit the one inside
    (git settings can name commands to run), so the patch is made with this one."""
    return ws.with_name(ws.name + ".git-copy")


def remove_workspace(ws: Path):
    shutil.rmtree(ws, ignore_errors=True)
    shutil.rmtree(git_copy(ws), ignore_errors=True)


def private_env(ws: Path) -> dict:
    """Tools that write caches, logs, or temp files (npm, npx, node's compile cache) write inside the workspace, the
    only place an episode may write. Seen: npm exits 255 when it cannot write ~/.npm/_logs under the Codex profile."""
    d = ws / PRIVATE
    for sub in ("tmp", "npm-cache", "npm-logs"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    return {"TMPDIR": str(d / "tmp"), "NPM_CONFIG_CACHE": str(d / "npm-cache"), "NPM_CONFIG_LOGS_DIR": str(d / "npm-logs"),
            **QUIET_TOOL_ENV}


def toolchain_roots() -> list[str]:
    """Folders a Codex episode may read so the project's tools run: the install prefix of each tool on PATH.
    Tools under the home folder get only their own version folder, never the home folder."""
    roots, home = set(), str(Path.home())
    for tool in TOOLCHAIN:
        w = shutil.which(tool)
        if not w:
            continue
        real = os.path.realpath(w)
        if real.startswith(home + "/"):
            parts = Path(real).parts
            roots.add(str(Path(*parts[: parts.index("bin")])) if "bin" in parts else str(Path(real).parent))
        else:
            parts = Path(real).parts  # ('/', 'usr', 'local', ...) -> /usr/local; ('/', 'opt', 'homebrew') -> /opt/homebrew
            roots.add(str(Path(*parts[:3])))
    if Path("/Library/Developer/CommandLineTools").exists():
        roots.add("/Library/Developer/CommandLineTools")
    return sorted(r for r in roots if r not in ("/", home))


def _toml_str(s: str) -> str:
    return json.dumps(s)


def claude_command(spec, prompt, ws: Path):
    return (["claude", "-p", prompt, "--model", spec["model"], "--effort", spec["effort"],
             "--output-format", "stream-json", "--verbose", "--permission-mode", "dontAsk",
             "--tools", ",".join(ALLOWED_CLAUDE_TOOLS), "--allowedTools", ",".join(ALLOWED_CLAUDE_TOOLS),
             "--disallowedTools", *DENIED_CLAUDE_TOOLS, "--settings", json.dumps(CLAUDE_SETTINGS),
             "--setting-sources", "", "--strict-mcp-config", "--no-session-persistence"],
            {"CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1", **private_env(ws)})


def codex_command(spec, prompt, ws):
    penv = private_env(ws)
    # /System and /Library/Apple hold only operating-system files. Rosetta needs them to start any child process of an
    # Intel-built tool on Apple silicon (seen: npm's `spawn sh` got EPERM until they were readable).
    fs = ", ".join(['":minimal"="read"', '"/System"="read"', '"/Library/Apple"="read"']
                   + [f"{_toml_str(r)}=\"read\"" for r in toolchain_roots()]
                   + ['":workspace_roots"={"."="write"}'])
    return (["codex", "exec", "--json", "--ephemeral", "--ignore-user-config", "--ignore-rules", "--skip-git-repo-check",
             "-C", str(ws), "-m", spec["model"], "-c", f"model_reasoning_effort={_toml_str(spec['effort'])}",
             "-c", 'web_search="disabled"', "-c", 'default_permissions="mf"', "-c", f"permissions.mf.filesystem={{{fs}}}",
             # Loopback only: the proxy allows localhost and 127.0.0.1 and refuses every other host (checked: a local
             # server works, raw.githubusercontent.com gets 403). allow_local_binding is needed for listen() itself.
             "-c", "features.network_proxy=true",
             "-c", 'permissions.mf.network={enabled=true, allow_local_binding=true, domains={"localhost"="allow", "127.0.0.1"="allow"}}',
             "-c", "shell_environment_policy.set={" + ", ".join(f"{k}={_toml_str(v)}" for k, v in penv.items()) + "}",
             prompt], penv)


HARNESSES = ("claude-code", "codex", "opencode", "agy")
# OpenCode V2 permissions (last match wins) and hard policies: no reads or writes outside the workspace, no web, no
# code-mode runtime (it has fetch), no browser, MCP, skills, or subagents (a subagent's tokens and cost would be missed).
OPENCODE_CONFIG = {
    "snapshots": False, "websearch": False,
    "permissions": [{"action": a, "resource": "*", "effect": "deny"} for a in
                    ("external_directory", "webfetch", "websearch", "execute", "browser", "skill", "subagent", "generate_image")],
    "policies": [{"action": "tool.use", "resource": f"{a}:*", "effect": "deny"} for a in ("external_directory", "webfetch", "websearch")]
                + [{"action": "mcp.use", "resource": "*", "effect": "deny"}, {"action": "skill.use", "resource": "*", "effect": "deny"}]}
# Antigravity: file tools held to the workspace, URL and MCP access denied, shell commands in its Seatbelt sandbox
# (no network). The user's own Antigravity rules and skills still load: there is no switch for them.
AGY_SETTINGS = {"toolPermission": "proceed-in-sandbox", "enableTerminalSandbox": True, "allowNonWorkspaceAccess": False,
                "useG1Credits": False,
                "permissions": {"allow": ["command(*)"], "deny": ["read_url(*)", "execute_url(*)", "mcp(*)"]}}


# OpenCode's shell has no OS sandbox. These rules refuse commands that name a user folder, a volume, a URL, or a download
# tool. Its workspace is in the system's temporary folder, outside /Users, so no exception for the workspace is needed (an
# exception let through any command that named the workspace, seen 2026-12-22). They match the command text, so they stop
# plain attempts, not a determined one; the outside-path and network flags still record what ran.
SHELL_DENY = ("*/Users/*", "*cd ~*", "*/Volumes/*", "*~/*", "*$HOME*", "*${HOME}*", "*http://*", "*https://*", "*curl*", "*wget*")


def opencode_config() -> dict:
    cfg = json.loads(json.dumps(OPENCODE_CONFIG))
    cfg["permissions"] += [{"action": "shell", "resource": r, "effect": "deny"} for r in SHELL_DENY]
    return cfg


def opencode_command(spec, prompt, ws: Path):
    penv = private_env(ws)
    cfg = ws / PRIVATE / "opencode-config"  # replaces the user's ~/.config/opencode for this run (logins stay in its database)
    cfg.mkdir(parents=True, exist_ok=True)
    model = spec["model"] + (f"#{spec['effort']}" if spec["effort"] not in ("default", "") else "")
    # --standalone: a private server reads this environment; the user's background service or app would ignore it.
    return (["opencode", "run", "--standalone", "--archived", "--title", f"model-fit {ws.name}", "--model", model,
             "--format", "json", prompt],
            {**penv, "OPENCODE_CONFIG_DIR": str(cfg), "OPENCODE_DISABLE_CLAUDE_CODE": "1",
             "OPENCODE_DISABLE_PROJECT_CONFIG": "1", "OPENCODE_CONFIG_CONTENT": json.dumps(opencode_config())})


def agy_command(spec, prompt, ws: Path):
    return (["agy", "-p", prompt, "--model", spec["model"], "--output-format", "stream-json", "--mode", "accept-edits",
             "--sandbox", "--disable-slash-commands", "--settings", json.dumps(AGY_SETTINGS)], private_env(ws))


def outside_paths(commands, ws: Path):
    """Absolute paths in the agent's commands that point outside the workspace and the system/toolchain folders."""
    found = set()
    for c in commands:
        for p in re.findall(r"(?<![\w.~-])(/(?:Users|Volumes|home|private/var/root)/[^\s'\"`;|&)]*|~/[^\s'\"`;|&)]*)", c or ""):
            if not p.startswith(str(ws)):
                found.add(p[:200])
    return sorted(found)


def parse_claude(lines):
    out = {"turns": None, "usage": None, "cli_cost_estimate_usd": None, "result_error": None, "model": None,
           "tools_available": None, "builtin_mods": None, "api_key_source": None, "commands": [], "denials": 0,
           "blocked_hosts": []}
    for l in lines:
        try:
            e = json.loads(l)
        except ValueError:
            continue
        if e.get("type") == "system" and e.get("subtype") == "init":
            out.update(model=e.get("model"), tools_available=e.get("tools"), api_key_source=e.get("apiKeySource"),
                       builtin_mods=[p.get("name") for p in e.get("plugins") or []], memory_paths=e.get("memory_paths"))
        elif e.get("type") == "assistant":
            for b in (e.get("message") or {}).get("content") or []:
                if b.get("type") == "tool_use":
                    inp = b.get("input") or {}
                    out["commands"].append(inp.get("command") or inp.get("file_path") or inp.get("path") or inp.get("pattern") or "")
        elif e.get("type") == "user":
            for b in (e.get("message") or {}).get("content") or []:
                if b.get("type") == "tool_result":
                    s = json.dumps(b.get("content"))
                    if re.search(r"Operation not permitted|blockReadsOutsideWorkingDirectories|blockWritesOutside", s):
                        out["denials"] += 1
                    out["blocked_hosts"] += re.findall(r"deny network-outbound ([\w.-]+)", s)
        elif e.get("type") == "result":
            out.update(turns=e.get("num_turns"), usage=e.get("usage"), cli_cost_estimate_usd=e.get("total_cost_usd"),
                       failed=bool(e.get("is_error")),
                       # An API error comes back with subtype "success" and its message in "result".
                       result_error=f"{e.get('subtype')}: {str(e.get('result') or '')[:300]}" if e.get("is_error") else None)
    return out


def parse_codex(lines):
    out = {"turns": 0, "usage": {"input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0, "reasoning_output_tokens": 0},
           "result_error": None, "commands": [], "denials": 0, "other_items": [], "blocked_hosts": []}
    for l in lines:
        try:
            e = json.loads(l)
        except ValueError:
            continue
        t, it = e.get("type"), e.get("item") or {}
        if t == "turn.completed":
            out["turns"] += 1
            out["failed"] = False
            for k in out["usage"]:
                out["usage"][k] += (e.get("usage") or {}).get(k) or 0
        elif t == "turn.failed" or t == "error":  # an "error" can be a reconnect; only a failed turn ends the attempt
            out["result_error"] = json.dumps(e)[:400]
            out["failed"] = out.get("failed") or t == "turn.failed"
        elif t == "item.completed":
            if it.get("type") == "command_execution":
                out["commands"].append(it.get("command") or "")
                agg = it.get("aggregated_output") or ""
                if "Operation not permitted" in agg:
                    out["denials"] += 1
                out["blocked_hosts"] += re.findall(r'Network access to \\?"([\w.-]+)\\?" was blocked', agg)
            elif it.get("type") not in ("agent_message", "reasoning", "file_change", "todo_list"):
                out["other_items"].append(it.get("type"))
    return out


def run_agent(spec, ws: Path, prompt: str, host_dir: Path, timeout_s: float) -> dict:
    host_dir.mkdir(parents=True, exist_ok=True)
    h = spec["harness"]
    build, drop = {"claude-code": (claude_command, ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")),
                   "codex": (codex_command, ("OPENAI_API_KEY",)),
                   "opencode": (opencode_command, ("OPENCODE_API_KEY", "OPENCODE_CONFIG", "OPENCODE_CONFIG_CONTENT", "OPENCODE_CONFIG_DIR")),
                   "agy": (agy_command, ("GEMINI_API_KEY", "GOOGLE_API_KEY"))}[h]
    cmd, extra = build(spec, prompt, ws)
    env = {k: v for k, v in without_secrets(keep=OWN_LOGIN.get(h, ())).items() if k not in drop}  # its own login only
    env.update(extra)
    transcript = host_dir / ("claude.jsonl" if h == "claude-code" else f"{h}.jsonl")
    started = time.time()
    timed_out = False
    with transcript.open("w") as f, open(host_dir / "stderr.txt", "w") as ferr:
        p = subprocess.Popen(cmd, cwd=ws, stdin=subprocess.DEVNULL, stdout=f, stderr=ferr, env=env)
        try:
            code = p.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            p.kill()
            code, timed_out = p.wait(), True
    seconds = round(time.time() - started, 1)
    lines = transcript.read_text().splitlines()
    meta = PARSERS[h](lines)
    u = meta.get("usage") or {}
    # A tool stopped mid-attempt may never report its tokens: that is "unknown", not zero.
    meta["usage_missing"] = not any(v for v in u.values() if isinstance(v, (int, float)))
    meta.update(harness=spec["harness"], model_sent=spec["model"], effort_sent=spec["effort"], access="native-login",
                exit_code=code, timed_out=timed_out, agent_seconds=seconds,
                cli_version=subprocess.run([cmd[0], "--version"], capture_output=True, text=True, env=env).stdout.strip()[:80],
                outside_paths=outside_paths(meta["commands"], ws),
                network_commands=[c[:200] for c in meta["commands"] if goes_out(c or "")][:10])
    if spec["harness"] == "claude-code" and meta.get("tools_available") is not None:
        meta["extra_tools"] = sorted(set(meta["tools_available"]) - set(ALLOWED_CLAUDE_TOOLS))
    elif h in ("opencode", "agy"):
        # These tools can't be cut down to a fixed list, so what counts is what the agent used: any web, browser, MCP,
        # or subagent tool is flagged for review.
        meta["extra_tools"] = sorted({x for x in meta.get("tools_used") or [] if x and RISKY_TOOL.search(x)})
    if spec["harness"] == "codex":
        meta["readable_roots"] = toolchain_roots()
    meta["n_commands"] = len(meta.pop("commands"))
    meta["blocked_hosts"] = sorted(set(meta.get("blocked_hosts") or []))
    return meta


# Commands that reach for the network. Claude Code and Codex block them; OpenCode has no shell sandbox, so for it this
# flag is the only signal. A flag sends the attempt to review; it never changes the result.
# A command that goes to the network: a download tool being run, or code that opens a connection. An address on its own
# is not one: code about URLs is full of them (seen 2026-12-30: all 7 flags in a run on ufo were "http://foo.com").
NETWORK_CMD = re.compile(r"(?:^|[;&|(`\n]|\b(?:then|do|else|xargs|exec|sudo|time|env)\s)\s*(?:curl|wget|nc|ncat|ssh|scp|rsync)\s|"
                         r"\bgit\s+(clone|fetch|pull|push)\b|\b(npm|pnpm|yarn)\s+(install|i|add)\b|\bpip3?\s+install\b|"
                         r"\bfetch\(\s*[`'\"]https?://|\bhttps?\.(?:get|request)\(|\burlopen\(|\brequests\.(?:get|post|put)\(")
THIS_MAC = re.compile(r"\b(?:localhost|127\.0\.0\.1|0\.0\.0\.0)\b|\[::1\]")
OTHER_HOST = re.compile(r"https?://(?!localhost\b|127\.0\.0\.1\b|0\.0\.0\.0\b|\[::1\])")


def goes_out(command: str) -> bool:
    """Whether a command reaches past this Mac. Talking to a test server the model started here is not the network (seen
    2026-12-30: both flags in a run on Hono were calls to 127.0.0.1)."""
    for m in NETWORK_CMD.finditer(command):
        part = re.split(r"[;|\n]|&&", command[m.start():].lstrip(";&|(`\n "), maxsplit=1)[0]
        if not THIS_MAC.search(part) or OTHER_HOST.search(part):
            return True
    return False


RISKY_TOOL = re.compile(r"web|url|browser|fetch|mcp|subagent|search_marketplace|send_message|schedule", re.I)


def _cmd_of(inp: dict) -> str:
    for k in ("command", "CommandLine", "filePath", "file_path", "path", "Path", "AbsolutePath", "TargetFile", "Url", "url",
              "pattern", "SearchPath", "DirectoryPath"):
        if inp.get(k):
            return str(inp[k])
    return json.dumps(inp)[:200]


def parse_opencode(lines):
    """`opencode run --format json`: step_finish carries tokens and cost per step (summed here; there is no run total),
    tool_use carries each tool call, error carries a failure."""
    out = {"turns": 0, "usage": {"input_tokens": 0, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0,
                                 "output_tokens": 0, "reasoning_output_tokens": 0},
           "cost_usd": 0.0, "result_error": None, "commands": [], "tools_used": [], "denials": 0, "blocked_hosts": []}
    for l in lines:
        try:
            e = json.loads(l)
        except ValueError:
            continue
        t, part = e.get("type"), e.get("part") or {}
        if t == "step_finish":
            out["turns"] += 1
            out["failed"] = False
            tk = part.get("tokens") or {}
            u = out["usage"]
            u["input_tokens"] += tk.get("input") or 0
            u["cache_read_input_tokens"] += (tk.get("cache") or {}).get("read") or 0
            u["cache_creation_input_tokens"] += (tk.get("cache") or {}).get("write") or 0
            u["output_tokens"] += tk.get("output") or 0
            u["reasoning_output_tokens"] += tk.get("reasoning") or 0
            out["cost_usd"] += part.get("cost") or 0
        elif t == "tool_use":
            st = part.get("state") or {}
            out["commands"].append(_cmd_of(st.get("input") or {}))
            out["tools_used"].append(part.get("tool"))
            if st.get("status") == "error" and re.search(r"denied|permission|not allowed|rejected|policy", json.dumps(st.get("error")), re.I):
                out["denials"] += 1
        elif t == "error":
            out["result_error"], out["failed"] = json.dumps(e.get("error"))[:400], True
    out["cost_usd"] = round(out["cost_usd"], 6)
    return out


def parse_agy(lines):
    """`agy -p --output-format stream-json`: init (model, tools), step_update (tool calls; a step appears ACTIVE then
    DONE, counted once), result (status, usage, denied_actions). Input is new tokens only, cache reads come on top, and
    output includes thinking (checked against a real run's per-step usage)."""
    out = {"turns": 0, "usage": {}, "result_error": None, "commands": [], "tools_used": [], "denials": 0, "blocked_hosts": [],
           "model": None, "tools_available": None, "denied_actions": []}
    for l in lines:
        try:
            e = json.loads(l)
        except ValueError:
            continue
        ev = e.get("event")
        if ev == "init":
            i = e.get("init") or {}
            out.update(model=i.get("model"), tools_available=i.get("tools"))
        elif ev == "step_update":
            s = e.get("step_update") or {}
            if s.get("step_type") == "tool" and s.get("state") in ("DONE", "ERROR"):
                ti = s.get("tool_info") or {}
                out["commands"].append(_cmd_of(ti.get("parameters") or {}))
                out["tools_used"].append(s.get("tool_name"))
                if s.get("state") == "ERROR" and re.search(r"permission|denied", json.dumps(ti.get("error")), re.I):
                    out["refused_steps"] = out.get("refused_steps", 0) + 1
        elif ev == "result":
            r = e.get("result") or {}
            u = r.get("usage") or {}
            out["turns"] = r.get("num_turns") or 0
            out["usage"] = {**u, "cache_read_input_tokens": u.get("cache_read_tokens") or 0,
                            "reasoning_output_tokens": u.get("thinking_tokens") or 0}
            out["denied_actions"] = r.get("denied_actions") or []
            out["denials"] = max(len(out["denied_actions"]), out.get("refused_steps", 0))
            out["failed"] = r.get("status") != "SUCCESS"
            if out["failed"]:
                out["result_error"] = (r.get("status") or "") + " " + json.dumps(r.get("error"))[:300]
    return out


PARSERS = {"claude-code": parse_claude, "codex": parse_codex, "opencode": parse_opencode, "agy": parse_agy}


APP_PATH = re.compile(r"(?<![\w/.-])/app(?=$|[/\s.,;:)'\"`])")


def adapt_instruction(text: str, ws: Path):
    """Task text written for the container names the code's folder as /app. On the host the same sentence names the
    episode's workspace instead; nothing else in the instruction changes. Returns the text and how many paths moved."""
    return APP_PATH.subn(str(ws), text)


def write_patch(ws: Path, base: str, patch: Path) -> int:
    git = ["git", f"--git-dir={git_copy(ws)}", f"--work-tree={ws}", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null"]
    a = subprocess.run([*git, "add", "-A"], cwd=ws, capture_output=True, text=True)
    r = subprocess.run([*git, "diff", "--cached", "--binary", "--no-ext-diff", "--no-textconv", base], cwd=ws, capture_output=True)
    if a.returncode or r.returncode:  # never grade an attempt on a patch that could not be made
        raise RuntimeError(f"could not read the attempt's changes: {(a.stderr or r.stderr.decode(errors='replace'))[-300:]}")
    patch.write_bytes(r.stdout)
    return len(r.stdout)


def agent_timeout(task_dir: Path) -> float:
    t = tomllib.loads((task_dir / "task.toml").read_text())
    return float((t.get("agent") or {}).get("timeout_sec") or 1800)


def replay_command(task_dir: Path, patch: Path, job: Path):
    return (["harbor", "run", "-p", str(task_dir), "-a", "mf_replay:ReplayAgent", "--ak", f"patch_file={patch}", "-o", str(job)],
            {"PYTHONPATH": str(Path(__file__).resolve().parent / "harbor_agents")})


def workspace_dir(run_id: str, name: str, harness: str = "") -> Path:
    if harness == "opencode":  # see SHELL_DENY; the folder is private to this user (macOS gives each user their own)
        return Path(tempfile.gettempdir()).resolve() / "model-fit" / run_id / name
    return paths.home() / "workspaces" / run_id / name
