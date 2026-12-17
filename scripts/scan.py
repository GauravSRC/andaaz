"""Check the index, optional release history and frontend artifacts without printing secrets."""

import re
import subprocess
import sys
from pathlib import Path

patterns = re.compile(
    rb"(?:A[KSI]IA[A-Z0-9]{16}|AIza[0-9A-Za-z_-]{35}|gh[pousr]_[A-Za-z0-9]{32,}|"
    rb"github_pat_[\w]{30,}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|"
    rb"X-Amz-Signature=[0-9a-f]{64}|(?:GEMINI_API_KEY|AWS_SECRET_ACCESS_KEY)[ \t]*=[ \t]*['\"]?[\w-]{12,})"
)
bad_path = re.compile(
    r"(^|/)(\.env(?!\.example$)|\.andaaz/|node_modules/|\.venv/|uploads/|\.aws/|"
    r"playwright-report/|test-results/)|\.(pem|key|bin|sqlite|safetensors|mov|webm)$"
)


def git(*args):
    return subprocess.check_output(["git", *args])


def inspect(name, data):
    if bad_path.search(name) or patterns.search(data) or len(data) > 10_000_000:
        raise SystemExit(f"Review suspected sensitive or unnecessary file: {name}")


def main():
    entries = []
    for line in git("ls-files", "-s", "-z").decode().split("\0"):
        if line:
            info, name = line.split("\t", 1)
            entries.append((info.split()[1], name))
    if "--history" in sys.argv:
        for row in git("rev-list", "--objects", "--all").decode().splitlines():
            sha, _, name = row.partition(" ")
            if name:
                entries.append((sha, name))
    data = subprocess.check_output(
        ["git", "cat-file", "--batch"], input="".join(sha + "\n" for sha, _ in entries).encode()
    )
    pos = 0
    for _, name in entries:
        header = data.index(b"\n", pos)
        _, kind, length = data[pos:header].split()
        pos = header + 1
        if kind == b"blob":
            inspect(name, data[pos : pos + int(length)])
        pos += int(length) + 1
    for path in Path("frontend/dist").rglob("*"):
        if path.is_file():
            data = path.read_bytes()
            inspect(path.as_posix(), data)
            if b"GEMINI_API_KEY" in data:
                raise SystemExit("Server setting found in browser bundle")
    print("Secret and artifact checks passed")


if __name__ == "__main__":
    main()
