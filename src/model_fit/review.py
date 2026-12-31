"""Optional review: one self-contained page per run, and the results line that says what was not reviewed.

The rules (plan-short.md, Part 2, "Person steps are required only while we build"):
  1. The automatic checks (gate) always run on every task; a person's review is optional.
  2. The page lists first the tasks where the models disagreed (their solve rates on it differ): a
     broken test there can make a fake gap. Then tasks nobody solved, then tasks with review flags (test edits,
     commands naming hidden paths or git history, reads outside the workspace), then the rest.
  3. The results state what was not reviewed. A task marked broken is never dropped automatically: the results name
     it and say how to drop it (a new plan, because the old one is sealed).
  4. Reviews are stored by the task's content (instruction, tests, reference fix, starting repo) in
     MODEL_FIT_HOME/reviews.jsonl, append-only. A rerun on the same tasks needs no new review; an edited task is
     unreviewed again. Tasks shipped in a model-fit pack count as approved with the pack.

The page holds the hidden tests, so it is for the person only: the skill never opens it.
"""
import difflib
import hashlib
import html
import json
from datetime import datetime, timezone
from pathlib import Path

from . import paths

MAX_OUT = 4000
SKIP_PARTS = {".git", "node_modules", "dist", "coverage", "__pycache__", ".model-fit-host"}
REVIEW_FLAGS = ("tests_edited", "suspicious_commands", "outside_paths", "config_changed", "sandbox_denials",
                "extra_tools", "network_blocked", "network_commands")
GROUPS = ("the models disagreed", "nobody solved it", "review flags", "the rest")


def clip(s, n=MAX_OUT):
    s = s or ""
    return s if len(s) <= n else s[:n] + f"\n... [{len(s) - n} more characters]"


def _files(root: Path) -> dict:
    out = {}
    if root.exists():
        for p in sorted(root.rglob("*")):
            if p.is_file() and not (set(p.relative_to(root).parts) & SKIP_PARTS):
                try:
                    out[p.relative_to(root).as_posix()] = p.read_text()
                except (UnicodeDecodeError, OSError):
                    out[p.relative_to(root).as_posix()] = "[binary]"
    return out


GATED = ("tests", "solution", "environment")  # what the gate checks; it never reads the instruction


def task_hash(task: Path) -> str:
    return content_hash(task)


def content_hash(task: Path, parts=("instruction.md", *GATED)) -> str:
    """The task as a person judges it: the instruction, the tests, the reference fix, and the starting repo. Gate
    results, probes, and proposed texts are left out, so re-gating a task keeps its review."""
    task = Path(task)
    h = hashlib.sha256()
    for part in parts:
        p = task / part
        files = [p] if p.is_file() else sorted(x for x in p.rglob("*") if x.is_file()) if p.exists() else []
        for f in files:
            rel = f.relative_to(task)
            if set(rel.parts) & SKIP_PARTS:
                continue
            h.update(rel.as_posix().encode() + b"\0" + f.read_bytes() + b"\0")
    return h.hexdigest()[:16]


def is_pack_task(task: Path) -> bool:
    """A task shipped inside a model-fit package (any install location: a reinstall moves the package folder)."""
    parts = Path(task).resolve().parts
    return any(parts[i:i + 3] == ("model_fit", "data", "packs") for i in range(len(parts) - 2))


def store() -> Path:
    return paths.home() / "reviews.jsonl"


def load_reviews() -> dict:
    """{task_hash: the latest review row}."""
    out = {}
    if store().exists():
        for line in store().read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                out[r["task_hash"]] = r
    return out


