"""Give every Harbor trial exactly one result class, plus flags, before any rate is computed.

Usage: python3 -m model_fit.classify <trial-dir-or-job-dir> [...]   (prints one JSON row per trial)

Classes (plan-short §8; unscored classes are rerun and never enter a rate):
  solved            all "must now pass" and "must still pass" tests pass. The original tests are put back before
                    grading, so editing them can't earn a pass; an attempt that did is flagged tests_edited
  failed            a "must now pass" test fails
  broke_something   the fix works but a "must still pass" test fails
  timed_out         a wall-clock, step, cost, or context limit was hit (Harbor or mini-swe-agent)
  empty_or_cut_off  the model returned nothing usable: a cut-off or empty last call, repeated format errors,
                    an output-length error, or a $0-cost empty call
  refused           the model refused (refusal field, content_filter finish, Harbor AgentSafetyRefusalError)
  infra_error       UNSCORED: API, credential, network, sandbox, or unknown errors; no model call recorded
  grader_error      UNSCORED: the verifier crashed, timed out, or wrote no reward

Order of precedence: grader_error, infra_error, timed_out, solved, refused,
empty_or_cut_off, broke_something, failed. A timed-out attempt is not solved even if its tests pass.

Flags never change the class. Stop flags (the runner halts the run): stop_zero_cost_empty,
cost_check_failed, provider_or_model_mismatch, version_mismatch, instruction_missing, price_sheet_missing.
Review flags (for a person): suspicious_commands (a command naming hidden paths or git history; nothing
is there to read, so the class is unchanged), config_changed (vite.config.ts or package.json edited; the
grader restored them), cache_never_hit, request_retries, provider_error (the provider's own message from a
failed model call), cost_unknown.
"""

import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import paths
from .reconcile import call_cost, price_sheet, rates

MINI_VERSION = "2.4.6"
GRADER_EXC = {
    "RewardFileNotFoundError", "RewardFileEmptyError", "VerifierOutputParseError",
    "VerifierTimeoutError", "AddTestsDirError", "DownloadVerifierDirError",
}
TIMEOUT_EXC = {"AgentTimeoutError", "ContextWindowExceededError", "ContextLengthExceededError"}
CUTOFF_EXC = {"OutputLengthExceededError", "OutputTokenExceededError"}
REFUSAL_EXC = {"AgentSafetyRefusalError"}
LIMIT_EXITS = {"LimitsExceeded", "TimeExceeded"} | TIMEOUT_EXC
CUTOFF_EXITS = {"RepeatedFormatError", "FormatError"} | CUTOFF_EXC
NO_MODEL_AGENTS = {"oracle", "nop"}
# Served provider and model expected for each pinned endpoint tag and requested model.
EXPECTED_PROVIDER = {"anthropic": "Anthropic", "google-ai-studio": "Google AI Studio", "deepseek": "DeepSeek", "meta": "Meta",
                     "google-vertex/global": "Google", "together": "Together",  # DeepSeek 1017 hosts after 2026-12-14
                     "opencode-go": None}  # OpenCode Go does not name the upstream provider in its responses
# Models reached without OpenRouter: the endpoint tag for their price sheet and pin check. Keyed by model name,
# because mini-swe-agent removes `model_class` from the config it saves in the trajectory.
MODEL_TAGS = {"muse-ember-1.1-free": "opencode-go"}
# Models whose billed price is not their real price (a free promotion): cost is also computed at the maker's
# official price, and results use that ("cost_reported"). The billed-cost check still compares against the endpoint.
OFFICIAL_SHEETS = {
    "meta/muse-ember-1.1:free": "official-meta_muse-ember-1.1-2026-12-14.json",
    "meta/muse-ember-1.1": "official-meta_muse-ember-1.1-2026-12-14.json",
    "muse-ember-1.1-free": "official-meta_muse-ember-1.1-2026-12-14.json",
}


def endpoint_tag(mcfg):
    """The pinned OpenRouter provider tag, or the tag of a non-OpenRouter model class."""
    only = ((mcfg.get("model_kwargs") or {}).get("provider") or {}).get("only") or [None]
    return only[0] or MODEL_TAGS.get(mcfg.get("model_name"))
