"""Small optimistic repository. The job row is the sole authority on published revisions."""

import os
import sqlite3
import time
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from uuid import uuid4

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError
from pydantic import BaseModel, ConfigDict, Field, field_validator

STAGES = ("validate", "transcribe", "frames", "speech", "vision", "match")
TERMINAL = ("ready", "failed", "cancelled", "deleting", "deleted")
ROOT = Path(__file__).resolve().parents[1]


class Conflict(Exception):
    pass


class Quota(Exception):
    pass


class Upload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)
    title: str = Field(min_length=1, max_length=100)
    language: Literal["hi", "hinglish"]
    permission: bool
    size: int = Field(gt=0)
    mime: Literal["video/mp4", "video/quicktime", "video/webm"]

    @field_validator("permission")
    @classmethod
    def consent(cls, value):
        if not value:
            raise ValueError("Permission required")
        return value


class Job(Upload):
    owner: str
    mode: Literal["demo", "local", "cloud"]
    id: str = Field(default_factory=lambda: uuid4().hex, pattern=r"^[0-9a-f]{32}$")
    created: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    expires: int = Field(default_factory=lambda: int(time.time()) + 30 * 86400)
    status: str = "uploading"
    error: str | None = None
    favorite: bool = False
    version: int = 0
    seq: int = 0
    calls: int = 0
    started: float | None = None
    attempt: str = Field(default_factory=lambda: uuid4().hex)
    sealed: str | None = None
    source_hash: str | None = None
    duration: float | None = None
    revision: str | None = None

    def public(self):
        return self.model_dump(
            include={"id", "title", "language", "status", "created", "favorite", "error", "version"}
        )


