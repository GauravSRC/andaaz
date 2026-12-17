"""Run the release checks with an isolated demo. No cloud account or model key needed."""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from bootstrap import PYTHON, ROOT
from dev import servers


def check(*command, cwd=ROOT):
    subprocess.run(command, cwd=cwd, check=True)


def main():
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm or not PYTHON.exists():
        raise SystemExit("Install Node and run uv sync --locked --extra media.")
    for name in (
        "GEMINI_API_KEY",
        "GEMINI_FREE_TIER_VERIFIED",
        "AWS_PROFILE",
        "AWS_DEFAULT_PROFILE",
    ):
        os.environ.pop(name, None)
    os.environ.update(APP_MODE="demo", AWS_EC2_METADATA_DISABLED="true", PROCESSING_ENABLED="true")
    with tempfile.TemporaryDirectory() as data:
        os.environ["ANDAAZ_DATA_DIR"] = data
        check(PYTHON, "-m", "ruff", "check", "backend", "scripts", "tests")
        check(PYTHON, "-m", "pytest", "-q")
        check(PYTHON, "scripts/evaluate.py", "--help")
        for step in ["test", "build"]:
            check(npm, "run", step, cwd=ROOT / "frontend")
        check(PYTHON, "scripts/scan.py", "--history")
        with servers("demo", isolated=data):
            check(
                npm, "run", "e2e", "--", "recipes.spec.ts", "login.spec.ts", cwd=ROOT / "frontend"
            )
        clip = Path(data) / "fixture.mp4"
        check(
            "ffmpeg",
            "-loglevel",
            "error",
            "-i",
            "frontend/public/sample.mp4",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=20",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            clip,
        )
        os.environ["ANDAAZ_TEST_VIDEO"] = str(clip)
        with servers("local", isolated=data):
            check(npm, "run", "e2e", "--", "local.spec.ts", cwd=ROOT / "frontend")
    print("All release checks passed.")


if __name__ == "__main__":
    main()