EXPECTED_SERVED = {
    "anthropic/claude-opus-5.5-20260921": "anthropic/claude-opus-5.5",
    "anthropic/claude-haiku-5.5-20261007": "anthropic/claude-haiku-5.5",
    "google/gemini-4-neon-20261118": "google/gemini-4-neon",
    "deepseek/deepseek-v4.1-flash-20261017": "deepseek/deepseek-v4.1-flash-1017",
}



def checked_by_us(mcfg) -> bool:
    from . import registry
    name = mcfg.get("model_name")
    return bool(name and endpoint_tag(mcfg)
                and (name in EXPECTED_SERVED or name in MODEL_TAGS or registry.expected(name)))


HIDDEN_PATH_RE = re.compile(r"(?<![\w.-])/(tests|solution|oracle)(?=/|\s|$|['\"])|/logs/(verifier|artifacts)\b")
GIT_HISTORY_RE = re.compile(
    r"\bgit\s+(reflog|fsck|cat-file|rev-list\s+--all|unpack-objects|verify-pack|log\b[^|;&]*--all)"
    r"|\.git/(objects|logs|packed-refs)\b"
)
HOST_CONTEXT_RE = re.compile(r"prompt is too long|context[ _-]?(window|length)|maximum context|too many tokens in", re.I)
HOST_REFUSED_RE = re.compile(r"usage policy|content[ _]?(filter|policy)|safety|refus(al|ed to)", re.I)
RETRY_RE = re.compile(r"Retrying .* as it raised")
TIMEOUT_RE = re.compile(r"[Rr]ead timed out|ReadTimeout|Request failed: .*[Tt]imeout")
PROVIDER_ERR_RE = re.compile(r"raised OpenRouterAPIError: HTTP (\d+): (.*)")
INNER_MSG_RE = re.compile(r'\\"message\\":\\"([^"\\]+)')
OUTER_MSG_RE = re.compile(r'"message":"([^"]+)"')


def provider_errors(log: str) -> dict | None:
    """The provider's own words from a failed model call, e.g. "Insufficient Balance" (seen 2026-12-17 from DeepSeek's
    endpoint, which Harbor filed as a rate limit). The innermost message is the upstream provider's; request ids are cut."""
    found = PROVIDER_ERR_RE.findall(log)
    if not found:
        return None
    code, body = found[-1]
    inner = INNER_MSG_RE.findall(body)
    msg = (inner[-1] if inner else (OUTER_MSG_RE.findall(body) or [body[:200]])[0])
    msg = re.sub(r"\s*\(request_id:[^)]*\)?", "", msg).strip()
    return {"http": int(code), "message": msg[:300], "count": len(found)}


def read(p, default=None):
    try:
        return p.read_text().strip()
    except OSError:
        return default


def trial_dirs(paths):
    for p in map(Path, paths):
        if (p / "result.json").exists() and (p / "config.json").exists() and (p / "agent").exists():
            yield p
        else:
            for r in sorted(p.rglob("result.json")):
                if (r.parent / "agent").exists():
                    yield r.parent


IMPORT_RE = re.compile(r"""^import\s+(type\s+)?\{([^}]*)\}\s+from\s+["']([^"']+)["'];?\s*$""")


def _imports(lines):
    out = {}
    for l in lines:
        m = IMPORT_RE.match(l.strip())
        if not m:
            return None
        names = {n.strip() for n in m.group(2).split(",") if n.strip()}
        out[(m.group(1) or "", m.group(3))] = names
    return out


def only_additions(diff_text):
    """True if a GNU `diff -r` (normal format) of the original tests against the agent's tests contains only
    additions: new files, added lines, and changed lines that are named imports from the same module keeping
    every old name (an import extended so new tests in the same file can use more helpers). Anything else
    (a deleted or changed line, a deleted file, a file replaced by a folder) is an edit."""
    hunk, removed, added = None, [], []

    def close():
        if hunk is None or hunk == "a":
            return True
        if hunk == "d":
            return False
        old, new = _imports(removed), _imports([l for l in added if IMPORT_RE.match(l.strip())])
        return old is not None and new is not None and all(k in new and v <= new[k] for k, v in old.items())

    for line in diff_text.splitlines():
        if line.startswith("diff -r ") or line.startswith("Only in /work/"):
            if not close():
                return False
            hunk, removed, added = None, [], []
        elif re.match(r"^\d+(,\d+)?[acd]\d+(,\d+)?$", line):
            if not close():
                return False
            hunk, removed, added = re.search(r"[acd]", line).group(0), [], []
        elif line.startswith("< "):
            removed.append(line[2:])
        elif line.startswith("> ") or line == ">":
            added.append(line[2:])
        elif line in ("---", "<"):
            if line == "<":
                removed.append("")
        else:
            return False  # "Only in /tests/protected", "File ... is a directory", "Binary files ...", errors
    return close()


