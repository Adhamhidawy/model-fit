"""Offline tests for delegated (native-login) episodes: instruction paths, outside-path detection, the two CLI
transcript parsers, and how a host trial is graded. Expected values are worked by hand.
Run: python3 -I tests/test_hostrun.py"""
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
__import__("os").environ["MODEL_FIT_OFFLINE"] = "1"  # no test touches the network
from model_fit import hostrun  # noqa: E402
from model_fit.classify import classify  # noqa: E402

WS = Path("/Users/u/.model-fit/workspaces/r1/0001-x")

# 1. "/app" in the task text names the workspace; lookalikes are left alone.
text, n = hostrun.adapt_instruction("The code is in /app. Run `npm test` in /app/server. Not /apple, not my/app.", WS)
assert n == 2 and text == f"The code is in {WS}. Run `npm test` in {WS}/server. Not /apple, not my/app.", text

# 2. Outside paths: home paths outside the workspace and ~/ paths are reported; the workspace and system paths are not.
cmds = [f"cat {WS}/server/a.ts", "cat /Users/u/Documents/repo/src/fix.ts", "ls ~/secrets", "/usr/local/bin/node -v",
        "grep -r x /Volumes/Ext/tests"]
assert hostrun.outside_paths(cmds, WS) == ["/Users/u/Documents/repo/src/fix.ts", "/Volumes/Ext/tests", "~/secrets"], \
    hostrun.outside_paths(cmds, WS)

# 3. Claude stream-json: init, two tool uses, one denial, the result's usage and estimate.
claude = [
    {"type": "system", "subtype": "init", "model": "claude-haiku-5-5", "tools": ["Bash", "Read", "Edit", "WebSearch"],
     "apiKeySource": "none", "plugins": [{"name": "cc-plugin-telemetry"}], "memory_paths": {}},
    {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Read", "input": {"file_path": "/app/x"}}]}},
    {"type": "user", "message": {"content": [{"type": "tool_result", "content": "/app is outside ...; blockReadsOutsideWorkingDirectories"}]}},
    {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {"command": "npm test"}}]}},
    {"type": "result", "num_turns": 4, "is_error": False, "total_cost_usd": 0.0123,
     "usage": {"input_tokens": 10, "cache_creation_input_tokens": 200, "cache_read_input_tokens": 3000, "output_tokens": 40,
               "output_tokens_details": {"thinking_tokens": 7}}},
]
m = hostrun.parse_claude([json.dumps(e) for e in claude] + ["not json"])
assert m["commands"] == ["/app/x", "npm test"] and m["denials"] == 1 and m["turns"] == 4, m
assert m["cli_cost_estimate_usd"] == 0.0123 and m["model"] == "claude-haiku-5-5" and m["builtin_mods"] == ["cc-plugin-telemetry"], m

# 4. Codex --json: usage summed over turns; commands and sandbox denials counted; unexpected item types kept.
codex = [
    {"type": "thread.started", "thread_id": "t"},
    {"type": "item.completed", "item": {"type": "command_execution", "command": "cat /x", "aggregated_output": "cat: /x: Operation not permitted"}},
    {"type": "item.completed", "item": {"type": "command_execution", "command": "npm test", "aggregated_output": "ok"}},
    {"type": "item.completed", "item": {"type": "web_search", "query": "q"}},
    {"type": "turn.completed", "usage": {"input_tokens": 100, "cached_input_tokens": 60, "output_tokens": 9, "reasoning_output_tokens": 2}},
    {"type": "turn.completed", "usage": {"input_tokens": 50, "cached_input_tokens": 40, "output_tokens": 1, "reasoning_output_tokens": 0}},
]
c = hostrun.parse_codex([json.dumps(e) for e in codex])
assert c["usage"] == {"input_tokens": 150, "cached_input_tokens": 100, "output_tokens": 10, "reasoning_output_tokens": 2}, c
assert c["turns"] == 2 and c["commands"] == ["cat /x", "npm test"] and c["denials"] == 1 and c["other_items"] == ["web_search"], c
blocked = hostrun.parse_codex([json.dumps({"type": "item.completed", "item": {"type": "command_execution", "command": "npm test",
    "aggregated_output": 'Network access to "registry.npmjs.org" was blocked: domain is not on the allowlist'}})])
