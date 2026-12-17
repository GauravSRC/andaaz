"""Stateless stage runner shared between Step Functions and the local queue."""

import os
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import boto3

from . import assets, pipeline
from .store import STAGES, TERMINAL, Conflict, Store

FAILURE = "Processing stopped. Check the service configuration and try a new upload."


def enabled():
    return os.getenv("PROCESSING_ENABLED", "true").lower() == "true"


def limits():
    return {
        "max_seconds": min(180, int(os.getenv("MAX_SECONDS", "180"))),
        "max_bytes": min(104857600, int(os.getenv("MAX_BYTES", "104857600"))),
    }


def fail(store, uid, attempt, message):
    for _ in range(3):
        job = store.get(uid)
        if not job or job.attempt != attempt or job.status in TERMINAL:
            return
        try:
            store.change(job, status="failed", error=message)
            return
        except Conflict:
            continue


def process(store, job, stage, folder):
    if not enabled():
        raise pipeline.PipelineError("disabled", "Processing paused by the operator.")
    if job.mode == "demo":
        # Only the known animation can enter this path. There is no fallback from inference.
        source = store.base / job.sealed
        if assets.file_hash(source) != assets.file_hash(assets.SAMPLE):
            raise pipeline.PipelineError("sample", "Only the illustrated sample is allowed.")
        value = pipeline.sample(job.id).model_dump(mode="json")
        return value, {"source_hash": assets.file_hash(source), "duration": value["duration"]}
    ctx = {
        "job_id": job.id,
        "owner": job.owner,
        "mode": job.mode,
        "mime": job.mime,
        "language": job.language,
        "title": job.title,
        "source_hash": job.source_hash,
        **limits(),
    }
    if stage in ("speech", "vision"):
        ctx["gemini_key"] = (
            boto3.client("ssm").get_parameter(
                Name=os.environ["GEMINI_PARAMETER"], WithDecryption=True
            )["Parameter"]["Value"]
            if store.cloud
            else os.getenv("GEMINI_API_KEY")
        )

        def reserve():
            current = store.get(job.id)
            if not current or current.status != stage or current.attempt != job.attempt:
                raise Conflict
            if current.calls >= min(10, int(os.getenv("MAX_MODEL_CALLS", "6"))):
                raise pipeline.PipelineError(
                    "budget", "Model request limit reached. Try a shorter clip."
                )
            store.change(current, calls=current.calls + 1)

        ctx["reserve_call"] = reserve
    assets.hydrate(store, job, stage, folder)
    result = pipeline.run_stage(stage, folder, ctx)
    extra = {k: result[k] for k in ("duration", "source_hash")} if stage == "validate" else {}
    return result, extra


def run(store, uid, attempt, stage):
    job = store.get(uid)
    if not job or job.attempt != attempt or job.status in TERMINAL:
        return
    if stage == "failed":
        fail(store, uid, attempt, FAILURE)
        return
    order = ("match",) if job.mode == "demo" else STAGES
    index = order.index(stage)
    next_status = order[index + 1] if index + 1 < len(order) else "ready"
    if job.status == "queued" and index == 0:
        job = store.change(job, status=stage, started=time.time())
    elif job.status != stage:
        if job.status in order and order.index(job.status) > index:
            return  # A completed task was redelivered.
        raise Conflict
    with TemporaryDirectory() as folder:
        result, extra = process(store, job, stage, Path(folder))
        if stage == "match":
            if job.started is not None:
                result["metadata"]["processing_seconds"] = round(time.time() - job.started, 3)
            recipe = pipeline.Recipe.model_validate(result)
            if recipe.source_id != uid or recipe.version != 1:
                raise ValueError("Invalid recipe identity")
            extra.update(version=1, revision=assets.key_for(job, "match.json"))
        current = store.get(uid)
        if not current or current.status != stage or current.attempt != attempt:
            return
        keys = assets.cache(store, current, stage, Path(folder), result)
        try:
            store.change(current, status=next_status, **extra)
        except Conflict:
            latest = store.get(uid)
            if not latest or latest.status in ("cancelled", "deleting"):
                for key in keys:
                    assets.remove(store, key)
            raise


def execute(store, uid, attempt, stage):
    try:
        run(store, uid, attempt, stage)
        return True
    except pipeline.PipelineError as error:
        fail(store, uid, attempt, error.message)
    except Exception:  # noqa: BLE001 - redact provider and storage errors
        fail(store, uid, attempt, FAILURE)
    return False


def handler(event, context):
    try:
        success = execute(Store("cloud"), event["job_id"], event["attempt"], event["stage"])
    except Exception:  # noqa: BLE001 - redact provider and storage errors
        success = False
    if not success:
        raise RuntimeError("Stage failed") from None
    return {"job_id": event["job_id"], "attempt": event["attempt"]}


def local(store, uid, attempt):
    for stage in ("match",) if store.mode == "demo" else STAGES:
        job = store.get(uid)
        if not job or job.status in TERMINAL:
            return
        if not execute(store, uid, attempt, stage):
            return