def order(res: dict, rows: list) -> list:
    """[(task, group, reason)] in review order: the models disagreed, nobody solved it, review flags, the rest."""
    dis = set(res["disagreed"])
    out = []
    for t in res["tasks"]:
        mine = [r for r in rows if r.get("task") == t]
        scored = [r for r in mine if r.get("scored", True)]
        flags = sorted({k for r in mine for f in r.get("flags", []) for k in f if k in REVIEW_FLAGS}
                       | ({"tests_edited"} if any(r.get("tests_edited") for r in mine) else set()))
        if t in dis:
            out.append((t, 0, "The models disagreed: " + "; ".join(
                f"{m} solved {c['solved']} of {c['attempts']}" for m, c in res["grid"][t].items() if c) + "."))
        elif scored and not any(r.get("solved") for r in scored):
            out.append((t, 1, "Nobody solved it: check that the task can be solved from its instruction."))
        elif flags:
            out.append((t, 2, "Review flags: " + ", ".join(flags) + "."))
        else:
            out.append((t, 3, "Nothing to look at first: the models agreed, a model solved it, and it has no review flags."))
    return sorted(out, key=lambda x: (x[1], x[0]))


def status(res: dict) -> dict:
    root = Path(res["tasks_root"])
    reviews = load_reviews()
    pack, reviewed, broken = [], [], []
    for t in res["tasks"]:
        if is_pack_task(root / t):
            pack.append(t)
            continue
        r = reviews.get(task_hash(root / t)) if (root / t).exists() else None
        if r:
            reviewed.append(t)
            if r["label"] == "broken":
                broken.append(t)
    ok = set(pack) | set(reviewed)
    return {"tasks": res["tasks"], "pack": pack, "reviewed": reviewed, "broken": broken, "disagreed": res["disagreed"],
            "disagreed_unreviewed": [t for t in res["disagreed"] if t not in ok]}


def changed_since(res: dict) -> list:
    """Tasks that are not what the models got in this run any more (runs from before 0.1.1 didn't record it)."""
    root = Path(res["tasks_root"])
    return [t for t, h in (res.get("task_content") or {}).items() if not (root / t).is_dir() or task_hash(root / t) != h]


def changed_line(res: dict) -> list:
    c = changed_since(res)
    return [f"Changed or gone since this run: {', '.join(c)}. The review page can only show what is there now."] if c else []


def lines(res: dict, details: bool = True) -> list:
    """What was not reviewed, under the results (rule 3). The numbers themselves never change. The short results only
    mention a review when there is something to do."""
    s = status(res)
    if not details:
        du, out = s["disagreed_unreviewed"], []
        if du:
            what = "that task's tests" if len(du) == 1 else "those tasks' tests"
            out.append(f"A broken test can cause a gap like this. To check {what}: model-fit review {res.get('run', '<run>')} --open")
        return out + (changed_line(res) if out else []) + (broken_line(s) if s["broken"] else [])
    n, k = len(s["tasks"]), len(s["pack"]) + len(s["reviewed"])
    if s["pack"] and len(s["pack"]) == n:
        return [f"Review: the {n} task{'s' * (n != 1)} {'come' if n != 1 else 'comes'} from a model-fit pack, approved with the pack."]
    line = f"Review: {k} of {n} tasks reviewed"
    if s["pack"]:
        line += f" ({len(s['pack'])} approved with the pack)"
    d, du = len(s["disagreed"]), s["disagreed_unreviewed"]
    noun = "task where the models disagreed" if d == 1 else "tasks where the models disagreed"
    if not d:
        done = res.get("scored_attempts", 0) >= res.get("expected_attempts", 0)
        line += "; every model solved the same share of attempts on every task." if done and len(res["models"]) > 1 else "."
    elif not du:
        line += f"; the {d} {noun} {'was' if d == 1 else 'were'} reviewed."
    elif len(du) == d:
        line += f"; the {d} {noun} {'was' if d == 1 else 'were'} not: {', '.join(du)}."
    else:
        line += f"; {len(du)} of the {d} {noun} {'was' if len(du) == 1 else 'were'} not: {', '.join(du)}."
    out = [line]
    if du:
        out.append(f"  Review them with: model-fit review {res.get('run', '<run>')}")
    return out + changed_line(res) + (broken_line(s) if s["broken"] else [])


def broken_line(s: dict) -> list:
    it = "it" if len(s["broken"]) == 1 else "them"
    return [f"You marked broken: {', '.join(s['broken'])}. The numbers above still count {it}; to drop {it}, "
            f"write a new plan without {it} and run again."]


