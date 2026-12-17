"""Prepare private review sheets and score consented recordings without printing media or text."""

import argparse
import json
import os
import re
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

if __name__ == "__main__":
    import bootstrap  # noqa: F401

from pydantic import BaseModel, ConfigDict, Field

from backend import assets, pipeline, worker
from backend.pipeline.matcher import Matcher, compile_recipe
from backend.pipeline.models import Evidence
from backend.store import ROOT, Store

DATA = ROOT / ".andaaz/evaluation"
NA = "not measured"


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    interval: list[float] | None = Field(default=None, min_length=2, max_length=2)
    correct_link: bool | None = None
    cue_expected: bool | None = None
    cue_recovered: bool | None = None
    condition_expected: bool | None = None
    condition_recovered: bool | None = None
    supported_quantity: bool | None = None
    supported_instruction: bool | None = None


class Sheet(BaseModel):
    model_config = ConfigDict(extra="forbid")
    consent: Literal[True]
    source_hash: str = Field(pattern="^[0-9a-f]{64}$")
    split: Literal["development", "held-out"]
    reviews: dict[str, dict[str, Review]]


def variants(recipe):
    evidence = Evidence.model_validate(recipe.model_dump(include=set(Evidence.model_fields)))
    cfg = Matcher.model_validate(recipe.metadata["matcher"])
    if cfg.strategy != "semantic" or recipe.version != 1:
        raise ValueError("Use the primary extraction before edits")
    yield "adaptive", recipe
    yield "nearest", compile_recipe(evidence, cfg.model_copy(update={"strategy": "nearest"}))
    text = evidence.model_copy(update={"frames": [], "events": []})
    yield "transcript", compile_recipe(text, cfg.model_copy(update={"strategy": "transcript"}))


def score(recipe, reviews):
    if not reviews.keys() <= {s.id for s in recipe.steps}:
        raise ValueError("Unknown step")
    counts = Counter()
    ingredients = {i.id: i.quantity for i in recipe.ingredients}
    for step in recipe.steps:
        counts["steps"] += 1
        matched = step.start is not None
        counts["matched" if matched else "abstained"] += 1
        r = reviews.get(step.id, Review())
        if r.correct_link is not None:
            if not matched:
                raise ValueError("Cannot assess a missing link")
            counts["assessed_links"] += 1
            counts["correct"] += int(r.correct_link)
        if r.interval is not None:
            a, b = r.interval
            if not 0 <= a <= b <= recipe.duration:
                raise ValueError("Outside source duration")
            if matched:
                midpoint = (step.start + step.end) / 2
                counts["error_seconds"] += max(a - midpoint, 0, midpoint - b)
                counts["timed"] += 1
        if r.cue_expected and r.cue_recovered is not None:
            if r.cue_recovered and not any(
                event.id in step.evidence_ids and event.state and event.state == step.observed_state
                for event in recipe.events
            ):
                raise ValueError("Missing visual evidence")
            counts["cue_targets"] += 1
            counts["recovered"] += int(r.cue_recovered)
        if r.condition_expected and r.condition_recovered is not None:
            if r.condition_recovered and not (step.cue and step.cue in step.quote):
                raise ValueError("Missing stated condition")
            counts["conditions"] += 1
            counts["stated"] += int(r.condition_recovered)
        if r.supported_quantity is not None:
            if not any(ingredients[k].provenance != "unresolved" for k in step.ingredient_ids):
                raise ValueError("No asserted amount to assess")
            counts["assessed_quantities"] += 1
            counts["unsupported_quantities"] += int(not r.supported_quantity)
        if r.supported_instruction is not None:
            counts["assessed_instructions"] += 1
            counts["unsupported_instructions"] += int(not r.supported_instruction)
    return counts


def metrics(c):
    def ratio(n, d):
        return {
            "numerator": c[n],
            "denominator": c[d],
            "value": round(c[n] / c[d], 4) if c[d] else NA,
        }

    return {
        "precision": ratio("correct", "assessed_links"),
        "coverage": ratio("matched", "steps"),
        "abstentions": c["abstained"] if c["steps"] else NA,
        "mean_interval_error_seconds": ratio("error_seconds", "timed"),
        "visual_cue_recovery": ratio("recovered", "cue_targets"),
        "spoken_condition_recovery": ratio("stated", "conditions"),
        "unsupported_quantity_rate": ratio("unsupported_quantities", "assessed_quantities"),
        "unsupported_instruction_rate": ratio("unsupported_instructions", "assessed_instructions"),
        "mean_processing_seconds": ratio("elapsed", "runs"),
    }


def uniform(store, job, recipe):
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env", interpolate=False)
    if (
        not worker.enabled()
        or not os.getenv("GEMINI_API_KEY")
        or os.getenv("GEMINI_FREE_TIER_VERIFIED") != "true"
    ):
        raise ValueError("Check processing switch, local key and verified free tier")

    def reserve():
        now = store.get(job.id)
        if (
            not now
            or now.status != "ready"
            or now.calls >= min(10, int(os.getenv("MAX_MODEL_CALLS", "6")))
        ):
            raise ValueError("Insufficient remaining model calls on the original job")
        store.change(now, calls=now.calls + 1)

    ctx = {
        "job_id": job.id,
        "mode": "local",
        "gemini_key": os.getenv("GEMINI_API_KEY"),
        "sampling": "uniform",
        "cache_used": True,
        "reserve_call": reserve,
    }
    os.environ["MAX_FRAMES"] = str(recipe.metadata["frame_budget"])
    os.environ["MATCH_WINDOW_SECONDS"] = str(recipe.metadata["matcher"]["window"])
    if os.getenv("GEMINI_MODEL", "gemini-4-hydrogen") != recipe.metadata["vision"]["model"]:
        raise ValueError("Keep the original Gemini model")
    with TemporaryDirectory() as tmp:
        path = Path(tmp)
        assets.hydrate(store, job, "frames", path)
        if assets.file_hash(path / "source.mp4") != job.source_hash:
            raise ValueError("Invalid source hash")
        (path / "speech.json").write_bytes(assets.read(store, assets.key_for(job, "speech.json")))
        for stage in ("frames", "vision", "match"):
            result = pipeline.run_stage(stage, path, ctx)
            (path / (stage + ".json")).write_text(json.dumps(result), encoding="utf8")
    return pipeline.Recipe.model_validate(result)


