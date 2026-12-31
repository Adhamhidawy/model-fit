"""Run a seeded schedule of (arm, task, attempt) episodes, one Harbor trial each, under the stop rules.

Used by `model-fit run`; callable directly as main(argv) with these flags:
  --run-id ID --out DIR --arms A1,A2 --tasks t1,t2 --tasks-root DIR --cap USD --high-end ARM=USD,...
  [--attempts N] [--first-attempt 1] [--seed S] [--concurrency 2] [--label TEXT] [--stop-at ISO]
  [--attempt-cost-limit USD] [--resume]

Writes, in DIR (append-only):
  manifest.json        pins (arm configs and hashes, Harbor and mini-swe-agent versions, model-fit version and
                       file hashes, image digests, task hashes, price sheets), seed, the schedule in run order,
                       the command, OpenRouter key usage at the start, times. Never rewritten.
  manifest_final.json  end state: rows spent, key usage at the end and the reconciliation, what did not run
  results.jsonl        one row per scored attempt, appended as each attempt finishes
  errors.jsonl         infra_error and grader_error rows (each cell rerun once, counted, never scored)
  stops.jsonl          any stop rule that fired
Harbor job folders go in DIR/jobs/.

Stop rules: before a paid episode starts, spend plus the per-attempt limit for it and for every running paid episode
must stay within the cap (an attempt stops at its limit, give or take its last model call). An attempt whose cost is
unknown counts at its full limit until the key's own usage shows what it cost; any $0-cost empty call; any record that fails the cost
check; a served provider or model off its pin; a version off its pin; the instruction missing from the prompt;
a missing price sheet; attempts that could not run or be graded above 10% after at least 10 in this session. When a stop fires, episodes
already running are finished and recorded. At the end, OpenRouter's reported key usage must match the rows within
max($0.05, 2%); missing usage is "cost unknown", never zero.

The key comes from keys.get_key() and reaches Harbor only through this process's environment
(--ae OPENROUTER_API_KEY=${OPENROUTER_API_KEY}); it is never written to a file. Every run ends with a key leak check.
"""

import hashlib
import json
import os
import random
import re
import subprocess
import sys
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, as_completed, wait
from datetime import datetime, timezone
from pathlib import Path

from . import __version__, estimate, hostrun, keys, openrouter, paths, registry
from .classify import MINI_VERSION, classify, trial_dirs
from .review import content_hash

HARBOR_VERSION = "0.28.0"
SETTLE_S = 180  # OpenRouter's usage figure for a key can trail the calls by minutes (over 80 s seen 2026-12-31)
HEARTBEAT_S = 60  # a "still working" line this often while episodes run, so a long first image build is not silent
DEFAULT_ATTEMPT_COST_LIMIT = 5.0  # per-attempt stop, passed to mini-swe-agent
RETRY_ATTEMPTS = "3"              # mini-swe-agent retries per model call (its default is 10)
SETUP_TIMEOUT_MULTIPLIER = 2.5    # Harbor's 360 s agent-setup limit -> 900 s
STOP_FLAGS = {"stop_zero_cost_empty", "cost_check_failed", "provider_or_model_mismatch", "version_mismatch",
              "instruction_missing", "price_sheet_missing"}
FLAGS = {"--run-id", "--out", "--arms", "--tasks", "--tasks-root", "--attempts", "--cap", "--high-end",
         "--first-attempt", "--seed", "--concurrency", "--label", "--stop-at", "--attempt-cost-limit", "--priced"}
BOOL_FLAGS = {"--resume"}
LOCK = threading.Lock()
STATE = {"tasks_root": None, "key": None, "attempt_cost_limit": DEFAULT_ATTEMPT_COST_LIMIT, "offline_prices": False}