# ---------------------------------------------------------------------------------------------------- the page

def _task_item(task: Path, group: int, reason: str) -> dict:
    hidden = {}
    hf, prot = task / "tests" / "hidden_files", task / "tests" / "protected"
    if hf.exists():  # a mined task: what the merged fix changed in each test file
        for f in sorted(p for p in hf.rglob("*") if p.is_file()):
            rel = f.relative_to(hf).as_posix()
            old = prot / rel
            before = old.read_text(errors="ignore").splitlines(keepends=True) if old.exists() else []
            diff = "".join(difflib.unified_diff(before, f.read_text(errors="ignore").splitlines(keepends=True),
                                                f"start/{rel}", f"fix/{rel}", n=3))
            hidden[f"{rel} (what the fix changed; graded as the whole file)"] = clip(diff or "(unchanged)", 20000)
    else:
        hidden = {k: clip(v, 20000) for k, v in _files(task / "tests" / "hidden").items()}
    meta = {}
    toml = (task / "task.toml").read_text() if (task / "task.toml").exists() else ""
    for line in toml.splitlines():
        k = line.split("=")[0].strip() if "=" in line else ""
        if k in ("source_repo", "start_commit", "fix_commit", "instruction_source", "drafted_by", "role", "difficulty"):
            meta[k] = line.split("=", 1)[1].strip().strip('"')
    gate = json.loads((task / "gate.json").read_text()) if (task / "gate.json").exists() else None
    return {"id": f"task:{task.name}", "task": task.name, "task_hash": task_hash(task), "group": GROUPS[group],
            "reason": reason, "meta": meta, "instruction": (task / "instruction.md").read_text(),
            "tests": hidden, "gate": gate, "attempts": []}


def _attempt(row: dict, run_dir: Path, task: Path) -> dict:
    a = {"arm": row.get("arm"), "attempt": row.get("attempt"), "class": row.get("class"),
         "scored": row.get("scored", True), "flags": [k for f in row.get("flags", []) for k in f],
         "commands": [], "diff": "", "tests": {}}
    job = Path(row["job_dir"]) if row.get("job_dir") else None
    host_dir = Path(row["host_dir"]) if row.get("host_dir") else run_dir / "host" / job.parent.parent.name if job else None
    if host_dir and host_dir.is_dir():  # a native-login episode: the CLI's own transcript and the patch it left
        from . import hostrun
        a["diff"] = clip((host_dir / "changes.patch").read_text(errors="ignore"), 12000) if (host_dir / "changes.patch").exists() else ""
        for h, parse in hostrun.PARSERS.items():
            name = "claude.jsonl" if h == "claude-code" else f"{h}.jsonl"
            if (host_dir / name).exists():
                a["commands"] = [clip(str(c), 400) for c in parse((host_dir / name).read_text().splitlines())["commands"]][:200]
    elif job and job.is_dir():  # a mini-swe-agent episode in Harbor: its commands, and its tree against the start
        tp = job / "agent" / "mini-swe-agent.trajectory.json"
        if tp.exists():
            for m in json.loads(tp.read_text()).get("messages", []):
                if m.get("role") == "assistant":
                    a["commands"] += [clip(x.get("command", ""), 400) for x in (m.get("extra") or {}).get("actions") or []]
            a["commands"] = a["commands"][:200]
        start, end = _files(task / "environment" / "repo"), _files(job / "artifacts" / "app")
        diff = []
        for name in sorted(set(start) | set(end)):
            if start.get(name, "") != end.get(name, ""):
                diff.extend(difflib.unified_diff(start.get(name, "").splitlines(), end.get(name, "").splitlines(),
                                                 f"a/{name}", f"b/{name}", lineterm=""))
        a["diff"] = clip("\n".join(diff), 12000)
    if job and (job / "verifier").is_dir():
        v = job / "verifier"
        for label, f in (("tests the fix makes pass", "now_pass.log"), ("tests that must still pass", "still_pass.log")):
            if (v / f).exists():
                txt = (v / f).read_text(errors="ignore")
                a["tests"][label] = txt if len(txt) <= MAX_OUT else "... [earlier output cut]\n" + txt[-MAX_OUT:]
    return a