def prepare(uid, split, compare):
    if not re.fullmatch("[0-9a-f]{32}", uid):
        raise ValueError("Use a local job ID")
    store = Store("local")
    job = store.get(uid)
    if not job or job.owner != "local-cook" or job.status != "ready":
        raise ValueError("A completed local job is required")
    recipe = pipeline.Recipe.model_validate_json(
        assets.read(store, assets.key_for(job, "match.json"))
    )
    if recipe.metadata["source_hash"] != job.source_hash:
        raise ValueError("Inconsistent source")
    folder = DATA / job.source_hash
    folder.mkdir(exist_ok=True, parents=True)
    path = folder / "annotation.json"
    if path.exists():
        sheet = Sheet.model_validate_json(path.read_bytes())
        if sheet.split != split or sheet.source_hash != job.source_hash:
            raise ValueError("Cannot move sources between splits")
    else:
        sheet = Sheet(consent=True, source_hash=job.source_hash, split=split, reviews={})

    def add(name, variant):
        snapshot = folder / (name + ".json")
        if snapshot.exists():
            if pipeline.Recipe.model_validate_json(snapshot.read_bytes()) != variant:
                raise ValueError("Never overwrite a frozen run")
        else:
            snapshot.write_text(variant.model_dump_json(indent=2), encoding="utf8")
        sheet.reviews.setdefault(name, {s.id: Review() for s in variant.steps})

    for name, variant in variants(recipe):
        add(name, variant)
    path.write_text(sheet.model_dump_json(indent=2), encoding="utf8")
    if compare and "uniform" not in sheet.reviews:
        add("uniform", uniform(store, job, recipe))
        path.write_text(sheet.model_dump_json(indent=2), encoding="utf8")
    print("Review the private annotation.json alongside each frozen recipe in", folder)


def report(root):
    totals = defaultdict(Counter)
    seen = set()
    for path in root.glob("*/annotation.json"):
        sheet = Sheet.model_validate_json(path.read_bytes())
        if sheet.source_hash in seen:
            raise ValueError("Duplicate or leaked recording")
        seen.add(sheet.source_hash)
        runs = {}
        for name in sheet.reviews:
            if name not in ("adaptive", "nearest", "transcript", "uniform"):
                raise ValueError("Unknown comparison")
            run = pipeline.Recipe.model_validate_json((path.parent / (name + ".json")).read_bytes())
            if run.metadata.get("source_hash") != sheet.source_hash or run.metadata.get(
                "illustrative"
            ):
                raise ValueError("Real, matching recordings only")
            runs[name] = run
        base = runs["adaptive"]
        for name, variant in variants(base):
            if variant != runs.get(name):
                raise ValueError("Baseline drift")
        if "uniform" in runs:
            u = runs["uniform"]
            if (
                u.metadata["sampling"] != "uniform"
                or base.metadata["sampling"] != "adaptive"
                or len(u.frames) != len(base.frames)
                or u.utterances != base.utterances
                or any(u.metadata[k] != base.metadata[k] for k in ("matcher", "frame_budget"))
                or any(
                    u.metadata["vision"][k] != base.metadata["vision"][k]
                    for k in ("model", "prompt")
                )
            ):
                raise ValueError("Unfair comparison")
        for name, run in runs.items():
            counts = score(run, sheet.reviews[name])
            if name == "adaptive" and "processing_seconds" in run.metadata:
                counts.update(elapsed=run.metadata["processing_seconds"], runs=1)
            totals[sheet.split, name].update(counts)
            if "uniform" in runs and name == "adaptive":
                totals[sheet.split, "paired_adaptive"].update(counts)
    return {
        split: {
            name: metrics(totals[split, name])
            for name in ("adaptive", "nearest", "transcript", "paired_adaptive", "uniform")
        }
        for split in ("development", "held-out")
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare", metavar="LOCAL_JOB_ID")
    parser.add_argument("--split", choices=["development", "held-out"])
    parser.add_argument("--consent", action="store_true")
    parser.add_argument(
        "--uniform",
        action="store_true",
        help="Send uniform frames for an additional visual extraction",
    )
    args = parser.parse_args()
    if args.prepare:
        if not args.consent or not args.split:
            parser.error("Specify --consent and --split after securing permission")
        prepare(args.prepare, args.split, args.uniform)
    elif args.uniform:
        parser.error("Use --uniform with --prepare")
    elif not list(DATA.glob("*/annotation.json")):
        print("No consented annotations. All real metrics: not measured.")
    else:
        print(json.dumps(report(DATA), indent=2))


if __name__ == "__main__":
    main()