# Seams for the offline tests.
key_usage = openrouter.key_usage
settled_key_usage = openrouter.settled_key_usage


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha_tree(path: Path):
    h = hashlib.sha256()
    for p in sorted(path.rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts:
            h.update(str(p.relative_to(path)).encode())
            h.update(p.read_bytes())
    return h.hexdigest()[:16]


def cmd_out(cmd):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError:
        return ""
    return (r.stdout.strip().splitlines() or [""])[-1]


def append(path: Path, obj):
    with LOCK:
        with path.open("a") as f:
            f.write(json.dumps(obj) + "\n")


def load(path: Path):
    return [json.loads(l) for l in path.read_text().splitlines() if l.strip()] if path.exists() else []


def is_host_arm(arm):
    return bool(re.search(r"^harness:\s*\S+", paths.arm_config(arm).read_text(), re.M))


def model_of(arm):
    text = paths.arm_config(arm).read_text()
    if is_host_arm(arm):
        return hostrun.arm_spec(text)["model"]
    return re.search(r"^\s*model_name:\s*(\S+)", text, re.M).group(1)


def host_cli_versions(arms):
    binaries = {"claude-code": "claude", "codex": "codex", "opencode": "opencode", "agy": "agy"}
    harnesses = sorted({hostrun.arm_spec(paths.arm_config(a).read_text())["harness"] for a in arms if is_host_arm(a)})
    return {h: cmd_out([binaries[h], "--version"]) for h in harnesses}


def fresh(folder: Path) -> Path:
    """A folder name no earlier try used: after an interruption the same attempt runs again, and its old, unfinished
    folder must not be read as the new result."""
    n, out = 1, folder
    while out.exists():
        n += 1
        out = folder.with_name(f"{folder.name}-try{n}")
    return out


def run_host(entry, run_id, out):
    """A delegated episode: the user's own CLI in a fresh workspace, then the patch graded in the task's container."""
    arm, task, attempt, seq = entry["arm"], entry["task"], entry["attempt"], entry["seq"]
    spec = hostrun.arm_spec(paths.arm_config(arm).read_text())
    task_dir = STATE["tasks_root"] / task
    job = fresh(out / "jobs" / f"{seq:04d}-{registry.safe_name(arm)}-{task}-a{attempt}")
    name = job.name
    ws = hostrun.workspace_dir(run_id, name, spec["harness"])
    host_dir = out / "host" / name
    host_dir.mkdir(parents=True, exist_ok=True)
    started = now()
    try:
        base = hostrun.prepare_workspace(task_dir, ws)
    except Exception as e:
        return {"arm": arm, "task": task, "attempt": attempt, "seq": seq, "class": "infra_error", "scored": False,
                "solved": False, "cost_billed": None, "run_started": started,
                "flags": [{"workspace_setup_failed": str(e)[-800:]}, {"cost_unknown": "subscription (native login)"}]}
    prompt, n_moved = hostrun.adapt_instruction((task_dir / "instruction.md").read_text(), ws)
    meta = hostrun.run_agent(spec, ws, prompt, host_dir, hostrun.agent_timeout(task_dir))
    meta["instruction_paths_moved"] = n_moved  # "/app" in the task text now names this workspace
    patch = host_dir / "changes.patch"
    meta["patch_bytes"] = hostrun.write_patch(ws, base, patch)
    (host_dir / "meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    cmd, env_extra = hostrun.replay_command(task_dir, patch, job)
    r = subprocess.run(cmd, capture_output=True, text=True, env={**os.environ, **env_extra})
    hostrun.remove_workspace(ws)  # the patch and transcript are kept; the workspace (with node_modules) is not
    trials = list(trial_dirs([job]))
    if not trials:
        return {"arm": arm, "task": task, "attempt": attempt, "seq": seq, "class": "infra_error", "scored": False,
                "solved": False, "cost_billed": None, "run_started": started, "host": meta,
                "flags": [{"harbor_failed": (r.stdout + r.stderr)[-1500:]}, {"cost_unknown": "subscription (native login)"}]}
    row = classify(trials[0], tasks_root=STATE["tasks_root"], host=meta)
    res = json.loads((trials[0] / "result.json").read_text())
    row.update({"arm": arm, "trial_id": res["id"], "job_dir": str(trials[0]), "host_dir": str(host_dir),
                "attempt": attempt, "seq": seq, "task": task, "run_started": started})
    return row


def base_images(task_dirs):
    out = set()
    for d in task_dirs:
        df = d / "environment" / "Dockerfile"
        if df.exists():
            out.update(m.group(1) for m in re.finditer(r"^FROM\s+(\S+)", df.read_text(), re.M))
    return sorted(out)


def run_one(entry, run_id, out):
    if is_host_arm(entry["arm"]):
        return run_host(entry, run_id, out)
    arm, task, attempt, seq = entry["arm"], entry["task"], entry["attempt"], entry["seq"]
    job = fresh(out / "jobs" / f"{seq:04d}-{registry.safe_name(arm)}-{task}-a{attempt}")
    cmd = ["harbor", "run", "-p", str(STATE["tasks_root"] / task), "-a", "mini-swe-agent", "-m", model_of(arm),
           "--skip-model-parsing-and-provider-mapping",
           "--ae", "OPENROUTER_API_KEY=${OPENROUTER_API_KEY}",
           "--ae", f"MSWEA_MODEL_RETRY_STOP_AFTER_ATTEMPT={RETRY_ATTEMPTS}",
           "--ak", f"version={MINI_VERSION}", "--ak", f"config_file={paths.arm_config(arm)}",
           "--ak", f"cost_limit={STATE['attempt_cost_limit']:g}",
           "--agent-setup-timeout-multiplier", str(SETUP_TIMEOUT_MULTIPLIER), "-o", str(job)]
    started = now()
    env = {**os.environ, "OPENROUTER_API_KEY": STATE["key"] or "", "MSWEA_API_KEY": ""}
    r = subprocess.run(cmd, capture_output=True, text=True, env=env)
    trials = list(trial_dirs([job]))
    if not trials:
        tail = (r.stdout + r.stderr)[-1500:]
        if STATE["key"]:
            tail = tail.replace(STATE["key"], "[key]")
        return {"arm": arm, "task": task, "attempt": attempt, "seq": seq, "class": "infra_error", "scored": False,
                "solved": False, "cost_billed": None, "run_started": started,
                "flags": [{"harbor_failed": tail}, {"cost_unknown": "no trial folder"}]}
    row = classify(trials[0], tasks_root=STATE["tasks_root"])
    res = json.loads((trials[0] / "result.json").read_text())
    row.update({"arm": arm, "trial_id": res["id"], "job_dir": str(trials[0]), "attempt": attempt, "seq": seq,
                "task": task, "run_started": started})
    return row


def parse(argv):
    a, i = {}, 1
    while i < len(argv):
        k = argv[i]
        if k in BOOL_FLAGS:
            a[k] = True
            i += 1
            continue
        if k not in FLAGS or i + 1 >= len(argv):
            raise SystemExit(f"unknown or incomplete argument: {k}")
        a[k] = argv[i + 1]
        i += 2
    for req in ("--run-id", "--out", "--arms", "--tasks", "--tasks-root", "--cap", "--high-end"):
        if req not in a:
            raise SystemExit(f"missing {req}")
    return a


def same_inputs(manifest: dict, arms: list, tasks: list, run_id: str):
    """A continued run must be the run that was started: the same task contents and model settings. A tool that updated
    itself is allowed (Claude Code does so on its own) but said out loud, and the results name both versions."""
    was = manifest.get("task_content") or {}
    changed = [f"task {t}" for t in tasks if t in was and was[t] != content_hash(STATE["tasks_root"] / t)]
    changed += [f"the settings of {arm}" for arm in arms
                if manifest["arm_configs"][arm]["sha256"] != hashlib.sha256(paths.arm_config(arm).read_bytes()).hexdigest()[:16]]
    if changed:
        raise SystemExit(f"Can't continue {run_id}: {', '.join(changed)} changed since it started, so old and new attempts wouldn't "
                         "be comparable. Start a new run instead (leave out --resume and --run-id).")
    now_v = host_cli_versions(arms)
    for tool, v in (manifest.get("host_clis") or {}).items():
        if now_v.get(tool) and now_v[tool] != v:
            print(f"[{run_id}] note: {tool} was {v} when this run started and is {now_v[tool]} now", file=sys.stderr)


def main(argv):
    a = parse(argv)
    run_id, out = a["--run-id"], Path(a["--out"]).resolve()
    arms, tasks = a["--arms"].split(","), a["--tasks"].split(",")
    attempts, first = int(a.get("--attempts", 1)), int(a.get("--first-attempt", 1))
    cap = float(a["--cap"])
    high = {k: float(v) for k, v in (kv.split("=") for kv in a["--high-end"].split(","))}
    STATE["tasks_root"] = Path(a["--tasks-root"]).resolve()
    STATE["attempt_cost_limit"] = float(a.get("--attempt-cost-limit", DEFAULT_ATTEMPT_COST_LIMIT))
    limit = STATE["attempt_cost_limit"]
    seed, conc = int(a.get("--seed", 20261209)), int(a.get("--concurrency", 2))
    stop_at = datetime.fromisoformat(a["--stop-at"].replace("Z", "+00:00")) if "--stop-at" in a else None
    for arm in arms:
        paths.arm_config(arm)  # resolves (and, for effort-table arms, writes) every config before any episode starts
        if arm not in high:
            raise SystemExit(f"no high-end estimate for arm {arm}")
    for t in tasks:
        if not (STATE["tasks_root"] / t / "task.toml").exists():
            raise SystemExit(f"no task {t} in {STATE['tasks_root']}")
        if re.search(r'^instruction_status\s*=\s*"pending"', (STATE["tasks_root"] / t / "task.toml").read_text(), re.M):
            raise SystemExit(f"task {t}: its instruction is still pending; approve the task text before any run")
    harbor_v = cmd_out(["harbor", "--version"])
    if HARBOR_VERSION not in harbor_v:
        raise SystemExit(f"Harbor {harbor_v!r} is not the pinned {HARBOR_VERSION}: run `model-fit doctor`")
    openrouter_arms = [arm for arm in arms if not is_host_arm(arm)]
    if "@" in "".join(openrouter_arms) and not STATE.get("offline_prices"):
        from . import prices
        for arm in openrouter_arms:
            if "@" in arm:
                prices.ensure(registry.resolve(arm)["price_id"])
    STATE["key"] = keys.get_key()[0]
    if openrouter_arms and not STATE["key"]:
        raise SystemExit("no OpenRouter key: run `model-fit auth`")

    host_arms = [arm for arm in arms if is_host_arm(arm)]
    if host_arms:
        print(f"[{run_id}] checking that {len(tasks)} task{'s' * (len(tasks) != 1)} can be installed on this Mac (free; the first time can take a few minutes)", file=sys.stderr, flush=True)
        bad = hostrun.check_installs([STATE["tasks_root"] / t for t in tasks], run_id,
                                     log=lambda line: print(f"[{run_id}] {line}", file=sys.stderr, flush=True))
        if bad:
            raise SystemExit("No attempt was started, because these tasks can't be installed on this Mac:\n"
                             + "\n".join(f"  {t}: {why}" for t, why in bad.items())
                             + "\nLeave them out with a new plan (model-fit init), or fix the install and run again.")

    out.mkdir(parents=True, exist_ok=True)
    results, errors, stops = out / "results.jsonl", out / "errors.jsonl", out / "stops.jsonl"
    schedule = [{"arm": arm, "task": t, "attempt": k} for arm in arms for t in tasks for k in range(first, first + attempts)]
    random.Random(seed).shuffle(schedule)
    for i, e in enumerate(schedule):
        e["seq"] = i + 1
    if (out / "manifest.json").exists() and not a.get("--resume"):
        raise SystemExit(f"{out} already has a manifest: use a new run id, or --resume (raw data is append-only)")
    if not (out / "manifest.json").exists():
        pkg = Path(__file__).resolve().parent
        manifest = {
            "run_id": run_id, "label": a.get("--label", ""), "started_at": now(), "command": " ".join(argv),
            "stop_at": stop_at.isoformat() if stop_at else None,
            "seed": seed, "concurrency": conc, "cap_usd": cap, "high_end_usd": high, "attempts": attempts,
            "first_attempt": first, "harbor_version": harbor_v, "mini_swe_agent_version": MINI_VERSION,
            "model_fit_version": __version__,
            "model_fit_code": {p.name: hashlib.sha256(p.read_bytes()).hexdigest()[:16] for p in sorted(pkg.glob("*.py"))},
            "image_digests": {img: cmd_out(["docker", "image", "inspect", "--format", "{{index .RepoDigests 0}}", img])
                              for img in base_images([STATE["tasks_root"] / t for t in tasks])},
            "per_attempt_limits": {"model_calls": 100, "cost_usd": limit, "agent_wall_clock": "task.toml [agent] timeout_sec",
                                   "command_timeout_s": 30, "model_call_retries": int(RETRY_ATTEMPTS),
                                   "agent_setup_timeout_s": 360 * SETUP_TIMEOUT_MULTIPLIER,
                                   "tokens": "not enforced (mini-swe-agent has no token limit); tokens are reported per attempt"},
            "arm_configs": {arm: {"model": model_of(arm), "path": str(paths.arm_config(arm)),
                                  "text": paths.arm_config(arm).read_text(),
                                  "sha256": hashlib.sha256(paths.arm_config(arm).read_bytes()).hexdigest()[:16]}
                            for arm in arms},
            "tasks_root": str(STATE["tasks_root"]),
            "tasks": {t: sha_tree(STATE["tasks_root"] / t) for t in tasks},
            "task_content": {t: content_hash(STATE["tasks_root"] / t) for t in tasks},
            "priced_usd": float(a.get("--priced", 0)),
            "price_sheets": {p.name: hashlib.sha256(p.read_bytes()).hexdigest()[:16]
                             for d in paths.prices_dirs() if d.exists() for p in sorted(d.glob("*.json"))},
            "key_source": keys.get_key()[1] if openrouter_arms else "not needed (native-login arms only)",
            "host_clis": host_cli_versions(arms),
            "list_prices": estimate.arm_prices([a for a in arms if is_host_arm(a)]),
            "schedule": schedule,
            "key_usage_before_usd": key_usage() if openrouter_arms else None,
        }
        (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    else:
        manifest = json.loads((out / "manifest.json").read_text())
        if manifest["schedule"] != schedule:
            raise SystemExit("--resume with different arms, tasks, attempts, or seed than the manifest")
        same_inputs(manifest, arms, tasks, run_id)

    done_rows = load(results) + load(errors)
    spent = sum(r.get("cost_billed") or 0 for r in done_rows)
    if a.get("--resume") and openrouter_arms and manifest.get("key_usage_before_usd") is not None:
        # An attempt cut off by the interruption was billed but left no row: count it against the cap.
        used = key_usage()
        if used is not None:
            spent = max(spent, used - manifest["key_usage_before_usd"])
    finished = {(r["arm"], r["task"], r["attempt"]) for r in load(results)}
    # A resumed run starts its error count again: what failed before is tried again, and old errors don't stop it.
    err_count = {}
    held = []  # (when, dollars): attempts whose cost is unknown count at their full limit until the key's usage says more
    queue = [e for e in schedule if (e["arm"], e["task"], e["attempt"]) not in finished]
    done, tried, n_err = len(done_rows), 0, 0
    stopped = threading.Event()
    print(f"[{run_id}] {len(queue)} of {len(schedule)} attempts to run, "
          + (f"cap ${cap:.2f}, spent so far ${spent:.4f}" if openrouter_arms else "all on your own plans"), file=sys.stderr)

    def stop(reason):
        append(stops, {"at": now(), "reason": reason, "spent_usd": round(spent, 6), "done": done})
        stopped.set()
        print(f"[{run_id}] STOP: {reason}", file=sys.stderr)

    def record(entry, fut):
        nonlocal spent, done, tried, n_err
        try:
            row = fut.result()
        except (Exception, SystemExit) as e:  # a harness crash becomes a row, never a lost attempt or an aborted run
            row = {"arm": entry["arm"], "task": entry["task"], "attempt": entry["attempt"], "seq": entry["seq"],
                   "class": "infra_error", "scored": False, "solved": False, "cost_billed": None,
                   "flags": [{"harness_exception": f"{type(e).__name__}: {e}"}, {"cost_unknown": "harness crashed"}]}
        if stopped.is_set():
            row.setdefault("flags", []).append({"finished_after_stop": True})
        spent += row.get("cost_billed") or 0.0
        if entry["arm"] in openrouter_arms and (row.get("cost_billed") is None or any("cost_unknown" in f for f in row.get("flags", []))):
            held.append((time.time(), max(0.0, limit - (row.get("cost_billed") or 0.0))))
        done += 1
        tried += 1
        if row["scored"]:
            append(results, row)
        else:
            n_err += 1
            append(errors, row)
            key = (entry["arm"], entry["task"], entry["attempt"])
            err_count[key] = err_count.get(key, 0) + 1
            if err_count[key] < 2 and not stopped.is_set():
                queue.append(entry | {"seq": entry["seq"] + 10000})
        flags = {list(f)[0] for f in row.get("flags", [])}
        cost = row.get("cost_billed")
        shown = sorted(flags - {"cost_unknown", "cli_cost_estimate_usd"} if entry["arm"] in host_arms else flags)
        print(f"[{run_id}] {done} of {len(schedule)}: {entry['arm']} {entry['task']} a{entry['attempt']} -> {row['class']}"
              + (f" in {row['agent_seconds']:.0f} s" if entry["arm"] in host_arms and row.get("agent_seconds") else "")
              + ("" if entry["arm"] in host_arms else f" {'$%.4f' % cost if cost is not None else 'cost unknown'} (spent ${spent:.4f})")
              + (f" {shown}" if shown else ""), file=sys.stderr)
        hit = sorted(flags & STOP_FLAGS)
        if hit and not stopped.is_set():
            stop(f"{', '.join(hit)} in {entry['arm']} {entry['task']} a{entry['attempt']}")
        elif tried >= 10 and n_err / tried > 0.10 and not stopped.is_set():
            stop(f"{n_err} of {tried} attempts could not run or be graded (the limit is 1 in 10)")

    halt_new = False  # set when the stop time passes: no new episodes, running ones finish normally

    def past_stop_time():
        nonlocal halt_new
        if stop_at and datetime.now(timezone.utc) >= stop_at:
            if not halt_new:
                append(stops, {"at": now(), "reason": f"stop time {stop_at.isoformat()} reached: no new episodes",
                               "spent_usd": round(spent, 6), "done": done})
                print(f"[{run_id}] stop time reached; finishing running episodes", file=sys.stderr)
            halt_new = True
        return halt_new

    def reserve(entry):
        return 0.0 if entry["arm"] not in openrouter_arms else limit

    def settle():
        """Replace held amounts with what the key was really billed. Only a figure above the spend already known shows
        that OpenRouter has counted the attempt; an older one would hide it."""
        nonlocal spent
        before = manifest.get("key_usage_before_usd")
        if held and time.time() - held[-1][0] >= SETTLE_S and before is not None:
            used = key_usage()
            if used is not None and used - before > spent + 1e-9:
                spent = used - before
                held.clear()

    built, loop_start = {}, datetime.now(timezone.utc)
    with ThreadPoolExecutor(max_workers=conc) as pool:
        running = {}
        while (queue or running) and not stopped.is_set():
            while queue and len(running) < conc and not stopped.is_set() and not past_stop_time():
                nxt = queue[0]
                if reserve(nxt):
                    settle()
                if reserve(nxt) and spent + sum(x for _, x in held) + sum(map(reserve, running.values())) + reserve(nxt) > cap + 1e-9:
                    if not running and held and time.time() - held[-1][0] < SETTLE_S:
                        print(f"[{run_id}] waiting for OpenRouter to report what the last attempt cost (up to 3 minutes)", file=sys.stderr, flush=True)
                        time.sleep(max(0.0, SETTLE_S - (time.time() - held[-1][0])))
                        continue
                    if not running and held:
                        stop("OpenRouter hasn't reported what an attempt cost, so the cap can't be checked. Continue later with --resume")
                    elif not running:
                        stop(f"the next attempt ({nxt['arm']}) could pass the ${cap:g} cap: ${spent:.4f} spent, and one "
                             f"attempt may cost up to ${limit:g}")
                    break
                queue.pop(0)
                print(f"[{run_id}] started {nxt['seq']}: {nxt['arm']} {nxt['task']} a{nxt['attempt']}"
                      + ("" if built.get(nxt["task"]) else " (its first attempt builds the task's Docker image, which can take several minutes)"),
                      file=sys.stderr, flush=True)
                built[nxt["task"]] = True
                running[pool.submit(run_one, nxt, run_id, out)] = nxt
            if not running:
                break
            finished, _ = wait(list(running), timeout=HEARTBEAT_S, return_when=FIRST_COMPLETED)
            if not finished:
                mins = (datetime.now(timezone.utc) - loop_start).total_seconds() / 60
                print(f"[{run_id}] still working: {len(running)} episode(s) running, {mins:.0f} min since the run began",
                      file=sys.stderr, flush=True)
                continue
            for fut in finished:
                record(running.pop(fut), fut)
        for fut in as_completed(list(running)):  # a stop never abandons a paid attempt that is still running
            record(running.pop(fut), fut)

    rows_spent = sum(r.get("cost_billed") or 0 for r in load(results) + load(errors))
    unknown = [r for r in load(results) + load(errors) if any("cost_unknown" in f for f in r.get("flags", []))]
    before = manifest.get("key_usage_before_usd")
    if openrouter_arms:
        print(f"[{run_id}] checking the cost against your key's usage; OpenRouter can take up to 3 minutes to report it", file=sys.stderr, flush=True)
        after = settled_key_usage((before or 0) + rows_spent) if before is not None else key_usage()
        delta = (after - before) if (after is not None and before is not None) else None
        ok = delta is not None and abs(delta - rows_spent) <= max(0.05, 0.02 * rows_spent)
    else:
        after = delta = None
        ok = None  # nothing was billed through OpenRouter; subscription arms have no per-call bill to reconcile
    leak = keys.leak_check([out], STATE["key"])
    final = {"finished_at": now(), "episodes_recorded": done, "spent_usd_from_rows": round(rows_spent, 6),
             "rows_with_unknown_cost": len(unknown), "key_usage_before_usd": before, "key_usage_after_usd": after,
             "key_usage_delta_usd": round(delta, 6) if delta is not None else None,
             "reconciled_with_key_usage": ok,
             "reconciliation": "key usage change" if openrouter_arms else "not applicable (native-login arms only)",
             "halted_at_stop_time": halt_new, "key_leak_check": leak,
             "not_run": [e for e in queue], "stopped": stopped.is_set()}
    (out / "manifest_final.json").write_text(json.dumps(final, indent=2) + "\n")
    if ok is False:
        append(stops, {"at": now(), "reason": f"spend does not reconcile: rows ${rows_spent:.4f}, key usage change {delta}",
                       "spent_usd": round(rows_spent, 6), "done": done})
    print(f"[{run_id}] done: {done} attempt{'s' * (done != 1)}" + (f", {len(queue)} not run" if queue else "")
          + (f"; ${rows_spent:.4f} spent, key usage changed by {'?' if delta is None else f'${delta:.4f}'}; {leak}" if openrouter_arms else ""), file=sys.stderr)
    return final
