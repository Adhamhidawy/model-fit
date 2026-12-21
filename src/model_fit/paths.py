"""Where model-fit keeps things.

Package data (read-only, ships with the tool): arm configs, dated price sheets, task packs.
User data (MODEL_FIT_HOME, default ~/.model-fit): runs, fetched price sheets, user arm configs.
"""
import os
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"


def home() -> Path:
    return Path(os.environ.get("MODEL_FIT_HOME") or Path.home() / ".model-fit")


def runs_dir() -> Path:
    return home() / "runs"


def arms_dirs() -> list[Path]:
    """User arm configs first, so a user can add an arm without editing the package."""
    return [home() / "arms", DATA / "arms"]


def prices_dirs() -> list[Path]:
    """Fetched price sheets first, then the dated sheets that ship with the package."""
    return [home() / "prices", DATA / "prices"]


def packs_dir() -> Path:
    return DATA / "packs"


_GENERATED: dict = {}


def arm_config(arm: str) -> Path:
    if "@" in arm:  # an arm from the effort table: validated, its config generated once per process
        if arm not in _GENERATED:
            from . import registry
            _GENERATED[arm] = registry.write_config(arm)
        return _GENERATED[arm]
    for d in arms_dirs():
        p = d / f"{arm}.yaml"
        if p.exists():
            return p
    raise SystemExit(f"no arm config named {arm!r} (looked in {', '.join(str(d) for d in arms_dirs())})")


def list_arms() -> list[str]:
    seen = []
    for d in arms_dirs():
        for p in sorted(d.glob("*.yaml")):
            if p.stem not in seen:
                seen.append(p.stem)
    return seen