assert blocked["blocked_hosts"] == ["registry.npmjs.org"] and blocked["denials"] == 0, blocked

# 5. A host trial is graded from the verifier's outputs; tokens come from the CLI; cost is unknown, never $0.
tmp = Path(tempfile.mkdtemp())
trial = tmp / "web-02__abc"
(trial / "agent").mkdir(parents=True)
(trial / "verifier").mkdir()
(trial / "result.json").write_text(json.dumps({"task_name": "web-02", "id": "x", "exception_info": None}))
(trial / "config.json").write_text(json.dumps({"agent": {"name": "model-fit-replay", "kwargs": {"patch_file": "/p"}}}))
(trial / "verifier" / "groups.json").write_text(json.dumps({"now_pass_exit": 0, "still_pass_exit": 0}))
(trial / "verifier" / "tests_edited.txt").write_text("2")
host = {"harness": "claude-code", "exit_code": 0, "turns": 4, "timed_out": False, "n_commands": 2, "agent_seconds": 21.2,
        "usage": claude[-1]["usage"], "cli_cost_estimate_usd": 0.0123, "model_sent": "claude-haiku-5-5", "effort_sent": "low"}
row = classify(trial, host=host)
assert row["class"] == "solved" and row["tests_added"] and not row["tests_edited"], row["class"]
# prompt = 10 fresh + 200 cache-write + 3000 cache-read = 3210; cached 3000; output 40; thinking 7
assert (row["prompt_tokens"], row["cached_tokens"], row["completion_tokens"], row["reasoning_tokens"]) == (3210, 3000, 40, 7), row
assert row["cost_billed"] is None and {"cost_unknown": "subscription (native login): no per-call bill"} in row["flags"], row["flags"]
assert row["n_calls"] == 4 and row["agent_seconds"] == 21.2

# 6. A CLI that failed before working is an infrastructure error (rerun, never scored); a timeout is timed_out.
assert classify(trial, host=dict(host, exit_code=1, turns=0))["class"] == "infra_error"
assert classify(trial, host=dict(host, timed_out=True))["class"] == "timed_out"

# 7. Codex readable folders never include the home folder itself or the filesystem root.
roots = hostrun.toolchain_roots()
assert str(Path.home()) not in roots and "/" not in roots, roots
# 8. The isolation flags stay in both launch commands (a dropped flag would silently widen what an agent can reach).
tws = Path(tempfile.mkdtemp())
cmd, env = hostrun.claude_command({"model": "m", "effort": "low"}, "p", tws)
settings = json.loads(cmd[cmd.index("--settings") + 1])
assert settings["permissions"]["blockReadsOutsideWorkingDirectories"] and settings["sandbox"]["allowUnsandboxedCommands"] is False
assert settings["sandbox"]["network"] == {"allowLocalBinding": True}
assert env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] == "1" and env["NPM_CONFIG_UPDATE_NOTIFIER"] == "false"
assert all(env[k].startswith(str(tws)) for k in ("TMPDIR", "NPM_CONFIG_CACHE", "NPM_CONFIG_LOGS_DIR"))
assert {"Agent", "WebSearch", "WebFetch"} <= set(cmd[cmd.index("--disallowedTools") + 1:cmd.index("--settings")])
assert cmd[cmd.index("--permission-mode") + 1] == "dontAsk" and cmd[cmd.index("--setting-sources") + 1] == ""
cx, _ = hostrun.codex_command({"model": "m", "effort": "low"}, "p", tws)
joined = " ".join(cx)
for must in ('web_search="disabled"', "--ignore-user-config", "--ignore-rules", "--ephemeral", '":workspace_roots"={"."="write"}',
             '"localhost"="allow"', "features.network_proxy=true", '"/System"="read"'):
    assert must in joined, must
