"""Build a small PTS-indexed candidate pool. Motion alone never creates an event."""

import math
import re
import time
from dataclasses import dataclass
from pathlib import Path

from .models import Frame, PipelineError

DEICTIC = re.compile(r"itn[ai]|thod|jab\s+tak|इतना|इतनी|थोड़|जब तक", re.IGNORECASE)


@dataclass
class Candidate:
    frame: Frame
    motion: float
    jpeg: bytes


def select(pool: list[Candidate], hints: list[float], budget: int, method: str) -> list[Candidate]:
    """Both policies use the same distinct candidates and total frame count."""
    if method not in {"uniform", "adaptive"} or not 1 <= budget <= 32:
        raise ValueError("Invalid sampling configuration")
    n = min(budget, len(pool))
    count = n if method == "uniform" else math.ceil(n / 2)
    chosen = []
    remaining = pool.copy()
    for i in range(count):
        pos = i / (count - 1) if count > 1 else 0.5
        target = pool[0].frame.time * (1 - pos) + pool[-1].frame.time * pos
        candidate = min(remaining, key=lambda c: abs(c.frame.time - target))
        chosen.append(candidate)
        remaining.remove(candidate)

    def priority(c: Candidate) -> float:
        t = c.frame.time
        spread = min(1.0, min(abs(t - x.frame.time) for x in chosen) / 2)
        near = max((max(0, 1 - abs(t - h) / 3) for h in hints), default=0)
        return 0.5 * min(1, c.motion / 50) + 0.3 * near + 0.2 * spread

    while len(chosen) < n:
        candidate = max(remaining, key=priority)
        chosen.append(candidate)
        remaining.remove(candidate)
    return sorted(chosen, key=lambda c: c.frame.time)


def extract(path: Path, info: dict, transcript: dict, budget: int, method: str) -> dict:
    import av
    import cv2
    import numpy as np

    pool, fingerprints = [], set()
    previous, next_time = None, 0
    deadline = time.monotonic() + 140
    with av.open(str(path), format=info["format"], options={"protocol_whitelist": "file"}) as media:
        for i, image in enumerate(media.decode(video=0)):
            if time.monotonic() > deadline or i > 10800:
                raise PipelineError("decode_limit", "Too many frames. Try a shorter recording.")
            if image.pts is None:
                continue
            t = float(image.pts * image.time_base) - info["origin"]
            if t < next_time or t > info["duration"]:
                continue
            next_time = t + 0.45
            scale = min(1, 640 / max(image.width, image.height))
            rgb = image.reformat(
                width=max(1, int(image.width * scale)),
                height=max(1, int(image.height * scale)),
                format="bgr24",
            ).to_ndarray()
            rotation = getattr(image, "rotation", 0)
            if rotation:
                rgb = np.rot90(rgb, round(rotation / 90))
            tiny = cv2.resize(rgb, (32, 24), interpolation=cv2.INTER_AREA)
            motion = float(cv2.absdiff(previous, tiny).mean()) if previous is not None else 0
            fingerprint = (tiny // 12).tobytes()
            if fingerprint in fingerprints or (pool and motion < 1):
                continue
            fingerprints.add(fingerprint)
            previous = tiny
            ok, encoded = cv2.imencode(".jpg", rgb, [cv2.IMWRITE_JPEG_QUALITY, 80])
            if ok:
                frame = Frame(id=f"f{i:03d}", source_id=info["source_id"], time=t, pts=image.pts)
                pool.append(Candidate(frame, motion, encoded.tobytes()))
    if not pool:
        raise PipelineError("frames", "No usable video frames found. Try another recording.")
    hints = [
        (u["start"] + u["end"]) / 2 for u in transcript["utterances"] if DEICTIC.search(u["text"])
    ]
    keep = select(pool, hints, budget, method)
    for choice in keep:
        (path.parent / f"{choice.frame.id}.jpg").write_bytes(choice.jpeg)
    return {"frames": [c.frame.model_dump() for c in keep], "sampling": method, "budget": budget}
