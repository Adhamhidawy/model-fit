"""Arms from the effort table (data/models.json): names, refusals, and the generated config each arm runs with.

Arm names:
  <key>@<effort>                       a curated OpenRouter model, e.g. deepseek-1214@high (mini-swe-agent in Docker)
  or.<openrouter-id>@default           any other OpenRouter model, typed as an id or pasted as a page URL; default
                                       effort only (no reasoning field sent) until an effort probe checks its levels
  claude-code.<model>@<effort>         the user's own Claude Code under their login (delegated, on the host)
  codex.<model>@<effort>               the user's own Codex under their login (delegated, on the host)
Refused: an effort the row does not list (or lists only as a candidate), and any floating alias ("latest").
"""
import json
import os
import re
import threading
from pathlib import Path

from . import paths

ALIAS = re.compile(r"(^|[/:@.-])latest($|[/:@.-])", re.I)
URL = re.compile(r"^https?://(?:www\.)?openrouter\.ai/(?:models/)?([\w.-]+/[\w.:-]+?)(?:/[\w-]*)?/?(?:[?#].*)?$")


HOSTS = ("claude-code", "codex", "opencode", "agy")


def table() -> dict:
    user = paths.home() / "models.json"  # a user's own checked rows (written by `model-fit probe-efforts`) win
    base = json.loads((paths.DATA / "models.json").read_text())
    if user.exists():
        extra = json.loads(user.read_text())
        rows = {r["key"]: r for r in base["openrouter"]}
        rows.update({r["key"]: r for r in extra.get("openrouter", [])})
        base["openrouter"] = list(rows.values())
    return base


def openrouter_rows() -> dict:
    return {r["key"]: r for r in table()["openrouter"]}


def parse_model_input(text: str) -> str:
    """An OpenRouter model id from what a user typed: an id, or a model page URL."""
    s = text.strip()
    m = URL.match(s)
    if m:
        s = m.group(1)
    if not re.match(r"^[\w.-]+/[\w.:-]+$", s):
        raise SystemExit(f"not an OpenRouter model id or URL: {text!r}")
    if ALIAS.search(s):
        raise SystemExit(f"{s!r} is a floating alias; pick a dated or versioned id so the run is repeatable")
    return s


def resolve(arm: str) -> dict:
    """Validate an arm name and return its spec. Raises SystemExit with the reason when refused."""
    if ALIAS.search(arm):
        raise SystemExit(f"arm {arm!r}: floating aliases ('latest') are refused; name a versioned model")
    if "@" not in arm:
        raise SystemExit(f"arm {arm!r}: write it as <model>@<effort>, e.g. deepseek-1214@high")
    model, effort = arm.rsplit("@", 1)
    if model.startswith(tuple(h + "." for h in HOSTS)):
        harness, name = model.split(".", 1)
        from . import detect
        m, d = detect.find(harness, name)
        if not d.get("installed"):
            raise SystemExit(f"arm {arm!r}: {harness} is not installed here")
        if m is None:
            raise SystemExit(f"arm {arm!r}: {harness} lists no model {name!r} (see `model-fit models`)"
                             + (f"; {d['error']}" if d.get("error") else ""))
        if m.get("any_variant"):
            if not re.match(r"^[a-z0-9-]+$", effort):
                raise SystemExit(f"arm {arm!r}: write the OpenCode variant as a plain name (e.g. @high), or @default")
        elif effort not in m["efforts"]:
            raise SystemExit(f"arm {arm!r}: effort {effort!r} is not listed for {name} (allowed: {', '.join(m['efforts'])})")
        return {"kind": "host", "harness": harness, "model": name, "effort": effort, "access": "native-login"}
    if model.startswith("or."):
        mid = parse_model_input(model[3:])
        if effort != "default":
            raise SystemExit(f"arm {arm!r}: models outside the curated list run at their default effort until "
                             "`model-fit probe-efforts` checks their levels; use @default")
        return {"kind": "openrouter", "key": model, "id": mid, "price_id": mid, "provider": None, "provider_name": None,
                "served": mid, "effort": None, "cache_control": mid.startswith("anthropic/"), "curated": False}
    row = openrouter_rows().get(model)
    if not row:
        raise SystemExit(f"arm {arm!r}: {model!r} is not in the curated list (`model-fit models`); for another OpenRouter "
                         f"model use or.<id>@default")
    if effort not in row["efforts"]:
        cand = row.get("candidate_efforts") or []
        why = (f"not yet checked (candidates: {', '.join(cand)}; run `model-fit probe-efforts {model}`)" if effort in cand
               else f"allowed: {', '.join(row['efforts']) or 'none checked yet'}")
        raise SystemExit(f"arm {arm!r}: effort {effort!r} is not listed for {row['label']} ({why})")
    return {"kind": "openrouter", "key": model, "id": row["id"], "price_id": row["price_id"], "provider": row["provider"],
            "provider_name": row["provider_name"], "served": row["served"], "effort": effort,
            "cache_control": bool(row.get("cache_control")), "curated": True}


def safe_name(arm: str) -> str:
    return re.sub(r"[^\w.@-]+", "_", arm)


def write_config(arm: str) -> Path:
    """The config the runner uses for this arm, generated into MODEL_FIT_HOME/arms/."""
    spec = resolve(arm)
    out = paths.home() / "arms" / f"{safe_name(arm)}.yaml"
    out.parent.mkdir(parents=True, exist_ok=True)
    if spec["kind"] == "host":
        _write_atomic(out, f"# Arm {arm}: the user's own {spec['harness']} under their login (delegated, on the host).\n"
                           f"harness: {spec['harness']}\nmodel: {spec['model']}\neffort: {spec['effort']}\naccess: native-login\n")
        return out
    lines = [f"# Arm {arm}: mini-swe-agent through OpenRouter, generated from the effort table.",
             "model:", "  model_class: openrouter", f"  model_name: {spec['id']}", "  cost_tracking: ignore_errors"]
    if spec["cache_control"]:
        lines.append("  set_cache_control: default_end")
    lines += ["  model_kwargs:", "    max_tokens: 64000"]
    if spec["provider"]:
        lines += ["    provider:", f'      only: ["{spec["provider"]}"]', "      allow_fallbacks: false"]
    if spec["effort"]:
        lines += ["    reasoning:", f"      effort: {spec['effort']}"]
    lines += ["agent:", "  step_limit: 100", "environment:", "  env:", '    OPENROUTER_API_KEY: ""']
    _write_atomic(out, "\n".join(lines) + "\n")
    return out


def _write_atomic(path: Path, text: str):
    """Readers always see a whole file: write a temp file and rename it over the old one (several episodes of a run
    read an arm's config at once; a plain rewrite let one read it half-written, seen 2026-12-17)."""
    if path.exists() and path.read_text() == text:
        return
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(text)
    os.replace(tmp, path)


def expected(model_id: str):
    """(provider name, served model id) the classifier expects for a dated id sent, from the effort table."""
    for r in table()["openrouter"]:
        if r["id"] == model_id:
            return r["provider_name"], r["served"]
    return None