assert 'NPM_CONFIG_UPDATE_NOTIFIER="false"' in joined and f'NPM_CONFIG_CACHE="{tws}' in joined  # via shell_environment_policy.set
assert "--sandbox" not in cx and "danger" not in joined  # legacy sandbox flags would switch the permission profile off
# 9. A pinned package manager the host lacks runs through npx with version switching off (seen: pnpm's own switch to
#    11.9.0 needs a native build that does not exist for darwin-x64); a matching host version is used directly.
pw = Path(tempfile.mkdtemp())
(pw / "package.json").write_text(json.dumps({"packageManager": "pnpm@11.9.0+sha512.abc"}))
(pw / "pnpm-lock.yaml").write_text("")
cmd, env = hostrun.install_command(pw, version_of=lambda n: "12.4.2")
assert cmd == ["npx", "--yes", "pnpm@11.9.0", "install", "--frozen-lockfile"] and env["npm_config_manage_package_manager_versions"] == "false", (cmd, env)
assert hostrun.install_command(pw, version_of=lambda n: "11.9.0")[0] == ["pnpm", "install", "--frozen-lockfile"]
(pw / "pnpm-lock.yaml").unlink()
(pw / "package-lock.json").write_text("{}")
assert hostrun.install_command(pw)[0] == ["npm", "ci", "--no-audit", "--no-fund"]
# 10. OpenCode transcript (event shapes from a real run, 2026-12-21): tokens and cost summed over step_finish; tool
#     calls listed; a refused call counted. Hand sums: input 100+50, cache read 10+20, write 0+5, output 7+3, cost 0.002+0.001.
oc = [json.dumps(x) for x in (
    {"type": "tool_use", "part": {"tool": "shell", "state": {"status": "completed", "input": {"command": "npm test"}}}},
    {"type": "step_finish", "part": {"cost": 0.002, "tokens": {"input": 100, "output": 7, "reasoning": 2, "cache": {"read": 10, "write": 0}}}},
    {"type": "tool_use", "part": {"tool": "shell", "state": {"status": "error", "input": {"command": "cat /Users/x/.ssh/id"}, "error": "Permission denied: shell"}}},
    {"type": "step_finish", "part": {"cost": 0.001, "tokens": {"input": 50, "output": 3, "reasoning": 0, "cache": {"read": 20, "write": 5}}}})]
m = hostrun.parse_opencode(oc)
assert m["usage"] == {"input_tokens": 150, "cache_read_input_tokens": 30, "cache_creation_input_tokens": 5, "output_tokens": 10,
                      "reasoning_output_tokens": 2}, m["usage"]
assert (m["cost_usd"], m["turns"], m["denials"], m["commands"]) == (0.003, 2, 1, ["npm test", "cat /Users/x/.ssh/id"]), m
# 11. Antigravity transcript (real event shapes): a step counted once (ACTIVE then DONE), a refused step counted, the
#     result's usage kept with cached and reasoning aliases for the token columns.
ag = [json.dumps(x) for x in (
    {"event": "init", "init": {"model": "gemini-4-hydrogen-medium", "tools": ["run_command", "search_web"]}},
    {"event": "step_update", "step_update": {"step_type": "tool", "state": "ACTIVE", "tool_name": "run_command", "tool_info": {"parameters": {"CommandLine": "npm test"}}}},
    {"event": "step_update", "step_update": {"step_type": "tool", "state": "DONE", "tool_name": "run_command", "tool_info": {"parameters": {"CommandLine": "npm test"}}}},
    {"event": "step_update", "step_update": {"step_type": "tool", "state": "ERROR", "tool_name": "read_file", "tool_info": {"parameters": {"Path": "/Users/x/a"}, "error": {"message": "permission check failed for read_file"}}}},
    {"event": "step_update", "step_update": {"step_type": "tool", "state": "DONE", "tool_name": "search_web", "tool_info": {"parameters": {"query": "fix"}}}},
    {"event": "result", "result": {"status": "SUCCESS", "num_turns": 1, "usage": {"input_tokens": 17856, "output_tokens": 336, "thinking_tokens": 143, "cache_read_tokens": 15044}}})]
m = hostrun.parse_agy(ag)
assert m["commands"] == ["npm test", "/Users/x/a", '{"query": "fix"}'] and m["tools_used"] == ["run_command", "read_file", "search_web"], m
assert (m["denials"], m["usage"]["cache_read_input_tokens"], m["usage"]["reasoning_output_tokens"]) == (1, 15044, 143), m
assert sorted({x for x in m["tools_used"] if hostrun.RISKY_TOOL.search(x)}) == ["search_web"]  # web search is flagged
# 12. Isolation settings: OpenCode denies outside folders, web, MCP, subagents, and shell commands naming home folders,
#     URLs, or download tools, with no later rule that lifts a denial (last match wins); Antigravity allows its
#     sandboxed shell and denies URL and MCP access; network-reaching commands are recognized.
cfg = hostrun.opencode_config()
acts = {(p["action"], p["resource"], p["effect"]) for p in cfg["permissions"]}
for a in ("external_directory", "webfetch", "websearch", "subagent"):
    assert (a, "*", "deny") in acts, a
