"""Write plugin/ and the two marketplace files from the packaged skill and commands. Run: python3 -I scripts/build_plugin.py"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from model_fit import __version__, install  # noqa: E402

for rel, text in install.plugin_files(__version__).items():
    (ROOT / rel).parent.mkdir(parents=True, exist_ok=True)
    (ROOT / rel).write_text(text)
    print(rel)
