"""Validate before inference and decode in the original presentation timebase."""

import json
import math
import os
import shutil
import subprocess
from fractions import Fraction
from functools import lru_cache
from pathlib import Path

from .models import PipelineError, Utterance
from .weights import REVISION, digest, prepare

FORMATS = {
    "video/mp4": ("mov", {"h264", "hevc"}),
    "video/quicktime": ("mov", {"h264", "hevc"}),
    "video/webm": ("matroska", {"vp8", "vp9"}),
}
INVALID = "Use an intact MP4, MOV or WebM recording with narration, up to 1080p and 60 fps."


def tool(name: str, *args, timeout: int = 90) -> bytes:
    exe = shutil.which(name) or shutil.which(name, path=str(Path(".andaaz/bin").absolute()))
    if not exe:
        raise PipelineError("tools_missing", "Install FFmpeg and FFprobe, then retry.")
    try:
        result = subprocess.run(
            [exe, "-v", "error", *map(str, args)],
            check=True,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        raise PipelineError("decode_timeout", "Decoding timed out. Try a shorter clip.") from None
    except subprocess.CalledProcessError:
        raise PipelineError("invalid_media", INVALID) from None
    return result.stdout


def inputs(path: Path, fmt: str) -> list:
    return ["-protocol_whitelist", "file", "-f", fmt, "-i", path]


def validate(path: Path, context: dict) -> dict:
    if not 0 < path.stat().st_size <= int(context.get("max_bytes", 104857600)):
        raise PipelineError("size", "The recording is empty or too large. Trim it and try again.")
    mime = context.get("mime", "video/mp4")
    if mime not in FORMATS:
        raise PipelineError("invalid_media", INVALID)
    fmt, codecs = FORMATS[mime]
    with path.open("rb") as source:
        header = source.read(16)
    if (fmt == "mov" and header[4:8] != b"ftyp") or (
        fmt == "matroska" and not header.startswith(b"\x1aE\xdf\xa3")
    ):
        raise PipelineError("invalid_media", INVALID)
    limit = int(context.get("max_seconds", 180))
    try:
        meta = json.loads(
            tool(
                "ffprobe",
                "-of",
                "json",
                "-show_entries",
                "stream=codec_name,codec_type,width,height,time_base,avg_frame_rate,nb_frames:format=duration,start_time",
                *inputs(path, fmt),
                timeout=15,
            )
        )
        (video,) = [s for s in meta["streams"] if s["codec_type"] == "video"]
        (audio,) = [s for s in meta["streams"] if s["codec_type"] == "audio"]
        duration = float(meta["format"]["duration"])
        origin = float(meta["format"].get("start_time", 0))
        if not 0 < duration <= limit:
            raise PipelineError("duration", f"Upload a recording up to {limit} seconds long.")
        if (
            not math.isfinite(origin)
            or video["codec_name"] not in codecs
            or audio["codec_name"] not in {"aac", "mp3", "vorbis", "opus", "pcm_s16le"}
            or max(video["width"], video["height"]) > 1920
            or min(video["width"], video["height"]) > 1080
            or not 0 < Fraction(video["avg_frame_rate"]) <= 60
            or int(video.get("nb_frames", 0)) > 60 * limit
        ):
            raise ValueError
    except (ValueError, TypeError, KeyError, ZeroDivisionError):
        raise PipelineError("invalid_media", INVALID) from None
    # Force a full decode before handing potentially corrupt media to expensive ASR.
    tool("ffmpeg", "-xerror", "-threads", 2, *inputs(path, fmt), "-t", limit + 1, "-f", "null", "-")
    source_hash = digest(path)
    if context.get("source_hash") and context["source_hash"] != source_hash:
        raise PipelineError("source_changed", "The recording changed. Start a new upload.")
    return {
        "source_id": context["job_id"],
        "source_hash": source_hash,
        "duration": duration,
        "time_base": video["time_base"],
        "origin": origin,
        "format": fmt,
    }


@lru_cache(maxsize=1)
def model():
    from faster_whisper import WhisperModel

    if os.getenv("WHISPER_MODEL", "small") != "small":
        raise PipelineError("model", "Only the pinned multilingual small model is installed.")
    return WhisperModel(
        str(prepare()), device="cpu", compute_type="int8", cpu_threads=2, local_files_only=True
    )


def phrases(segment):
    """Use real word pauses for replay while retaining the original ASR segment."""
    words = segment.words or []
    if not words or "".join(w.word for w in words).strip() != segment.text.strip():
        return [(segment.start, segment.end, segment.text)]
    cuts = [0] + [i for i in range(1, len(words)) if words[i].start - words[i - 1].end >= 1.2]
    if len(cuts) == 1:
        return [(segment.start, segment.end, segment.text)]
    result = []
    for i, start in enumerate(cuts):
        group = words[start : cuts[i + 1] if i + 1 < len(cuts) else len(words)]
        result.append((group[0].start, group[-1].end, "".join(w.word for w in group)))
    return result


def transcribe(path: Path, info: dict, language: str) -> dict:
    import numpy as np

    # Shift by container origin, padding a late audio track instead of moving speech earlier.
    duration = info["duration"]
    pcm = tool(
        "ffmpeg",
        "-y",
        "-copyts",
        "-start_at_zero",
        *inputs(path, info["format"]),
        "-map",
        "0:a:0",
        "-af",
        "aresample=16000:async=1:first_pts=0",
        "-ac",
        1,
        "-t",
        duration,
        "-ar",
        16000,
        "-f",
        "f32le",
        "pipe:1",
    )
    utterances, raw = [], []
    try:
        segments, _ = model().transcribe(
            np.frombuffer(pcm, dtype="<f4").copy(),
            language="hi",
            word_timestamps=True,
            vad_filter=True,
            beam_size=2,
            condition_on_previous_text=False,
        )
        for i, s in enumerate(segments, 1):
            if not s.text.strip() or s.start >= duration or s.end <= s.start:
                continue
            uid = f"u{i}"
            raw.append(
                {
                    "id": uid,
                    "text": s.text,
                    "start": s.start,
                    "end": s.end,
                    "words": [
                        w._asdict() if hasattr(w, "_asdict") else vars(w) for w in s.words or []
                    ],
                }
            )
            parts = phrases(s)
            for j, (start, end, text) in enumerate(parts, 1):
                if not text.strip() or min(end, duration) <= max(0, start):
                    continue
                utterances.append(
                    Utterance(
                        id=uid if len(parts) == 1 else f"{uid}.{j}",
                        source_id=info["source_id"],
                        start=max(0, start),
                        end=min(end, duration),
                        text=text,
                        language=language,
                        provenance=f"faster-whisper:small:{REVISION}:cpu:int8",
                    ).model_dump()
                )
    except PipelineError:
        raise
    except Exception:  # noqa: BLE001 - Translate native library errors without logging ASR data.
        raise PipelineError(
            "asr", "Speech processing failed. Check the pinned model and retry."
        ) from None
    if not utterances:
        raise PipelineError(
            "silence", "No usable narration was detected. Try a clip with clearer speech."
        )
    return {"raw": raw, "utterances": utterances, "revision": REVISION}