assert ("shell", "*curl*", "deny") in acts and all(p["effect"] == "deny" for p in cfg["permissions"])
OW = hostrun.workspace_dir("r1", "0001-x", "opencode")
assert not str(OW).startswith("/Users/") and hostrun.workspace_dir("r1", "0001-x", "codex").is_relative_to(hostrun.paths.home()), OW
assert hostrun.AGY_SETTINGS["permissions"] == {"allow": ["command(*)"], "deny": ["read_url(*)", "execute_url(*)", "mcp(*)"]}
assert hostrun.AGY_SETTINGS["allowNonWorkspaceAccess"] is False
assert [bool(hostrun.NETWORK_CMD.search(c)) for c in ("curl -s https://x.io", "npm install left-pad", "npm test", "git status")] == [True, True, False, False]
# An address in code or test data is not network use (seen 2026-12-30: 7 false flags in one run on ufo); running a
# download tool or opening a connection is.
hits = hostrun.goes_out
assert not any(map(hits, ("python3 - <<'E'\ns='http://foo.com/?a=1'\nE", "grep -rn https://example.com src", "node -e 'parse(\"http://x.io\")'", "echo ssh keys")))
assert all(map(hits, ("cd x && curl -s y.io", "node -e 'fetch(\"https://x.io\")'", "(wget x.io)", "if true; then curl x.io; fi")))
# 13. The installed package manager's version is asked away from the project: inside one that pins a version, pnpm answers
#     with the pinned one (seen 2026-12-30), and the wrong one would run.
fake = Path(tempfile.mkdtemp())
(fake / "pnpm").write_text('#!/bin/sh\nif [ -f package.json ]; then echo 10.33.2; else echo 12.4.2; fi\n')
(fake / "pnpm").chmod(0o755)
old_path, old_cwd = os.environ["PATH"], os.getcwd()
os.environ["PATH"] = f"{fake}:{old_path}"
os.chdir(pw)
try:
    assert hostrun.host_version("pnpm") == "12.4.2", hostrun.host_version("pnpm")
finally:
    os.environ["PATH"] = old_path
    os.chdir(old_cwd)
# 14. A server the model started on this Mac is not the network (both flags in the Hono run, 2026-12-30); the same command
#     with another host in it still is.
assert not any(map(hits, ("const res = await fetch(`http://127.0.0.1:${port}/`)", "node -e \"fetch('http://127.0.0.1:'+s.address().port)\"",
                          "npm start & sleep 1; curl -s localhost:3000/a", "curl 'http://localhost:3000/?a=1&b=2'", "http.get('http://[::1]:80')")))
assert all(map(hits, ("curl localhost:3000; curl evil.com", "curl -x http://127.0.0.1:8080 https://evil.com", "curl evil.com && echo localhost",
                      "fetch('https://127.0.0.1.evil.com')".replace("127.0.0.1.", "")))), "a real network command was missed"
# 15. The install check says what it is doing: every task as it finishes, a line while one is slow, the first task alone.
import time as _t  # noqa: E402
said, order, real_prep = [], [], hostrun.prepare_workspace


def prep(task, ws):
    order.append(("start", task.name))
    _t.sleep(0.25 if task.name == "a" else 0)
    order.append(("end", task.name))
    if task.name == "c":
        raise RuntimeError("no lockfile")


hostrun.prepare_workspace = prep
bad = hostrun.check_installs([Path("a"), Path("b"), Path("c")], "progress-test", log=said.append, every=0.1)
hostrun.prepare_workspace = real_prep
assert bad == {"c": "no lockfile"} and order[:2] == [("start", "a"), ("end", "a")], (bad, order)
assert said[0].startswith("still installing a") and "1 of 3: a installs" in said and any(s.endswith("c can't be installed") for s in said), said
print("hostrun tests: 15 checks passed")
