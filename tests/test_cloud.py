"""Offline AWS contracts. This suite uses Moto and temporary, local fake credentials."""

import base64
import json
from unittest.mock import patch

import boto3
import pytest
from fastapi.testclient import TestClient
from moto import mock_aws

from backend import assets, auth
from backend.api import create_app
from backend.store import Conflict


@pytest.fixture
def cloud(monkeypatch):
    for key, value in {
        "AWS_DEFAULT_REGION": "us-east-1",
        "TABLE": "jobs",
        "BUCKET": "andaaz-local-test",
        "STATE_MACHINE_ARN": "arn:aws:states:us-east-1:123456789012:stateMachine:test",
        "USER_DAILY_LIMIT": "1",
        "GLOBAL_DAILY_LIMIT": "2",
    }.items():
        monkeypatch.setenv(key, value)
    with mock_aws():
        boto3.client("s3").create_bucket(Bucket="andaaz-local-test")
        boto3.client("dynamodb").create_table(
            TableName="jobs",
            BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[
                {"AttributeName": k, "AttributeType": "S"} for k in ("pk", "owner", "created")
            ],
            KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}],
            GlobalSecondaryIndexes=[
                {
                    "IndexName": "owner-index",
                    "KeySchema": [
                        {"AttributeName": "owner", "KeyType": "HASH"},
                        {"AttributeName": "created", "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": "ALL"},
                }
            ],
        )
        app = create_app("cloud")
        with TestClient(app) as client:
            yield client


def test_post_policy_transaction_and_immutable_seal(cloud):
    app = cloud.app
    store = app.state.store
    app.dependency_overrides[auth.owner] = lambda: "one"
    body = {"title": "Tea", "language": "hi", "mime": "video/mp4", "size": 4, "permission": True}
    r = cloud.post("/api/jobs", json=body)
    assert r.status_code == 201, r.text
    data = r.json()
    uid = data["job"]["id"]
    path = "/api/jobs/" + uid
    fields = data["upload"]["fields"]
    policy = json.loads(base64.b64decode(fields["policy"]))
    assert fields["key"] == "temp/" + uid
    assert ["content-length-range", 4, 4] in policy["conditions"]
    assert cloud.post("/api/jobs", json=body).status_code == 429
    assert len(cloud.get("/api/jobs").json()) == 1
    assert cloud.post(path + "/finalize").status_code == 422
    store.s3.put_object(
        Bucket=store.bucket, Key=fields["key"], Body=b"chai", ContentType="video/mp4"
    )
    stale = store.get(uid)
    with patch("backend.api.boto3.client") as sdk:
        assert cloud.post(path + "/finalize").status_code == 202
        assert cloud.post(path + "/finalize").status_code == 202
        calls = sdk.return_value.start_execution.call_args_list
        assert len(calls) == 2 and calls[0] == calls[1]
        assert set(json.loads(calls[0].kwargs["input"])) == {"job_id", "attempt"}
    with pytest.raises(Conflict):
        store.change(stale, status="failed")
    job = store.get(uid)
    assets.put(store, fields["key"], b"late")
    assert assets.read(store, job.sealed) == b"chai"
    app.dependency_overrides[auth.owner] = lambda: "two"
    assert cloud.post("/api/jobs", json=body).status_code == 201
    assert cloud.delete(path).status_code == 404
    app.dependency_overrides[auth.owner] = lambda: "three"
    assert cloud.post("/api/jobs", json=body).status_code == 429
    app.dependency_overrides[auth.owner] = lambda: "one"
    with patch("backend.api.boto3.client") as sdk:
        assert cloud.post(path + "/cancel").json()["status"] == "cancelled"
        sdk.return_value.stop_execution.assert_called_once()
    assert cloud.delete(path).status_code == 204
    assert store.get(uid) is None
    assert not store.s3.list_objects_v2(Bucket=store.bucket, Prefix="jobs/" + uid + "/")["KeyCount"]
