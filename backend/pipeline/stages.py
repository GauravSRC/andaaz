"""Worker entry point. Stage outputs are JSON, except numbered private JPEGs."""

import json
import os
from pathlib import Path

from . import gemini, media, sampling
from .matcher import Matcher, compile_recipe
from .models import Evidence, PipelineError


def run(stage: str, directory: Path, context: dict) -> dict:
    source = directory / "source.mp4"

    def read(name):
        return json.loads((directory / f"{name}.json").read_text(encoding="utf-8"))

    uid = context.get("job_id") or context["id"]
    if stage == "validate":
        return media.validate(source, {**context, "job_id": uid})
    info = read("validate")
    if info["source_id"] != uid:
        raise PipelineError("invalid_source", "The cached recording identity is invalid.")
    if stage == "transcribe":
        return media.transcribe(source, info, context["language"])
    if stage == "frames":
        budget = min(32, int(os.getenv("MAX_FRAMES", "16")))
        return sampling.extract(
            source, info, read("transcribe"), budget, context.get("sampling", "adaptive")
        )
    frames = read("frames")
    if stage == "speech":
        return gemini.speech(context, read("transcribe"), len(frames["frames"]))
    speech = read("speech")
    if stage == "vision":
        return gemini.vision(context, directory, frames, speech["calls"])
    if stage != "match":
        raise ValueError("Unknown pipeline stage")
    vision = read("vision")
    strategy = context.get("matcher", "semantic")
    metadata = {
        "source_hash": info["source_hash"],
        "time_base": info["time_base"],
        "origin": info["origin"],
        "asr": read("transcribe")["revision"],
        "sampling": frames["sampling"],
        "frame_budget": frames["budget"],
        "speech": {k: v for k, v in speech.items() if k != "utterances"},
        "vision": {k: v for k, v in vision.items() if k != "events"},
        "cache_used": context.get("cache_used", False),
    }
    data = Evidence(
        source_id=uid,
        duration=info["duration"],
        utterances=speech["utterances"],
        frames=frames["frames"],
        events=vision["events"],
        metadata=metadata,
    )
    recipe = compile_recipe(
        data, Matcher(strategy=strategy, window=float(os.getenv("MATCH_WINDOW_SECONDS", "12")))
    )
    if not recipe.steps:
        raise PipelineError(
            "no_actions", "No current cooking instructions found. Try a clearer demonstration."
        )
    return recipe.model_dump(mode="json")
