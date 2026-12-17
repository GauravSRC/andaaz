"""Use server-generated object names. Publish references through conditional job updates."""

import hashlib
import json
import shutil
from pathlib import Path
from uuid import uuid4

from botocore.exceptions import ClientError

from .store import ROOT

SAMPLE = ROOT / "frontend/public/sample.mp4"


class InvalidUpload(Exception):
    pass


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def key_for(job, name):
    return f"jobs/{job.id}/{name}"


def temp(job):
    return f"temp/{job.id}"


def put(store, key, data):
    if store.cloud:
        store.s3.put_object(Bucket=store.bucket, Key=key, Body=data)
    else:
        path = store.base / key
        path.parent.mkdir(parents=True, exist_ok=True)
        staging = path.with_suffix("." + uuid4().hex)
        staging.write_bytes(data)
        staging.replace(path)


def read(store, key):
    if store.cloud:
        return store.s3.get_object(Bucket=store.bucket, Key=key)["Body"].read()
    return (store.base / key).read_bytes()


def remove(store, key):
    if store.cloud:
        store.s3.delete_object(Bucket=store.bucket, Key=key)
    else:
        (store.base / key).unlink(missing_ok=True)


def erase(store, job):
    remove(store, temp(job))
    prefix = key_for(job, "")
    if store.cloud:
        for page in store.s3.get_paginator("list_objects_v2").paginate(
            Bucket=store.bucket, Prefix=prefix
        ):
            keys = [{"Key": x["Key"]} for x in page.get("Contents", [])]
            if keys:
                result = store.s3.delete_objects(Bucket=store.bucket, Delete={"Objects": keys})
                if result.get("Errors"):
                    raise OSError("Some objects were retained")
    elif (store.base / prefix).exists():
        shutil.rmtree(store.base / prefix)


def seal(store, job):
    target = key_for(job, f"sealed/{uuid4().hex}")
    if store.cloud:
        try:
            params = {"Bucket": store.bucket, "Key": temp(job)}
            obj = store.s3.head_object(**params)
            if obj["ContentLength"] != job.size or obj["ContentType"] != job.mime:
                raise InvalidUpload
            # Bind the copy to the checked upload despite a still-valid POST.
            store.s3.copy_object(
                Bucket=store.bucket,
                Key=target,
                CopySource=params,
                CopySourceIfMatch=obj["ETag"],
                MetadataDirective="REPLACE",
                ContentType=job.mime,
            )
        except ClientError as exc:
            if exc.response["ResponseMetadata"]["HTTPStatusCode"] in (403, 404, 412):
                raise InvalidUpload from None
            raise
    else:
        path = store.base / target
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.copyfile(store.base / temp(job), path)
        except FileNotFoundError:
            raise InvalidUpload from None
        if path.stat().st_size != job.size or (
            store.mode == "demo" and file_hash(path) != file_hash(SAMPLE)
        ):
            path.unlink()
            raise InvalidUpload
    return target


def hydrate(store, job, stage, folder: Path):
    if stage in ("validate", "transcribe", "frames"):
        if store.cloud:
            store.s3.download_file(store.bucket, job.sealed, str(folder / "source.mp4"))
        else:
            shutil.copyfile(store.base / job.sealed, folder / "source.mp4")
    needed = {
        "validate": (),
        "transcribe": ("validate",),
        "frames": ("validate", "transcribe"),
        "speech": ("validate", "transcribe", "frames"),
        "vision": ("validate", "transcribe", "frames", "speech"),
        "match": ("validate", "transcribe", "frames", "speech", "vision"),
    }
    for prev in needed[stage]:
        filename = prev + ".json"
        (folder / filename).write_bytes(read(store, key_for(job, filename)))
    if stage == "vision":
        prefix = key_for(job, "f")
        if store.cloud:
            files = [
                x["Key"].split("/")[-1]
                for x in store.s3.list_objects_v2(Bucket=store.bucket, Prefix=prefix).get(
                    "Contents", []
                )
            ]
        else:
            files = [f.name for f in (store.base / key_for(job, "")).glob("f*.jpg")]
        for filename in files:
            if filename.startswith("f") and filename.endswith(".jpg") and filename[1:-4].isdigit():
                (folder / filename).write_bytes(read(store, key_for(job, filename)))


def cache(store, job, stage, folder, result):
    keys = []
    if stage == "frames":
        for path in folder.glob("f*.jpg"):
            keys.append(key_for(job, path.name))
            put(store, keys[-1], path.read_bytes())
    keys.append(key_for(job, stage + ".json"))
    put(store, keys[-1], json.dumps(result, allow_nan=False).encode())
    return keys