def page_data(run_dir: Path) -> dict:
    from . import report, results
    res = results.build(run_dir)
    rows = report.load(run_dir / "results.jsonl") + report.load(run_dir / "errors.jsonl")
    root = Path(res["tasks_root"])
    items = []
    changed = set(changed_since(res))
    for t, g, why in order(res, rows):
        if not (root / t).is_dir():
            continue
        why += " This task changed after the run: what you see here is not exactly what the models got." if t in changed else ""
        it = _task_item(root / t, g, why)
        it["attempts"] = [_attempt(r, run_dir, root / t) for r in sorted(
            (r for r in rows if r.get("task") == t), key=lambda r: (str(r.get("arm")), r.get("attempt") or 0))]
        items.append(it)
    ih = hashlib.sha256(json.dumps([(i["id"], i["task_hash"]) for i in items]).encode()).hexdigest()[:16]
    return {"batch": run_dir.name, "items_hash": ih, "items": items, "models": res["models"]}


def build_page(run_dir: Path, out: Path | None = None) -> Path:
    run_dir = Path(run_dir)
    if not (run_dir / "manifest.json").exists():
        raise SystemExit(f"no run at {run_dir}")
    data = page_data(run_dir)
    out = Path(out) if out else run_dir / "review.html"
    if out.exists() and "<title>model-fit review " not in out.read_text(errors="ignore")[:2000]:
        raise SystemExit(f"{out} exists and is not a model-fit review page: give another name with --out")
    blob = json.dumps(data).replace("</", "<\\/")  # nothing in the data can close the script tag
    out.write_text(PAGE.replace("__BATCH__", html.escape(data["batch"])).replace("__DATA__", blob))
    return out


