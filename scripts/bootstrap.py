"""Allow documented 'python scripts/...' commands from a checkout with a synced .venv."""

import os
import site
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENV = ROOT / ".venv"
PYTHON = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def activate():
    if PYTHON.exists():
        lib = VENV / ("Lib" if os.name == "nt" else "lib/python3.12") / "site-packages"
        site.addsitedir(str(lib))
        sys.path.insert(0, str(lib))
    sys.path.insert(0, str(ROOT))
    os.environ["PATH"] = os.pathsep.join(
        [str(ROOT / ".andaaz/bin"), str(PYTHON.parent), os.environ.get("PATH", "")]
    )


activate()
