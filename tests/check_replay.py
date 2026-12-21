"""Known-good and known-bad checks for the replay path (no model calls; needs Docker and Harbor).
A delegated episode's patch is graded by the replay agent in the task's own container. Three patches go through it:
the reference fix (must be solved), a near-miss wrong solution (must fail), and an empty patch (must fail).
Run: python3 -I tests/check_replay.py [task]   (default web-02-yearly-numbering)"""
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from model_fit import hostrun  # noqa: E402
from model_fit.classify import classify, trial_dirs  # noqa: E402

task = sys.argv[1] if len(sys.argv) > 1 else "web-02-yearly-numbering"
task_dir = ROOT / "src" / "model_fit" / "data" / "packs" / "demo" / task
tmp = Path(tempfile.mkdtemp(prefix="model-fit-replay-"))


def embedded_patch(script: Path) -> bytes:
    m = re.search(r"<<'PATCH_EOF'\n(.*?)\nPATCH_EOF", script.read_text(), re.S)
    assert m, f"no embedded patch in {script}"
    return (m.group(1) + "\n").encode()


wrong = sorted((task_dir / "wrong-solutions").glob("*.sh"))[0]
cases = {"reference": (embedded_patch(task_dir / "solution" / "solve.sh"), "solved"),
         "near-miss": (embedded_patch(wrong), "failed"),
         "empty": (b"", "failed")}
host = {"harness": "claude-code", "model_sent": "none", "effort_sent": "none", "exit_code": 0, "turns": 1,
        "timed_out": False, "usage": {}, "agent_seconds": 0, "n_commands": 0}
results = {}
for name, (patch, want) in cases.items():
    pf = tmp / f"{name}.patch"
    pf.write_bytes(patch)
    job = tmp / f"job-{name}"
    cmd, env_extra = hostrun.replay_command(task_dir, pf, job)
    r = subprocess.run(cmd, capture_output=True, text=True, env={**os.environ, **env_extra})
    trials = list(trial_dirs([job]))
    assert trials, f"{name}: Harbor produced no trial: {(r.stdout + r.stderr)[-800:]}"
    row = classify(trials[0], tasks_root=task_dir.parent, host=host)
    results[name] = row["class"]
    print(f"{name:10} -> {row['class']:16} (expected {want}); now {row['now_pass_exit']}, still {row['still_pass_exit']}, "
          f"flags {[list(f)[0] for f in row['flags']]}")
    assert row["class"] == want, f"{name}: got {row['class']}, expected {want}"
print(f"replay checks: {len(cases)} passed on {task} ({json.dumps(results)})")