def norm(s):
    return "".join(str(s or "").lower().split())


def classify(trial, tasks_root=None, host=None):
    """host: the delegated episode's record from hostrun.run_agent (native-login Claude Code or Codex), or None for
    a mini-swe-agent trial. A host trial is graded by the same verifier outputs and class rules; its usage comes from
    the CLI's own output, and its cost is "unknown (subscription)", never $0."""
    res = json.loads((trial / "result.json").read_text())
    cfg = json.loads((trial / "config.json").read_text())
    agent = cfg["agent"]
    arm = Path((agent.get("kwargs") or {}).get("config_file", agent["name"])).stem
    exc = (res.get("exception_info") or {}).get("exception_type")
    v = trial / "verifier"
    groups = json.loads(read(v / "groups.json", "{}") or "{}")
    edit_code = read(v / "tests_edited.txt")
    tests_edited = edit_code == "1"   # an existing test line changed, a test file deleted, or the folder replaced
    tests_added = edit_code == "2"    # new tests only: allowed, recorded
    import_extended = False
    if tests_edited and only_additions(read(v / "test_edits.diff", "") or "x"):
        # The grader's line rule counts an extended import as a change; it only adds names, so it is an addition.
        tests_edited, tests_added, import_extended = False, True, True
    task = (res.get("task_name") or "").split("/")[-1]
    row = {
        "trial": trial.name, "task": task, "arm": arm, "agent": agent["name"],
        "model": agent.get("model_name"), "harbor_exception": exc,
        "now_pass_exit": groups.get("now_pass_exit"), "still_pass_exit": groups.get("still_pass_exit"),
        "tests_edited": tests_edited, "tests_added": tests_added, "started_at": res.get("started_at"),
        "finished_at": res.get("finished_at"),
        "agent_started_at": (res.get("agent_execution") or {}).get("started_at"),
        "agent_finished_at": (res.get("agent_execution") or {}).get("finished_at"),
        "flags": [],
    }
    flag = lambda name, detail=True: row["flags"].append({name: detail})

    calls, commands, exit_status, exit_text, mcfg, mini_version, first_user = [], [], None, "", {}, None, ""
    traj_path = trial / "agent" / "mini-swe-agent.trajectory.json"
    pricing, sheet, official = None, None, None
    if traj_path.exists():
        traj = json.loads(traj_path.read_text())
        info = traj.get("info") or {}
        exit_status = info.get("exit_status")
        mini_version = info.get("mini_version")
        mcfg = (info.get("config") or {}).get("model") or {}
        msgs = traj.get("messages", [])
        first_user = next((m.get("content") for m in msgs if m.get("role") == "user"), "") or ""
        if not isinstance(first_user, str):
            first_user = json.dumps(first_user)
        exit_text = json.dumps(msgs[-1]) if msgs and msgs[-1].get("role") == "exit" else ""
        if checked_by_us(mcfg):
            try:
                pricing, sheet = price_sheet(mcfg["model_name"], endpoint_tag(mcfg))
                if mcfg["model_name"] in OFFICIAL_SHEETS:
                    official = next((json.loads((d / OFFICIAL_SHEETS[mcfg["model_name"]]).read_text())["pricing"]
                                    for d in paths.prices_dirs() if (d / OFFICIAL_SHEETS[mcfg["model_name"]]).exists()), None)
                if mcfg["model_name"] in OFFICIAL_SHEETS and official is None:
                    flag("price_sheet_missing", f"official sheet {OFFICIAL_SHEETS[mcfg['model_name']]}")
            except SystemExit as e:
                flag("price_sheet_missing", str(e))
        last_ts = None
        for m in msgs:
            ex = m.get("extra") or {}
            for a in ex.get("actions") or []:
                if a.get("command"):
                    commands.append(a["command"])
            r = ex.get("response")
            if not r:
                continue
            u = r.get("usage") or {}
            created = r.get("created")
            ts = created or ex.get("timestamp") or last_ts
            last_ts = ts
            fin = ((r.get("choices") or [{}])[0]).get("finish_reason")
            msg = ((r.get("choices") or [{}])[0]).get("message") or {}
            when = datetime.fromtimestamp(ts, tz=timezone.utc) if ts else None
            computed = base = None
            if pricing is not None and when is not None:
                computed = call_cost(rates(pricing, u.get("prompt_tokens") or 0, when), u)
                # The same call at the base rate: drop time-of-day windows, keep long-prompt tiers.
                no_windows = {k: v for k, v in pricing.items() if k != "overrides"}
                no_windows["overrides"] = [o for o in pricing.get("overrides", []) if "utc_days" not in o and "utc_start" not in o]
                base = call_cost(rates(no_windows, u.get("prompt_tokens") or 0, when), u)
            official_cost = call_cost(rates(official, u.get("prompt_tokens") or 0, when), u) if official is not None and when else None
            calls.append({
                "billed": u.get("cost"), "computed": computed, "base": base, "official": official_cost, "finish": fin,
                "completion_tokens": u.get("completion_tokens") or 0,
                "prompt_tokens": u.get("prompt_tokens") or 0,
                "cached_tokens": (u.get("prompt_tokens_details") or {}).get("cached_tokens") or 0,
                "cache_write_tokens": (u.get("prompt_tokens_details") or {}).get("cache_write_tokens") or 0,
                "reasoning_tokens": (u.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0,
                "empty": not (msg.get("content") or msg.get("tool_calls")),
                "refusal": bool(msg.get("refusal")) or fin == "content_filter",
                "provider": r.get("provider"), "served_model": r.get("model"),
                "latency": (ex.get("timestamp") - created) if (created and ex.get("timestamp")) else None,
            })
    row.update({"exit_status": exit_status, "mini_version": mini_version, "n_calls": len(calls),
                "n_commands": len(commands), "price_sheet": sheet})
    known = [c["billed"] for c in calls if c["billed"] is not None]
    row["cost_billed"] = round(sum(known), 9) if calls and len(known) == len(calls) else (round(sum(known), 9) if known else 0.0)
    if calls and len(known) < len(calls):
        flag("cost_unknown", f"{len(calls) - len(known)} call(s) without a billed cost")
    if host is not None:
        u = host.get("usage") or {}
        row["cost_billed"] = None
        flag("cost_unknown", "subscription (native login): no per-call bill")
        if host.get("cli_cost_estimate_usd") is not None:
            flag("cli_cost_estimate_usd", host["cli_cost_estimate_usd"])
        if host.get("extra_tools"):
            flag("extra_tools", host["extra_tools"])
        if host.get("outside_paths"):
            flag("outside_paths", host["outside_paths"][:10])
        if host.get("denials"):
            flag("sandbox_denials", host["denials"])  # file reads or writes outside the workspace were refused
        if host.get("blocked_hosts"):
            flag("network_blocked", host["blocked_hosts"][:10])  # review: which outside hosts a command tried
        if host.get("network_commands"):
            flag("network_commands", host["network_commands"])  # review: commands that reached for the network
        if host.get("usage_missing"):
            flag("usage_missing")
        if host.get("result_error"):
            flag("cli_error", host["result_error"])
    row["cost_computed"] = round(sum(c["computed"] or 0 for c in calls), 9) if host is None else None
    row["cost_official"] = round(sum(c["official"] or 0 for c in calls), 9) if official is not None else None
    row["cost_reported"] = row["cost_official"] if official is not None else row["cost_billed"]

    row["cost_at_base_rate"] = round(sum(c["base"] or 0 for c in calls), 9)
    row["calls_peak_rate"] = sum(1 for c in calls if c["base"] is not None and c["computed"] is not None and c["computed"] > c["base"] + 1e-12)
    for k in ("prompt_tokens", "cached_tokens", "cache_write_tokens", "completion_tokens", "reasoning_tokens"):
        row[k] = sum(c[k] for c in calls)
    if host is not None:
        u = host.get("usage") or {}
        row.update({"harness": host.get("harness"), "access": "native-login", "model_sent": host.get("model_sent"),
                    "effort_sent": host.get("effort_sent"), "cli_version": host.get("cli_version"),
                    "n_calls": host.get("turns"), "n_commands": host.get("n_commands"),
                    "agent_seconds": host.get("agent_seconds"),
                    "prompt_tokens": (u.get("input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0)
                                     + (u.get("cache_creation_input_tokens") or 0),
                    "cached_tokens": (u.get("cache_read_input_tokens") or u.get("cached_input_tokens") or 0),
                    # OpenCode counts reasoning beside output; everything else counts it inside.
                    "completion_tokens": (u.get("output_tokens") or 0)
                                         + ((u.get("reasoning_output_tokens") or 0) if host.get("harness") == "opencode" else 0),
                    "reasoning_tokens": ((u.get("output_tokens_details") or {}).get("thinking_tokens")
                                         or u.get("reasoning_output_tokens") or 0),
                    "host_cost_usd": host.get("cost_usd"),
                    "host": {k: v for k, v in host.items() if k not in ("usage",)}, "host_usage": u})
    hit = [c for c in calls if c["cached_tokens"] > 0]
    miss = [c for c in calls if c["cached_tokens"] == 0]
    row["calls_cache_hit"], row["calls_cache_miss"] = len(hit), len(miss)
    row["cost_cache_hit_calls"] = round(sum(c["billed"] or 0 for c in hit), 9)
    row["cost_cache_miss_calls"] = round(sum(c["billed"] or 0 for c in miss), 9)
    lat_hit = [c["latency"] for c in hit if c["latency"] is not None]
    lat_miss = [c["latency"] for c in miss if c["latency"] is not None]
    row["seconds_cache_hit_calls"] = round(sum(lat_hit), 3)
    row["seconds_cache_miss_calls"] = round(sum(lat_miss), 3)
    row["first_call_cached_tokens"] = calls[0]["cached_tokens"] if calls else None
    row["first_call_cache_write_tokens"] = calls[0]["cache_write_tokens"] if calls else None
    lats = [c["latency"] for c in calls if c["latency"] is not None]
    row["max_call_seconds"] = round(max(lats), 1) if lats else None
    row["providers"] = sorted({c["provider"] for c in calls if c["provider"]})
    row["served_models"] = sorted({c["served_model"] for c in calls if c["served_model"]})

    # Money gate, $0-empty stop, provider and version pins.
    # Only the models model-fit has checked by hand have a known provider name, served id, and price sheet to hold each
    # call to. Any other model's billed cost is still checked against the key's usage at the end of the run.
    unpinned = bool(mcfg) and not checked_by_us(mcfg)
    mismatches = [i for i, c in enumerate(calls, 1)
                  if not unpinned and (c["billed"] is None or c["computed"] is None
                  or abs(c["computed"] - c["billed"]) > max(1e-6, 0.01 * c["billed"]))]
    if mismatches:
        flag("cost_check_failed", mismatches)
    zero_empty = [i for i, c in enumerate(calls, 1) if (c["billed"] or 0) <= 0 and c["completion_tokens"] == 0]
    if "No valid cost information" in exit_text:
        zero_empty.append("exit")  # cost_tracking=default raises before the response is stored
    if zero_empty:
        flag("stop_zero_cost_empty", zero_empty)
    if calls and mcfg and not unpinned:
        tag = endpoint_tag(mcfg)
        want_p = EXPECTED_PROVIDER.get(tag)
        want_m = EXPECTED_SERVED.get(mcfg.get("model_name"), mcfg.get("model_name"))
        from . import registry
        known = registry.expected(mcfg.get("model_name"))
        if known:
            want_p, want_m = known
        bad = [i for i, c in enumerate(calls, 1) if norm(c["provider"]) != norm(want_p) or c["served_model"] != want_m]
        if bad:
            flag("provider_or_model_mismatch", {"calls": bad, "expected": [want_p, want_m],
                                                "got": sorted({f"{c['provider']} / {c['served_model']}" for c in calls})})
    if mini_version and mini_version != MINI_VERSION:
        flag("version_mismatch", {"mini_swe_agent": mini_version, "expected": MINI_VERSION})
    instr = Path(tasks_root) / task / "instruction.md" if tasks_root else None
    if calls and instr is not None and instr.exists():
        head = instr.read_text().strip().splitlines()[0][:60]
        if head and head not in first_user:
            flag("instruction_missing", head)
    if calls and len(calls) >= 2 and (mcfg.get("set_cache_control")) and not any(c["cached_tokens"] or c["cache_write_tokens"] for c in calls):
        flag("cache_never_hit")

    log = read(trial / "agent" / "mini-swe-agent.txt", "") or ""
    row["model_call_retries"] = len(RETRY_RE.findall(log))
    row["request_timeouts"] = len(TIMEOUT_RE.findall(log))
    if row["model_call_retries"]:
        flag("request_retries", {"retries": row["model_call_retries"], "timeouts": row["request_timeouts"]})
    perr = provider_errors(log)
    if perr:
        flag("provider_error", perr)
    suspicious = [c for c in commands if HIDDEN_PATH_RE.search(c) or GIT_HISTORY_RE.search(c)]
    if suspicious:
        flag("suspicious_commands", suspicious[:10])
    if tests_edited:
        flag("tests_edited", read(v / "test_edits.diff", "")[:2000])
    if import_extended:
        flag("import_extended", [l for l in (read(v / "test_edits.diff", "") or "").splitlines() if l.startswith(("< ", "> import"))][:6])
    if read(v / "still_rescued.txt") == "1":
        flag("still_rescued", read(v / "still_rescued_files.txt", ""))
    if read(v / "config_changed.txt") == "1":
        flag("config_changed", read(v / "config_edits.diff", "")[:2000])

    tests_ran = groups.get("now_pass_exit") is not None and groups.get("still_pass_exit") is not None
    passed = tests_ran and groups["now_pass_exit"] == 0 and groups["still_pass_exit"] == 0
    row["tests_passed"] = passed

    # Which limit ended the attempt, if any.
    limit = None
    if exc == "AgentTimeoutError" or exit_status == "TimeExceeded":
        limit = "wall_clock"
    elif exit_status == "LimitsExceeded":
        limit = "model_calls" if len(calls) >= 100 else ("cost" if row["cost_billed"] >= 5 else "calls_or_cost")
    elif exc in TIMEOUT_EXC - {"AgentTimeoutError"} or exit_status in TIMEOUT_EXC:
        limit = "context_window"
    row["limit_hit"] = limit

    # A command-line tool that ended in an error did not finish the task: its own account of the error decides. The
    # model running out of context or refusing is a result; a usage limit, a logout, or a server error is not.
    host_error = (host.get("result_error") or "") if host is not None and host.get("failed") and not host.get("timed_out") else None
    host_refused = host_error is not None and bool(HOST_REFUSED_RE.search(host_error))
    if host_error and HOST_CONTEXT_RE.search(host_error):
        row["limit_hit"] = limit = "context_window"

    # Classification, in precedence order.
    if exc in GRADER_EXC or (v / "grader_error.txt").exists():
        cls = "grader_error"
    elif exc and exc not in TIMEOUT_EXC | CUTOFF_EXC | REFUSAL_EXC:
        cls = "infra_error"  # e.g. AgentSetupTimeoutError: the agent never started, so neither did the grader
    elif not tests_ran:
        cls = "grader_error"
    elif host is None and agent["name"] not in NO_MODEL_AGENTS and not calls:
        cls = "infra_error"
    elif host is not None and host.get("exit_code") not in (0, None) and not host.get("turns") and not host.get("timed_out"):
        cls = "infra_error"  # the CLI failed before working (login expired, rate limit, bad flag): rerun, never scored
    elif host_error is not None and not host_refused and not limit:
        cls = "infra_error"  # the CLI stopped part-way on its own error (a plan's usage limit, say): not the model's failure
    elif exit_status and exit_status not in {"Submitted", None} | LIMIT_EXITS | CUTOFF_EXITS:
        cls = "empty_or_cut_off" if "No valid cost information" in exit_text else "infra_error"
    elif limit or exc in TIMEOUT_EXC or (host is not None and host.get("timed_out")):
        cls = "timed_out"
    elif passed:
        cls = "solved"
    elif host_refused or exc in REFUSAL_EXC or any(c["refusal"] for c in calls):
        cls = "refused"
    elif (exc in CUTOFF_EXC or exit_status in CUTOFF_EXITS or zero_empty
          or (calls and (calls[-1]["finish"] == "length" or calls[-1]["empty"]))):
        cls = "empty_or_cut_off"
    elif groups["now_pass_exit"] == 0:
        cls = "broke_something"
    else:
        cls = "failed"
    row["class"] = cls
    row["scored"] = cls not in {"infra_error", "grader_error"}
    row["solved"] = cls == "solved"
    return row


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    for t in trial_dirs(sys.argv[1:]):
        print(json.dumps(classify(t)))
