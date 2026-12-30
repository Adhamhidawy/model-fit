"""Review page and optional-review rules, with values worked out by hand.

Fixture: 5 own tasks (x-dec, y-dec, c-nobody, b-flag, a-rest) and two models, "inc" and "ch",
1 attempt each:
  x-dec   inc solved, ch failed   -> the models disagreed
  y-dec   inc failed, ch solved   -> the models disagreed
  c-nobody  both failed             -> still failing, nobody solved it
  b-flag    both solved, ch's row carries suspicious_commands -> review flags
  a-rest    both solved             -> the rest
Expected order (group, then name): x-dec, y-dec, c-nobody, b-flag, a-rest. The names sort the other way
alphabetically, so an order by name alone fails check 1.
"""
import json
import os
import sys
import tempfile
from pathlib import Path

HOME = Path(tempfile.mkdtemp(prefix="mf-review-home-"))
os.environ["MODEL_FIT_HOME"] = str(HOME)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
__import__("os").environ["MODEL_FIT_OFFLINE"] = "1"  # no test touches the network
from model_fit import results, review  # noqa: E402

ROOT = Path(tempfile.mkdtemp(prefix="mf-review-tasks-"))
TASKS = ["x-dec", "y-dec", "c-nobody", "b-flag", "a-rest"]
for t in TASKS:
    d = ROOT / t
    (d / "tests" / "hidden").mkdir(parents=True)
    (d / "environment" / "repo").mkdir(parents=True)
    (d / "instruction.md").write_text(f"Fix {t}.\n")
    (d / "tests" / "hidden" / "a.test.ts").write_text("it('works', () => {})\n")
    (d / "environment" / "repo" / "index.ts").write_text("export const x = 1\n")
    (d / "task.toml").write_text('[metadata]\nsource_repo = "demo"\n')
    (d / "gate.json").write_text(json.dumps({"admitted": True, "gated_at": "2026-12-17"}))

SOLVED = {("inc", "x-dec"): True, ("ch", "x-dec"): False, ("inc", "y-dec"): False, ("ch", "y-dec"): True,
          ("inc", "c-nobody"): False, ("ch", "c-nobody"): False, ("inc", "b-flag"): True, ("ch", "b-flag"): True,
          ("inc", "a-rest"): True, ("ch", "a-rest"): True}
rows = [{"arm": a, "task": t, "attempt": 1, "scored": True, "solved": s, "class": "solved" if s else "failed",
         "cost_billed": 0.01, "flags": [{"suspicious_commands": ["git log"]}] if (a, t) == ("ch", "b-flag") else []}
        for (a, t), s in SOLVED.items()]
run_dir = HOME / "runs" / "run-test"
run_dir.mkdir(parents=True)
(run_dir / "manifest.json").write_text(json.dumps({"arm_configs": {"inc": "x", "ch": "x"}, "tasks": {t: "h" for t in TASKS},
                                                   "attempts": 1, "tasks_root": str(ROOT), "started_at": "2026-12-17T10:00:00+00:00"}))