def import_labels(run_dir: Path, labels_path: Path) -> dict:
    """Store the labels a person exported from this run's page. A label for a task that changed since the page was
    built is refused (the person judged a different task)."""
    run_dir = Path(run_dir)
    exp = json.loads(Path(labels_path).read_text())
    from . import results
    res = results.build(run_dir)
    if exp.get("batch") != run_dir.name:
        raise SystemExit(f"these labels are from run {exp.get('batch')!r}, not {run_dir.name!r}")
    root = Path(res["tasks_root"])
    kept, refused = [], []
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    rows = []
    for L in exp.get("labels", []):
        t = L["item_id"].split(":", 1)[1]
        if L.get("label") not in ("fair", "broken") or t not in res["tasks"]:
            refused.append((t, "not a task of this run, or not labeled fair or broken"))
            continue
        cur = task_hash(root / t)
        if cur != L.get("task_hash"):
            refused.append((t, "the task changed after the page was built: build the page again"))
            continue
        rows.append({"task": t, "task_hash": cur, "label": L["label"], "note": L.get("note", ""), "run": run_dir.name,
                     "reviewed_at": L.get("labeled_at") or now})
        kept.append(t)
    if rows:
        store().parent.mkdir(parents=True, exist_ok=True)
        with store().open("a") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")
    return {"stored": kept, "refused": refused}


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:">
<title>model-fit review __BATCH__</title>
<style>
:root{--bg:#fbfaf7;--fg:#1d1d1b;--muted:#6b6a65;--line:#dedbd2;--card:#fff;--pass:#1f7a44;--fail:#b3261e;--code:#f3f1ea;--accent:#3d5a99}
@media (prefers-color-scheme:dark){:root{--bg:#161614;--fg:#ecebe6;--muted:#a3a19a;--line:#34332f;--card:#1f1e1b;--pass:#5cc28a;--fail:#f08a80;--code:#262521;--accent:#9db4ea}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
header{position:sticky;top:0;background:var(--bg);border-bottom:1px solid var(--line);padding:10px 16px;display:flex;gap:12px;align-items:center;flex-wrap:wrap;z-index:2}
.pill{font-size:12px;padding:2px 8px;border:1px solid var(--line);border-radius:99px;color:var(--muted)}
main{max-width:1100px;margin:0 auto;padding:16px 16px 90px}h2{font-size:18px;margin:4px 0 4px}h3{font-size:13px;margin:18px 0 6px;color:var(--muted);text-transform:uppercase;letter-spacing:.04em}
.why{padding:8px 10px;border-left:3px solid var(--accent);background:var(--card);margin:6px 0 10px}
pre{background:var(--code);padding:10px;border-radius:6px;overflow:auto;white-space:pre-wrap;word-break:break-word;font:12.5px/1.45 ui-monospace,Menlo,monospace;margin:4px 0}
table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid var(--line);padding:5px 6px;text-align:left;vertical-align:top;font-size:13.5px}
details{border:1px solid var(--line);border-radius:6px;padding:6px 10px;margin:6px 0;background:var(--card)}summary{cursor:pointer}
.bar{position:fixed;left:0;right:0;bottom:0;background:var(--bg);border-top:1px solid var(--line);padding:10px 16px;display:flex;gap:8px;align-items:center;flex-wrap:wrap}
button{font:inherit;padding:6px 12px;border:1px solid var(--line);background:var(--card);color:var(--fg);border-radius:6px;cursor:pointer}
button.pass{border-color:var(--pass);color:var(--pass)}button.fail{border-color:var(--fail);color:var(--fail)}
textarea{flex:1;min-width:220px;min-height:38px;font:inherit;padding:6px;border:1px solid var(--line);border-radius:6px;background:var(--card);color:var(--fg)}
.label-pass{color:var(--pass);font-weight:600}.label-fail{color:var(--fail);font-weight:600}.kbd{font:12px ui-monospace,monospace;color:var(--muted)}
</style></head><body>
<header><b>Review: __BATCH__</b><span class="pill" id="pos"></span><span class="pill" id="done"></span><span class="pill" id="state"></span>
<span class="kbd">P fair &middot; F broken &middot; N/&rarr; next &middot; B/&larr; back &middot; / note &middot; Esc leave note</span></header>
<main id="item"></main>
<div class="bar"><button class="pass" id="bp">P &mdash; task is fair</button><button class="fail" id="bf">F &mdash; task is broken</button>
<textarea id="note" placeholder="Note: what is wrong with the task (a test that checks something the instruction never asks for, an unsolvable request)"></textarea>
<button id="bb">&larr; Back</button><button id="bn">Next &rarr;</button><button id="bx">Export labels</button></div>
<script id="data" type="application/json">__DATA__</script>
<script>
const D = JSON.parse(document.getElementById('data').textContent);
const KEY = 'model-fit-review:' + D.batch + ':' + D.items_hash;
let labels = {}; try { labels = JSON.parse(localStorage.getItem(KEY) || '{}'); } catch (e) { labels = {}; }
let i = 0;
const el = (t, cls, txt) => { const e = document.createElement(t); if (cls) e.className = cls; if (txt !== undefined) e.textContent = txt; return e; };
const row = (tb, k, v) => { const tr = el('tr'); tr.append(el('th','',k), el('td','',v)); tb.append(tr); };
function save(){ try { localStorage.setItem(KEY, JSON.stringify(labels)); } catch (e) {} }
function render(){
  const it = D.items[i], m = document.getElementById('item'); m.replaceChildren();
  m.append(el('h2', '', it.task), el('div', 'why', 'Listed ' + (i+1) + ' of ' + D.items.length + '. ' + it.reason));
  const meta = el('table'); Object.entries(it.meta).forEach(([k,v]) => row(meta, k, v)); m.append(meta);
  m.append(el('h3','','Instruction (what every setting was given)'), el('pre','',it.instruction));
  m.append(el('h3','','Hidden tests (never shown to the settings under test)'));
  Object.entries(it.tests).forEach(([n,src]) => { const d = el('div','kbd',n); m.append(d, el('pre','',src)); });
  if (it.gate) {
    m.append(el('h3','','Automatic checks (no model calls): ' + (it.gate.admitted ? 'admitted' : 'dropped')));
    const g = el('table');
    (it.gate.start || []).forEach(s => row(g, 'starting code', s.class));
    if (it.gate.reference) row(g, 'reference fix', it.gate.reference.join(', '));
    (it.gate.wrong || []).forEach(w => row(g, 'near-miss ' + w.name, w.class));
    (it.gate.problems || []).forEach(p => row(g, 'problem', p));
    m.append(g);
  }
  m.append(el('h3','','Attempts'));
  it.attempts.forEach(a => {
    const d = el('details'); d.append(el('summary','', a.arm + ' attempt ' + a.attempt + ': ' + a.class + (a.scored ? '' : ' (unscored)') + (a.flags.length ? ' [' + a.flags.join(', ') + ']' : '')));
    d.append(el('div','kbd','Change it left'), el('pre','',a.diff || '(no change)'));
    Object.entries(a.tests).forEach(([k,v]) => d.append(el('div','kbd','Tests: ' + k), el('pre','',v || '(no output)')));
    d.append(el('div','kbd','Commands (' + a.commands.length + ')'), el('pre','',a.commands.map(c => '$ ' + c).join('\n') || '(none recorded)'));
    m.append(d);
  });
  const L = labels[it.id]; document.getElementById('note').value = L ? (L.note || '') : '';
  document.getElementById('pos').textContent = 'task ' + (i+1) + ' of ' + D.items.length;
  document.getElementById('done').textContent = Object.keys(labels).length + ' labeled';
  const st = document.getElementById('state'); st.className = 'pill' + (L ? (L.label === 'fair' ? ' label-pass' : ' label-fail') : '');
  st.textContent = L ? (L.label === 'fair' ? 'fair' : 'broken') : 'not labeled'; window.scrollTo(0,0);
}
function mark(lbl){ const it = D.items[i]; labels[it.id] = {label: lbl, note: document.getElementById('note').value.trim(),
  labeled_at: new Date().toISOString()}; save(); render(); }
function go(d){ keepNote(); i = Math.max(0, Math.min(D.items.length - 1, i + d)); render(); }
function keepNote(){ const it = D.items[i], L = labels[it.id], n = document.getElementById('note').value.trim(); if (L && L.note !== n) { L.note = n; save(); } }
window.buildExport = function(){ keepNote(); return JSON.stringify({batch: D.batch, items_hash: D.items_hash, n_items: D.items.length,
  labels: D.items.filter(it => labels[it.id]).map(it => ({item_id: it.id, task_hash: it.task_hash, label: labels[it.id].label,
  note: labels[it.id].note, labeled_at: labels[it.id].labeled_at}))}, null, 2); };
function exportFile(){ const b = new Blob([window.buildExport()], {type:'application/json'}); const a = document.createElement('a');
  a.href = URL.createObjectURL(b); a.download = 'labels-' + D.batch + '.json'; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000); }
document.getElementById('bp').onclick = () => mark('fair'); document.getElementById('bf').onclick = () => mark('broken');
document.getElementById('bn').onclick = () => go(1); document.getElementById('bb').onclick = () => go(-1); document.getElementById('bx').onclick = exportFile;
document.addEventListener('keydown', e => {
  const inNote = document.activeElement === document.getElementById('note');
  if (inNote) { if (e.key === 'Escape') { keepNote(); document.activeElement.blur(); } return; }
  if (e.metaKey || e.ctrlKey || e.altKey) return;
  const k = e.key.toLowerCase();
  if (k === 'p') mark('fair'); else if (k === 'f') mark('broken'); else if (k === 'n' || e.key === 'ArrowRight') go(1);
  else if (k === 'b' || e.key === 'ArrowLeft') go(-1); else if (e.key === '/') { e.preventDefault(); document.getElementById('note').focus(); }
});
render();
</script></body></html>
"""
