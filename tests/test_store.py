import pytest

from backend.store import Conflict, Quota, Store, Upload


def test_jobs_survive_reopening_and_stale_writes_fail(tmp_path, monkeypatch):
    monkeypatch.setenv("USER_DAILY_LIMIT", "1")
    monkeypatch.setenv("GLOBAL_DAILY_LIMIT", "2")
    store = Store("local", tmp_path)
    upload = Upload(title="Daal", size=130, mime="video/mp4", language="hi", permission=True)
    job = store.create("asha", upload)
    other = Store("local", tmp_path)
    assert other.list("asha") == [job]
    assert not other.list("another")
    with pytest.raises(Quota):
        store.create("asha", upload)
    other.create("another", upload)
    with pytest.raises(Quota):
        store.create("third", upload)
    first = store.change(job, version=1, status="ready")
    with pytest.raises(Conflict):
        other.change(job, version=1, status="failed")
    store.change(first, status="deleted")
    assert not other.get(job.id)
    with pytest.raises(Conflict):
        other.change(first, status="ready")


def test_expiry_removes_local_media_and_preserves_active_jobs(tmp_path):
    from backend import assets

    store = Store("demo", tmp_path)
    upload = Upload(title="Chai", size=4, language="hi", mime="video/mp4", permission=True)
    fresh = store.create("cook", upload)
    expired = store.change(store.create("cook", upload), expires=1)
    for job in (fresh, expired):
        assets.put(store, assets.temp(job), b"data")
        assets.put(store, assets.key_for(job, "match.json"), b"{}")
    store.expire_local()
    assert store.list("cook") == [fresh]
    assert not (store.base / assets.key_for(expired, "")).exists()
    assert not (store.base / assets.temp(expired)).exists()
    assert assets.read(store, assets.temp(fresh)) == b"data"