(run_dir / "results.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
rec = results.build(run_dir)

# 1. Order: tasks where the models disagreed first, then nobody solved, then review flags, then the rest.
got = [t for t, _, _ in review.order(rec, rows)]
assert got == ["x-dec", "y-dec", "c-nobody", "b-flag", "a-rest"], got
assert rec["disagreed"] == ["x-dec", "y-dec"]
reasons = {t: why for t, _, why in review.order(rec, rows)}
assert reasons["x-dec"] == "The models disagreed: inc solved 1 of 1; ch solved 0 of 1.", reasons["x-dec"]
assert reasons["b-flag"] == "Review flags: suspicious_commands.", reasons["b-flag"]

# 2. The "not reviewed" line, nothing reviewed yet (worked by hand: 0 of 5; both disagreed tasks unreviewed).
lines = review.lines(rec)
assert lines == ["Review: 0 of 5 tasks reviewed; the 2 tasks where the models disagreed were not: x-dec, y-dec.",
                 "  Review them with: model-fit review run-test"], lines

# 3. Labels exported from the page (hand-made file): x-dec fair, a-rest broken.
labels = {"batch": "run-test", "labels": [
    {"item_id": "task:x-dec", "task_hash": review.task_hash(ROOT / "x-dec"), "label": "fair", "note": ""},
    {"item_id": "task:a-rest", "task_hash": review.task_hash(ROOT / "a-rest"), "label": "broken", "note": "test checks an unstated rule"}]}
lp = HOME / "labels.json"
lp.write_text(json.dumps(labels))
res = review.import_labels(run_dir, lp)
assert res == {"stored": ["x-dec", "a-rest"], "refused": []}, res
lines = review.lines(rec)
assert lines == ["Review: 2 of 5 tasks reviewed; 1 of the 2 tasks where the models disagreed was not: y-dec.",
                 "  Review them with: model-fit review run-test",
                 "You marked broken: a-rest. The numbers above still count it; to drop it, write a new plan "
                 "without it and run again."], lines

# 4. A label for a task that changed after the page was built is refused; a re-gate keeps the review.
h_before = review.task_hash(ROOT / "y-dec")
(ROOT / "y-dec" / "gate.json").write_text(json.dumps({"admitted": True, "gated_at": "2026-12-18"}))  # a re-gate
assert review.task_hash(ROOT / "y-dec") == h_before, "re-gating a task changed its review hash"
labels2 = {"batch": "run-test", "labels": [{"item_id": "task:y-dec", "task_hash": h_before, "label": "fair", "note": ""}]}
(ROOT / "y-dec" / "instruction.md").write_text("Fix y-dec, edited.\n")
lp.write_text(json.dumps(labels2))
res = review.import_labels(run_dir, lp)
assert res["stored"] == [] and res["refused"][0][0] == "y-dec", res
(ROOT / "y-dec" / "instruction.md").write_text("Fix y-dec.\n")
assert review.task_hash(ROOT / "y-dec") == h_before  # the gate file is not part of the task as judged
res = review.import_labels(run_dir, lp)
assert res["stored"] == ["y-dec"], res
assert review.lines(rec)[0] == "Review: 3 of 5 tasks reviewed; the 2 tasks where the models disagreed were reviewed.", review.lines(rec)

# 5. Labels from another run are refused outright.
lp.write_text(json.dumps({"batch": "run-other", "labels": []}))
try:
    review.import_labels(run_dir, lp)
    raise AssertionError("labels from another run were accepted")
except SystemExit as e:
    assert "run-other" in str(e)

# 6. An edited task is unreviewed again (a rerun on the same task needs no review; a changed one does).
(ROOT / "x-dec" / "tests" / "hidden" / "a.test.ts").write_text("it('works differently', () => {})\n")
assert review.lines(rec)[0] == "Review: 2 of 5 tasks reviewed; 1 of the 2 tasks where the models disagreed was not: x-dec.", review.lines(rec)

# 7. Pack tasks count as approved with the pack.
from model_fit import paths  # noqa: E402
pack = paths.packs_dir() / "demo"
ptasks = sorted(p.name for p in pack.iterdir() if (p / "task.toml").exists())[:3]
prec = dict(rec, tasks=ptasks, tasks_root=str(pack), disagreed=[])
assert review.lines(prec) == ["Review: the 3 tasks come from a model-fit pack, approved with the pack."], review.lines(prec)

# 8. The page: tasks where the models disagreed first in its data, no network (a CSP that allows nothing to load), and no raw "</"
#    from the data inside the script block.
(run_dir / "results.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
out = review.build_page(run_dir)
page = out.read_text()
assert "default-src 'none'" in page
data = json.loads(page.split('<script id="data" type="application/json">')[1].split("</script>")[0])
assert [it["task"] for it in data["items"]] == ["x-dec", "y-dec", "c-nobody", "b-flag", "a-rest"]
assert all(not s.startswith(("http:", "https:")) for s in page.split('src="')[1:]), "the page loads something"

print("review tests: 8 checks passed")
