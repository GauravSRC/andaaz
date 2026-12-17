"""HTTP boundary. All mutation endpoints derive ownership from the verified token."""

import json
import logging
import os
import secrets
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import datetime
from uuid import uuid4

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import Depends, FastAPI, Form, HTTPException, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from mangum import Mangum
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import assets, pipeline, worker
from .auth import owner
from .store import TERMINAL, Conflict, Quota, Store, Upload

logging.getLogger("mangum.http").disabled = True


class Revision(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    version: int
    answers: dict[str, str] = Field(min_length=1, max_length=100)


class Favorite(BaseModel):
    favorite: bool


def workflow(job):
    arn = os.environ["STATE_MACHINE_ARN"]
    name = job.id + "-" + job.attempt
    return arn, name, arn.replace(":stateMachine:", ":execution:") + ":" + name


def launch(job):
    arn, name, _ = workflow(job)
    client = boto3.client("stepfunctions")
    try:
        client.start_execution(
            stateMachineArn=arn,
            name=name,
            input=json.dumps({"job_id": job.id, "attempt": job.attempt}),
        )
    except client.exceptions.ExecutionAlreadyExists:
        pass


def stop(job):
    if job.mode == "cloud" and job.status not in (*TERMINAL, "uploading"):
        client = boto3.client("stepfunctions")
        try:
            client.stop_execution(executionArn=workflow(job)[2])
        except client.exceptions.ExecutionDoesNotExist:
            pass


def create_app(mode=None, root=None):
    mode = mode or os.getenv("APP_MODE", "demo")
    if mode not in ("cloud", "local", "demo") or (
        os.getenv("AWS_LAMBDA_FUNCTION_NAME") and mode != "cloud"
    ):
        raise RuntimeError("Invalid authentication configuration")
    store = Store(mode, root or os.getenv("ANDAAZ_DATA_DIR"))
    pool = None if store.cloud else ThreadPoolExecutor(max_workers=1)
    key = secrets.token_bytes()
    limits = worker.limits()

    @asynccontextmanager
    async def lifespan(app):
        if pool:
            store.expire_local()
            for job in store.list("local-cook"):
                if job.status not in (*TERMINAL, "uploading"):
                    pool.submit(worker.local, store, job.id, job.attempt)
        yield
        if pool:
            pool.shutdown(wait=False, cancel_futures=True)

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.store = store
    if not store.cloud:
        app.add_middleware(
            TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"]
        )

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if not store.cloud and request.headers.get("origin") not in (
            None,
            "http://127.0.0.1:5173",
            "http://localhost:5173",
        ):
            return Response(status_code=403)
        if request.method in ("POST", "PUT"):
            maximum = (
                limits["max_bytes"] + 16384
                if request.url.path.startswith("/api/transfer/")
                else 65536
            )
            size = request.headers.get("content-length", "0")
            if (
                not size.isdecimal()
                or int(size) > maximum
                or "transfer-encoding" in request.headers
            ):
                return JSONResponse({"detail": "Request too large or missing size."}, 413)
        try:
            response = await call_next(request)
        except (BotoCoreError, ClientError, OSError):
            return JSONResponse(
                {"detail": "Storage or processing service unavailable. Please retry."}, 503
            )
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(request, error):
        return JSONResponse(
            {"detail": "Check title, permission, file format and other fields."}, 422
        )

    @app.exception_handler(Conflict)
    async def conflict(request, error):
        return JSONResponse({"detail": "This item changed. Reload before saving."}, 409)

    def owned(uid: str, user: str = Depends(owner)):
        job = store.get(uid) if len(uid) == 32 and uid.isalnum() else None
        if not job or job.owner != user:
            raise HTTPException(404, "Recipe not found.")
        return job

    owned_job = Depends(owned)

    def ticket(job, kind, expires):
        import hmac

        return hmac.digest(key, f"{job.id}:{kind}:{expires}".encode(), "sha256").hex()

    def local_job(uid, kind, expires, signature):
        job = store.get(uid)
        if (
            not job
            or expires < time.time()
            or not signature.isascii()
            or not secrets.compare_digest(signature, ticket(job, kind, expires))
        ):
            raise HTTPException(403, "Permission expired. Start again.")
        return job

    @app.get("/api/config")
    def config():
        return {"mode": mode, "maxBytes": limits["max_bytes"], "maxSeconds": limits["max_seconds"]}

    @app.get("/api/sample")
    def sample():
        return pipeline.sample()

    @app.get("/api/jobs")
    def jobs(user: str = Depends(owner)):
        return [j.public() for j in store.list(user)]

    @app.post("/api/jobs", status_code=201)
    def create(body: Upload, user: str = Depends(owner)):
        if not worker.enabled():
            raise HTTPException(503, "Processing is paused. Try again later.")
        if body.size > limits["max_bytes"]:
            raise HTTPException(413, "Trim or compress the video before uploading.")
        if mode == "local" and (
            not os.getenv("GEMINI_API_KEY")
            or os.getenv("GEMINI_FREE_TIER_VERIFIED", "").lower() != "true"
        ):
            raise HTTPException(
                503,
                "Configure GEMINI_API_KEY and verify the free tier in .env, then restart local mode.",
            )
        if mode == "demo" and (
            body.size != assets.SAMPLE.stat().st_size or body.mime != "video/mp4"
        ):
            raise HTTPException(422, "Demo accepts only the illustrated sample.")
        try:
            job = store.create(user, body)
        except Quota:
            raise HTTPException(
                429, "Daily upload limit reached. Try after midnight UTC."
            ) from None
        if store.cloud:
            post = store.s3.generate_presigned_post(
                Bucket=store.bucket,
                Key=assets.temp(job),
                Fields={"Content-Type": body.mime},
                Conditions=[
                    {"Content-Type": body.mime},
                    ["content-length-range", body.size, body.size],
                ],
                ExpiresIn=300,
            )
        else:
            expiry = str(int(time.time()) + 300)
            post = {
                "url": "/api/transfer/" + job.id,
                "fields": {"expires": expiry, "signature": ticket(job, "upload", expiry)},
            }
        return {"job": job.public(), "upload": post}

    if not store.cloud:

        @app.post("/api/transfer/{uid}", status_code=204)
        def transfer(uid: str, file: UploadFile, expires: int = Form(), signature: str = Form()):
            job = local_job(uid, "upload", expires, signature)
            if job.status != "uploading" or file.size != job.size or file.content_type != job.mime:
                raise HTTPException(422, "Incorrect file size or type.")
            assets.put(store, assets.temp(job), file.file.read())
            return Response(status_code=204)

        @app.get("/api/play/{uid}")
        def play(uid: str, expires: int, signature: str):
            job = local_job(uid, "play", expires, signature)
            if not job.sealed:
                raise HTTPException(404)
            return FileResponse(store.base / job.sealed, media_type=job.mime)

    @app.post("/api/jobs/{uid}/finalize", status_code=202)
    def finalize(job=owned_job):
        if job.status == "uploading":
            if not worker.enabled():
                raise HTTPException(503, "Processing is paused.")
            if time.time() - datetime.fromisoformat(job.created).timestamp() > 900:
                raise HTTPException(410, "Upload expired. Start again.")
            try:
                sealed = assets.seal(store, job)
            except assets.InvalidUpload:
                refreshed = store.get(job.id)
                if refreshed and refreshed.status != "uploading":
                    return refreshed.public()
                raise HTTPException(
                    422, "Upload missing or changed. Select the original file and try again."
                ) from None
            try:
                job = store.change(job, sealed=sealed, status="queued")
            except Conflict:
                assets.remove(store, sealed)
                refreshed = store.get(job.id)
                if not refreshed:
                    raise HTTPException(404) from None
                return refreshed.public()
            if pool:
                pool.submit(worker.local, store, job.id, job.attempt)
            assets.remove(store, assets.temp(job))
        if store.cloud and job.status == "queued":
            launch(job)
        return job.public()

    @app.get("/api/jobs/{uid}")
    def status(job=owned_job):
        if store.cloud and job.status not in (*TERMINAL, "uploading"):
            if job.status == "queued":
                launch(job)
            state = boto3.client("stepfunctions").describe_execution(executionArn=workflow(job)[2])
            if state["status"] in ("FAILED", "ABORTED", "TIMED_OUT"):
                worker.fail(store, job.id, job.attempt, worker.FAILURE)
                job = store.get(job.id)
                if not job:
                    raise HTTPException(404, "Recipe not found.")
        return job.public()

    @app.get("/api/jobs/{uid}/media")
    def media(job=owned_job):
        if not job.sealed or job.status != "ready":
            raise HTTPException(409, "Source is not ready.")
        if store.cloud:
            url = store.s3.generate_presigned_url(
                "get_object", Params={"Bucket": store.bucket, "Key": job.sealed}, ExpiresIn=600
            )
        else:
            end = int(time.time()) + 600
            url = f"/api/play/{job.id}?expires={end}&signature={ticket(job, 'play', end)}"
        return {"url": url}

    @app.get("/api/jobs/{uid}/recipe")
    def recipe(job=owned_job):
        if not job.revision or job.status != "ready":
            raise HTTPException(409, "Recipe is not ready.")
        result = pipeline.Recipe.model_validate_json(assets.read(store, job.revision))
        if result.source_id != job.id or result.version != job.version:
            raise HTTPException(409, "Evidence is inconsistent.")
        return result

    @app.put("/api/jobs/{uid}/recipe")
    def save(body: Revision, job=owned_job):
        if job.version != body.version:
            raise Conflict
        try:
            revised = pipeline.confirm(recipe(job), body.answers)
        except ValueError:
            raise HTTPException(422, "Check your clarification answers.") from None
        path = assets.key_for(job, "revisions/" + uuid4().hex + ".json")
        assets.put(store, path, revised.model_dump_json().encode())
        try:
            store.change(job, revision=path, version=revised.version)
        except Conflict:
            assets.remove(store, path)
            raise
        return revised

    @app.put("/api/jobs/{uid}/favorite")
    def favorite(body: Favorite, job=owned_job):
        if job.status != "ready":
            raise HTTPException(409, "Recipe is not ready.")
        return store.change(job, favorite=body.favorite).public()

    @app.post("/api/jobs/{uid}/cancel")
    def cancel(job=owned_job):
        if job.status in TERMINAL:
            return job.public()
        changed = store.change(
            job, status="cancelled", error="Cancelled. A running provider request may still finish."
        )
        stop(job)
        return changed.public()

    @app.delete("/api/jobs/{uid}", status_code=204)
    def delete(job=owned_job):
        if job.status not in TERMINAL:
            before = job
            job = store.change(job, status="cancelled")
            stop(before)
        if job.status != "deleting":
            job = store.change(job, status="deleting")
        assets.erase(store, job)
        store.change(
            job,
            status="deleted",
            title="Deleted",
            source_hash=None,
            sealed=None,
            revision=None,
            error=None,
            expires=int(time.time()) + 86400,
        )
        return Response(status_code=204)

    return app


app = create_app()
handler = Mangum(app, lifespan="off")
