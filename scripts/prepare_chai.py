"""Rebuild the private technique fixture using FFmpeg and kokoro-onnx==0.6.1."""

import hashlib
import json
import subprocess
import urllib.request
import wave
from pathlib import Path

import numpy as np
from kokoro_onnx import Kokoro

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / ".andaaz/demo-media"
SOURCE = "https://upload.wikimedia.org/wikipedia/commons/f/fe/Making_chai_in_Kumbakonam.ogv"
ORIGINAL = "d9b100e6f3aa69c8a36f0394453e7e2e73280252b35b4c782fac84b3dc241842"
LINES = [
    (2.5, "अब गिलास में थोड़ी चाय डालें।"),
    (9, "चाय को एक बर्तन से दूसरे बर्तन में डाल कर मिलाएँ।"),
    (18, "फिर से ऊपर से चाय डालें।"),
    (25, "अब चाय का गिलास सामने रख कर परोसें।"),
]
LABEL = "Licensed cooking footage with added synthetic Hindi narration — demonstration fixture."


def narrate(path):
    files = {
        "kokoro-v1.0.onnx": "7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5",
        "voices-v1.0.bin": "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
    }
    base = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
    for name, expected in files.items():
        target = DIR / name
        if not target.exists():
            urllib.request.urlretrieve(base + name, target)
        with target.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                raise ValueError("Check the voice assets")
    tts = Kokoro(*(str(DIR / name) for name in files))
    rate = 24000
    samples = bytearray()
    for start, line in LINES:
        offset = int(start * rate) * 2
        if len(samples) > offset:
            raise ValueError("Narration overlaps")
        samples.extend(bytes(offset - len(samples)))
        audio, hz = tts.create(line, voice="hf_alpha", speed=0.92, lang="hi")
        if hz != rate:
            raise ValueError("Unexpected voice sample rate")
        samples.extend((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
    if len(samples) > 30 * rate * 2:
        raise ValueError("Narration exceeds the clip")
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, rate, 0, "NONE", ""))
        wav.writeframes(samples)


def main():
    DIR.mkdir(exist_ok=True, parents=True)
    source, target = DIR / "chai.ogv", DIR / "source.mp4"
    if not source.exists():
        urllib.request.urlretrieve(SOURCE, source)
    if hashlib.sha256(source.read_bytes()).hexdigest() != ORIGINAL:
        raise ValueError("Unexpected Commons original")
    narrate(DIR / "hi.wav")
    credit = (
        "Making chai in Kumbakonam by Arian Zwegers, https://creativecommons.org/licenses/by/2.0/ "
        "https://commons.wikimedia.org/wiki/File:Making_chai_in_Kumbakonam.ogv "
        "Excerpt cropped, slowed and dubbed. " + LABEL
    )
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-i",
            str(source),
            "-i",
            str(DIR / "hi.wav"),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-vf",
            "trim=start=11:end=26.9,setpts=2*(PTS-STARTPTS),crop=260:220:190:206,scale=780:660:flags=lanczos,fps=30",
            "-af",
            "loudnorm=I=-17:TP=-2:LRA=7,apad",
            "-ar",
            "48000",
            "-t",
            "31.6",
            "-c:v",
            "libx264",
            "-crf",
            "19",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-metadata",
            "comment=" + credit,
            "-movflags",
            "+faststart",
            str(target),
        ],
        check=True,
    )
    manifest = {
        "credit": credit,
        "source": SOURCE,
        "original_sha256": ORIGINAL,
        "mp4_sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
        "kokoro_hf_alpha_hi_0.92": LINES,
    }
    (DIR / "credits.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf8"
    )


if __name__ == "__main__":
    main()
