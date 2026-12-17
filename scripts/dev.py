"""Run Vite and the local API on loopback. Stop both with Ctrl+C."""

import argparse
import os
import subprocess
import sys
import time
from contextlib import contextmanager
from urllib.error import URLError
from urllib.request import urlopen

if __package__:
    from .bootstrap import PYTHON, ROOT
else:
    from bootstrap import PYTHON, ROOT


@contextmanager
def servers(mode, *, isolated=None):
    from dotenv import dotenv_values

    if not PYTHON.exists():
        raise SystemExit("Run uv sync --locked --extra media first.")
    client = ROOT / "frontend"
    vite = client / "node_modules/vite/bin/vite.js"
    if not vite.exists():
        raise SystemExit("Run npm ci --prefix frontend first.")
    env = os.environ.copy()
    if mode == "local" and not isolated:
        for key, value in dotenv_values(ROOT / ".env", interpolate=False).items():
            if value and key in dotenv_values(ROOT / ".env.example", interpolate=False):
                env.setdefault(key, value)
        if (
            not env.get("GEMINI_API_KEY")
            or env.get("GEMINI_FREE_TIER_VERIFIED", "").lower() != "true"
        ):
            print(
                "Provider unavailable. Configure GEMINI_API_KEY and verify the free tier before uploading.",
                flush=True,
            )
    else:
        env.pop("GEMINI_API_KEY", None)
    env["APP_MODE"] = mode
    if isolated:
        env["ANDAAZ_DATA_DIR"] = str(isolated)
    children = []
    try:
        commands = [
            (
                [
                    str(PYTHON),
                    "-m",
                    "uvicorn",
                    "tests.browser_server:app"
                    if mode == "local" and isolated
                    else "backend.api:app",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    "8000",
                    "--no-access-log",
                    "--no-proxy-headers",
                ],
                ROOT,
                env,
                "http://127.0.0.1:8000/api/config",
            ),
            (
                ["node", str(vite)],
                client,
                {k: v for k, v in os.environ.items() if k != "GEMINI_API_KEY"},
                "http://127.0.0.1:5173/",
            ),
        ]
        for cmd, cwd, environment, url in commands:
            try:
                urlopen(url, timeout=1).close()
            except URLError:
                pass
            else:
                raise SystemExit(
                    f"Already running at {url}. Stop it before starting a new session."
                )
            proc = subprocess.Popen(cmd, cwd=cwd, env=environment)
            children.append(proc)
            for _ in range(120):
                if proc.poll() is not None:
                    raise SystemExit("Startup failed. Check prerequisites and ports 8000 and 5173.")
                try:
                    urlopen(url, timeout=1).close()
                    break
                except URLError:
                    time.sleep(0.2)
            else:
                raise SystemExit("Startup timed out.")
        print(f"Andaaz {mode} at http://127.0.0.1:5173, press Ctrl+C to stop.", flush=True)
        yield children
    finally:
        for child in reversed(children):
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(6)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["local", "demo"], default="demo")
    try:
        with servers(parser.parse_args().mode) as processes:
            while all(p.poll() is None for p in processes):
                time.sleep(0.5)
    except KeyboardInterrupt:
        sys.exit(0)
