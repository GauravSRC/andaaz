"""Prepare the pinned MIT-licensed Systran/faster-whisper-small conversion."""

import hashlib
import os
import shutil
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

REVISION = "536b0662742c02347bc0e980a01041f333bce120"
HASHES = {
    "model.bin": "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671",
    "config.json": "b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828",
    "tokenizer.json": "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab",
    "vocabulary.txt": "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913",
}


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def prepare(prepared: Path | None = None) -> Path:
    root = Path(os.getenv("WHISPER_ROOT", ".andaaz/models/whisper-small"))
    root.mkdir(exist_ok=True, parents=True)
    for name, expected in HASHES.items():
        target = root / name
        if target.is_file() and digest(target) == expected:
            continue
        if prepared and (prepared / name).is_file():
            local = prepared / name
            if local.is_symlink() or digest(local) != expected:
                raise RuntimeError(f"Invalid prepared artifact {name}")
            shutil.copyfile(local, target)
            continue
        if os.getenv("AWS_LAMBDA_FUNCTION_NAME"):
            raise RuntimeError("Invalid weights. Rebuild the worker image.")
        url = f"https://huggingface.co/Systran/faster-whisper-small/resolve/{REVISION}/{name}"
        with NamedTemporaryFile(dir=root, delete=False) as tmp:
            temp_path = Path(tmp.name)
        try:
            with urlopen(url, timeout=90) as response, temp_path.open("wb") as out:
                while chunk := response.read(1024 * 1024):
                    out.write(chunk)
            if digest(temp_path) != expected:
                raise RuntimeError(f"Checksum failed for {name}")
            temp_path.replace(target)
        finally:
            temp_path.unlink(missing_ok=True)
    return root


if __name__ == "__main__":
    prepare(Path(sys.argv[1]) if len(sys.argv) == 2 else None)