class Store:
    def __init__(self, mode, root=None):
        self.mode = mode
        self.cloud = mode == "cloud"
        if self.cloud:
            self.table = boto3.resource("dynamodb").Table(os.environ["TABLE"])
            self.bucket = os.environ["BUCKET"]
            from botocore.config import Config

            self.s3 = boto3.client(
                "s3", config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"})
            )
        else:
            self.base = Path(root or ROOT / ".andaaz") / mode
            self.base.mkdir(parents=True, exist_ok=True)
            self.db = self.base / "jobs.sqlite"
            with closing(sqlite3.connect(self.db)) as db:
                db.executescript("""
                    CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, owner TEXT, seq INTEGER, payload TEXT);
                    CREATE TABLE IF NOT EXISTS quotas(id TEXT PRIMARY KEY, used INTEGER);
                """)

    def expire_local(self):
        """Run on local service startup, before any worker resumes."""
        from .assets import erase, remove, temp

        if self.cloud:
            return
        now = time.time()
        with closing(sqlite3.connect(self.db)) as db, db:
            for (payload,) in db.execute("SELECT payload FROM jobs").fetchall():
                job = Job.model_validate_json(payload)
                age = now - datetime.fromisoformat(job.created).timestamp()
                if job.expires <= now or (job.status == "uploading" and age >= 86400):
                    erase(self, job)
                    db.execute("DELETE FROM jobs WHERE id=? AND seq=?", (job.id, job.seq))
                elif age >= 86400:
                    remove(self, temp(job))
            db.execute(
                "DELETE FROM quotas WHERE substr(id,-10) < ?",
                (datetime.now(UTC).date().isoformat(),),
            )

    def get(self, uid):
        if self.cloud:
            row = self.table.get_item(Key={"pk": uid}, ConsistentRead=True).get("Item")
            data = row["payload"] if row else None
        else:
            with closing(sqlite3.connect(self.db)) as db:
                row = db.execute("SELECT payload FROM jobs WHERE id=?", (uid,)).fetchone()
                data = row[0] if row else None
        if data:
            job = Job.model_validate_json(data)
            if job.status != "deleted" and job.expires > time.time():
                return job
        return None

    def list(self, owner):
        if self.cloud:
            args = {"IndexName": "owner-index", "KeyConditionExpression": Key("owner").eq(owner)}
            rows = []
            while True:
                page = self.table.query(**args)
                rows.extend(x["payload"] for x in page["Items"])
                if "LastEvaluatedKey" not in page:
                    break
                args["ExclusiveStartKey"] = page["LastEvaluatedKey"]
        else:
            with closing(sqlite3.connect(self.db)) as db:
                rows = [
                    x[0] for x in db.execute("SELECT payload FROM jobs WHERE owner=?", (owner,))
                ]
        jobs = [Job.model_validate_json(row) for row in rows]
        return sorted(
            (
                j
                for j in jobs
                if j.owner == owner and j.expires > time.time() and j.status != "deleted"
            ),
            key=lambda j: j.created,
            reverse=True,
        )

    @staticmethod
    def row(job):
        return {
            "pk": job.id,
            "owner": job.owner,
            "seq": job.seq,
            "created": job.created,
            "expires": job.expires,
            "payload": job.model_dump_json(),
        }

    def create(self, owner, upload):
        job = Job(**upload.model_dump(), owner=owner, mode=self.mode)
        day = job.created[:10]
        caps = [
            (f"global:{day}", int(os.getenv("GLOBAL_DAILY_LIMIT", "10"))),
            (f"user:{owner}:{day}", int(os.getenv("USER_DAILY_LIMIT", "3"))),
        ]
        if self.mode == "demo":
            caps = []
        if self.cloud:
            # Resource-level DynamoDB client already marshals native Python values.
            ops = [
                {
                    "Put": {
                        "TableName": self.table.name,
                        "Item": self.row(job),
                        "ConditionExpression": "attribute_not_exists(pk)",
                    }
                }
            ]
            for key, limit in caps:
                if limit <= 0:
                    raise Quota
                ops.append(
                    {
                        "Update": {
                            "TableName": self.table.name,
                            "Key": {"pk": key},
                            "UpdateExpression": "SET #expiry = :ttl ADD used_count :one",
                            "ConditionExpression": "attribute_not_exists(used_count) OR used_count < :cap",
                            "ExpressionAttributeNames": {"#expiry": "expires"},
                            "ExpressionAttributeValues": {
                                ":ttl": int(time.time()) + 172800,
                                ":one": 1,
                                ":cap": limit,
                            },
                        }
                    }
                )
            try:
                self.table.meta.client.transact_write_items(TransactItems=ops)
            except ClientError as e:
                if any(
                    x.get("Code") == "ConditionalCheckFailed"
                    for x in e.response.get("CancellationReasons", [])
                ):
                    raise Quota from None
                raise
        else:
            with closing(sqlite3.connect(self.db)) as db, db:
                db.execute("BEGIN IMMEDIATE")
                for key, limit in caps:
                    db.execute("INSERT OR IGNORE INTO quotas VALUES (?,0)", (key,))
                    if not db.execute(
                        "UPDATE quotas SET used=used+1 WHERE id=? AND used<?", (key, limit)
                    ).rowcount:
                        raise Quota
                db.execute(
                    "INSERT INTO jobs VALUES (?,?,?,?)", (job.id, owner, 0, job.model_dump_json())
                )
        return job

    def change(self, job, **values):
        new = job.model_copy(update={**values, "seq": job.seq + 1})
        if self.cloud:
            try:
                self.table.put_item(
                    Item=self.row(new),
                    ConditionExpression="seq = :old",
                    ExpressionAttributeValues={":old": job.seq},
                )
            except self.table.meta.client.exceptions.ConditionalCheckFailedException:
                raise Conflict from None
        else:
            with closing(sqlite3.connect(self.db)) as db, db:
                if not db.execute(
                    "UPDATE jobs SET seq=?,payload=? WHERE id=? AND seq=?",
                    (new.seq, new.model_dump_json(), job.id, job.seq),
                ).rowcount:
                    raise Conflict
        return new
