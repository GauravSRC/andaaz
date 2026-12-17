import time
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend import assets, auth, worker
from backend.api import create_app
from backend.store import Upload


def create(client, data):
    r = client.post(
        "/api/jobs",
        json={
            "title": "Test",
            "language": "hi",
            "size": len(data),
            "mime": "video/mp4",
            "permission": True,
        },
    )
    assert r.status_code == 201, r.text
    obj = r.json()
    return "/api/jobs/" + obj["job"]["id"], obj["upload"]


def send(client, post, data):
    return client.post(
        post["url"], data=post["fields"], files={"file": ("private.mp4", data, "video/mp4")}
    )


def wait(client, path):
    for _ in range(100):
        job = client.get(path).json()
        if job["status"] in ("ready", "failed"):
            return job
        time.sleep(0.02)
    pytest.fail("Job never finished")


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app("demo", tmp_path)) as c:
        yield c


def test_owned_demo_upload_revision_and_erasure(client, monkeypatch):
    monkeypatch.setattr(
        worker.pipeline, "run_stage", lambda *_: pytest.fail("Demo must stay offline")
    )
    assert client.get("/api/sample").status_code == 200
    assert client.get("/api/jobs").status_code == 401
    client.headers["authorization"] = "Bearer local"
    data = assets.SAMPLE.read_bytes()
    path, post = create(client, data)
    assert client.post(path + "/finalize").status_code == 422
    assert (
        send(client, {**post, "fields": {**post["fields"], "expires": "1"}}, data).status_code
        == 403
    )
    assert send(client, post, b"x" * len(data)).status_code == 204
    assert client.post(path + "/finalize").status_code == 422
    assert send(client, post, data).status_code == 204
    assert client.post(path + "/finalize").status_code == 202
    assert wait(client, path)["status"] == "ready"
    assert client.post(path + "/finalize").json()["version"] == 1
    assert send(client, post, data).status_code == 422
    url = client.get(path + "/media").json()["url"]
    assert client.get(url, headers={"Range": "bytes=0-15"}).content == data[:16]
    old = client.get(path + "/recipe").json()
    changes = {"version": 1, "answers": {"q1": "1 tsp"}}
    new = client.put(path + "/recipe", json=changes).json()
    assert new["version"] == 2 and old["utterances"] == new["utterances"]
    assert new["ingredients"][0]["quantity"]["provenance"] == "cook-confirmed"
    assert client.put(path + "/recipe", json=changes).status_code == 409
    assert client.put(path + "/favorite", json={"favorite": True}).json()["favorite"]
    client.app.dependency_overrides[auth.owner] = lambda: "b"
    assert client.get("/api/jobs").json() == []
    for method, suffix, body in [
        ("get", "", None),
        ("get", "/media", None),
        ("get", "/recipe", None),
        ("post", "/cancel", None),
        ("post", "/finalize", None),
        ("delete", "", None),
        ("put", "/recipe", changes),
        ("put", "/favorite", {"favorite": True}),
    ]:
        assert client.request(method, path + suffix, json=body).status_code == 404
    client.app.dependency_overrides.clear()
    assert client.delete(path).status_code == 204
    assert client.get(path).status_code == 404
    assert client.get(url).status_code == 403


def test_local_rejects_corrupt_and_disabled_uploads(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with TestClient(create_app("local", tmp_path), headers={"authorization": "Bearer local"}) as c:
        upload = {
            "title": "Test",
            "language": "hi",
            "size": 4,
            "mime": "video/mp4",
            "permission": True,
        }
        for wrong in ({"permission": False}, {"mime": "image/jpeg"}, {"size": 104857601}):
            assert c.post("/api/jobs", json={**upload, **wrong}).status_code in (413, 422)
        assert c.post("/api/jobs", json=upload).status_code == 503
        assert not c.get("/api/jobs").json()
        monkeypatch.setenv("GEMINI_API_KEY", "stub")
        monkeypatch.setenv("GEMINI_FREE_TIER_VERIFIED", "true")
        path, post = create(c, b"fake")
        send(c, post, b"fake")
        c.post(path + "/finalize")
        assert wait(c, path)["status"] == "failed"
        assert c.get(path + "/recipe").status_code == 409
        path, _ = create(c, b"test")
        assert c.post(path + "/cancel").json()["status"] == "cancelled"
        assert c.post(path + "/finalize").json()["status"] == "cancelled"
        monkeypatch.setenv("PROCESSING_ENABLED", "false")
        assert c.post("/api/jobs", json=upload).status_code == 503


def test_completion_cannot_revive_deleted_job(tmp_path, monkeypatch):
    s = worker.Store("local", tmp_path)
    j = s.create("a", Upload(title="a", size=10, language="hi", mime="video/mp4", permission=True))
    s.change(j, status="queued")

    def remove(store, job, *_):
        s.change(job, status="deleted")
        return {}, {}

    monkeypatch.setattr(worker, "process", remove)
    worker.run(s, j.id, j.attempt, "validate")
    assert not s.get(j.id)
    assert not (s.base / assets.key_for(j, "validate.json")).exists()


def test_cognito_tokens(monkeypatch, tmp_path):
    monkeypatch.setenv("AWS_REGION", "us-west-2")
    monkeypatch.setenv("CLIENT_ID", "client")
    monkeypatch.setenv("USER_POOL_ID", "pool")
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "test")
    with pytest.raises(RuntimeError):
        create_app("local", tmp_path)
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr(
        auth,
        "keys",
        lambda _: SimpleNamespace(
            get_signing_key_from_jwt=lambda _: SimpleNamespace(key=private.public_key())
        ),
    )
    now = int(time.time())

    def sign(**changes):
        return jwt.encode(
            {
                "iat": now,
                "exp": now + 500,
                "token_use": "id",
                "aud": "client",
                "sub": "a",
                "iss": "https://cognito-idp.us-west-2.amazonaws.com/pool",
                **changes,
            },
            private,
            algorithm="RS256",
        )

    assert auth.verify(sign()) == "a"
    for token in (
        "local",
        sign(exp=now - 1),
        sign(aud="other"),
        sign(iss="wrong"),
        sign(token_use="access"),
    ):
        with pytest.raises(HTTPException) as error:
            auth.verify(token)
        assert error.value.status_code == 401
