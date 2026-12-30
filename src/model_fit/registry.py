"""Model names: what each one means, what is refused, and the generated config it runs with.

Arm names:
  or.<openrouter-id>@<effort>          any OpenRouter model, typed as an id or pasted as a page URL (mini-swe-agent in
                                       Docker). OpenRouter's live list says which efforts it takes; @default sends none
  <key>@<effort>                       a short name for a model checked by hand (data/models.json), e.g.
                                       deepseek-1214@high. These keep older plans working; `model-fit models` lists
                                       the live names
  claude-code.<model>@<effort>         the user's own Claude Code under their login (delegated, on the host)
  codex.<model>@<effort>               the user's own Codex under their login (delegated, on the host)
Refused: an effort the model does not list, and any floating alias ("latest").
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
        from . import catalog, prices
        m = catalog.find(mid)
        if m is None and catalog.load("openrouter")["live"]:
            near = [x for x in catalog.openrouter() if ":" not in x and catalog.family(x)[0] == catalog.family(mid)[0]]
            raise SystemExit(f"OpenRouter lists no model {mid!r}" + (f"; did you mean {', '.join(sorted(near)[-3:])}?" if near else ""))
        if effort != "default" and (m is None or effort not in m["efforts"]):
            raise SystemExit(f"{arm}: effort {effort!r} is not listed for {mid} (allowed: "
                             + ", ".join(["default", *reversed(m["efforts"] if m else [])]) + ")")
        # The dated name is what is sent, so a name that later points at a newer model can't change the run.
        pin = prices.maker_endpoint(m["id"]) if m and ":" not in mid else None
        return {"kind": "openrouter", "key": model, "id": m["slug"] if m and ":" not in mid else mid, "price_id": m["id"] if m else mid,
                "provider": pin[0] if pin else None, "provider_name": pin[1] if pin else None, "served": mid,
                "effort": None if effort == "default" else effort, "cache_control": mid.startswith("anthropic/"),
                "curated": False, "max_tokens": m["max_tokens"] if m else None}
    row = openrouter_rows().get(model)
    if not row:
        raise SystemExit(f"no model named {model!r}. `model-fit models` lists the names; an OpenRouter model is or.<id>@<effort>")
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
    lines += ["  model_kwargs:", f"    max_tokens: {min(64000, spec.get('max_tokens') or 64000)}"]
    if spec["provider"]:
        lines += ["    provider:", f'      only: ["{spec["provider"]}"]', "      allow_fallbacks: false"]
    if spec["effort"]:
        lines += ["    reasoning:", f"      effort: {spec['effort']}"]
    lines += ["agent:", "  step_limit: 100", "environment:", "  env:", '    OPENROUTER_API_KEY: ""']
    _write_atomic(out, "\n".join(lines) + "\n")
    return out


CHEAP = "deepseek-1214@high"


def cheap_model() -> str:
    """The model that runs the chat and drafts task texts: DeepSeek V4.1 Flash 1214 while OpenRouter still lists it,
    then the newest DeepSeek Flash."""
    from . import catalog
    listed = catalog.openrouter()
    if not listed or resolve(CHEAP)["price_id"] in listed:
        return CHEAP
    flash = [m for m in listed.values() if m["id"].startswith("deepseek/") and ":" not in m["id"] and m["coding"]
             and catalog.family(m["id"])[0] == "deepseek-flash"]
    if not flash:
        raise SystemExit("OpenRouter no longer lists the cheap model model-fit uses here: name one with --model or.<id>@default")
    return f"or.{max(flash, key=lambda m: m['released'])['id']}@default"


# --------------------------------------------------------------------------------------------- names people read

BRANDS = {"gpt": "GPT", "glm": "GLM", "deepseek": "DeepSeek", "minimax": "MiniMax", "mimo": "MiMo"}
TOOL_NAMES = {"claude-code": "Claude Code", "codex": "Codex", "opencode": "OpenCode", "agy": "Antigravity", "openrouter": "OpenRouter"}


def pretty(model_id: str) -> str:
    """'claude-opus-5-6' -> 'Claude Opus 5.6', 'opencode-go/deepseek-v4.1-flash' -> 'DeepSeek V4.1 Flash', 'gpt-6.2-sol' ->
    'GPT-6.2 Sol'. A date at the end is left out."""
    out = []
    for w in model_id.split("/")[-1].split("-"):
        if re.fullmatch(r"\d{8}", w):
            continue
        if re.fullmatch(r"\d{1,2}", w) and out and re.fullmatch(r"\d{1,2}", out[-1]):
            out[-1] += "." + w
        elif w:
            out.append(BRANDS.get(w, w[:1].upper() + w[1:]))
    s = " ".join(out)
    return re.sub(r"^(GPT|GLM) (?=\d)", r"\1-", s)


def label(arm: str) -> str:
    """The name shown in results: 'Opus 5.6, medium (Claude Code)'."""
    from . import estimate
    harness, model = estimate.split_arm(arm)
    if "@" not in arm:
        return arm
    effort = arm.rsplit("@", 1)[1]
    if harness == "openrouter":
        row = openrouter_rows().get(model)
        name = row["label"] if row else pretty(model[3:] if model.startswith("or.") else model)
    else:
        if harness == "agy":  # the id carries the effort
            m = re.match(r"^(.*)-(low|medium|high|xhigh|max)$", model)
            model, effort = m.groups() if m else (model, effort)
        name = pretty(model.split("#")[0])
    return name.removeprefix("Claude ") + ("" if effort == "default" else f", {effort}") + f" ({TOOL_NAMES[harness]})"


def labels(arms: list) -> dict:
    """{arm: label}, falling back to the exact names when two would read the same."""
    out = {a: label(a) for a in arms}
    return {a: a if list(out.values()).count(l) > 1 else l for a, l in out.items()}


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
