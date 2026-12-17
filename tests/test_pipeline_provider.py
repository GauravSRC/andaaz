"""No network or real identities. Only the provider boundary is replaced."""

import json
from unittest.mock import patch

import pytest

from backend.pipeline import PipelineError, Recipe, gemini, run_stage
from backend.pipeline.fixture import chai


@pytest.fixture
def context(monkeypatch):
    monkeypatch.setenv("GEMINI_FREE_TIER_VERIFIED", "true")
    monkeypatch.setenv("MAX_MODEL_CALLS", "6")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-4-hydrogen")
    monkeypatch.setattr(gemini.time, "sleep", lambda _: None)
    return {"job_id": "test", "mode": "local", "gemini_key": "offline"}


def test_gemini_requests_are_separate_and_anchored(tmp_path, context, monkeypatch):
    evidence = chai("test")

    def cache(name, data):
        (tmp_path / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")

    cache(
        "validate",
        {
            "source_id": "test",
            "source_hash": "0" * 64,
            "time_base": "1/30",
            "origin": 0,
            "duration": 20,
        },
    )
    cache(
        "transcribe",
        {
            "utterances": [u.model_dump(exclude={"facts"}) for u in evidence.utterances],
            "revision": "offline",
        },
    )
    cache(
        "frames",
        {"frames": [f.model_dump() for f in evidence.frames], "sampling": "adaptive", "budget": 8},
    )
    for frame in evidence.frames:
        (tmp_path / f"{frame.id}.jpg").write_bytes(b"image")

    def generate(key, model, contents, schema, tokens):
        assert tokens <= 8192
        if schema == gemini.Speech:
            assert not any(isinstance(c, bytes) for c in contents)
            result = {
                "rows": [
                    {"utterance_id": u.id, "facts": [f.model_dump() for f in u.facts]}
                    for u in evidence.utterances
                ]
            }
        else:
            assert contents[0] == gemini.VISION_PROMPT
            assert [label.split()[0] for label in contents[1::2]] == [f.id for f in evidence.frames]
            assert "at 4.000s, gap from previous sample: 2.000s" in contents[3]
            assert contents[2::2] == [b"image"] * 8
            result = {
                "events": [
                    e.model_dump(exclude={"start", "end", "id", "source_id"})
                    for e in evidence.events
                ]
            }
        return json.dumps(result), "stub"

    monkeypatch.setattr(gemini, "generate", generate)
    for stage in ("speech", "vision"):
        cache(stage, run_stage(stage, tmp_path, context))
    recipe = Recipe.model_validate(run_stage("match", tmp_path, context))
    assert recipe.steps[1].end < recipe.steps[1].narration_start
    assert recipe.metadata["vision"]["model_versions"] == ["stub"]
    assert recipe.events[2].ambiguous
    assert recipe.steps[2].start is None


def test_no_keys_or_unverified_tier(context, monkeypatch):
    with pytest.raises(PipelineError, match="GEMINI_API_KEY"):
        gemini.Budget({})
    monkeypatch.delenv("GEMINI_FREE_TIER_VERIFIED")
    with pytest.raises(PipelineError, match="free tier"):
        gemini.Budget(context)


def test_provider_grammar_is_compact_and_local_bounds_are_strict():
    raw = json.dumps(gemini.provider_schema(gemini.Speech))
    assert "maxItems" not in raw and "maxLength" not in raw
    assert "enum" in raw and "required" in raw
    with pytest.raises(ValueError):
        gemini.Speech.model_validate({"rows": [{"utterance_id": "a", "facts": []}] * 129})


@pytest.mark.parametrize(
    "bad",
    [
        "invalid",
        "{}",
        '{"rows":[], "unknown":true}',
        '{"rows":[{"utterance_id":"foreign","facts":[]}]}',
    ],
)
def test_malformed_or_foreign_never_becomes_fixture(context, bad):
    with patch.object(gemini, "generate", return_value=(bad, "stub")) as request:
        with pytest.raises(PipelineError, match="invalid evidence"):
            gemini.speech(context, chai().model_dump(), 8)
        assert request.call_count == 2


def test_invalid_frame_and_budget_limit(context, monkeypatch, tmp_path):
    for frame in chai().frames:
        (tmp_path / f"{frame.id}.jpg").write_bytes(b"image")
    event = chai().events[0].model_dump(exclude={"start", "end", "source_id", "id"})
    event["frame_ids"] = ["f999"]
    monkeypatch.setenv("MAX_MODEL_CALLS", "2")
    with patch.object(
        gemini, "generate", return_value=(json.dumps({"events": [event]}), "stub")
    ) as request:
        with pytest.raises(PipelineError, match="invalid evidence"):
            gemini.vision(context, tmp_path, chai().model_dump(), used=1)
        assert request.call_count == 1


def test_timeout_bounded(context):
    with patch.object(gemini, "generate", side_effect=TimeoutError) as request:
        with pytest.raises(PipelineError, match="timed out"):
            gemini.speech(context, chai().model_dump(), 8)
        assert request.call_count == 2


def test_sdk_429_redacted(context):
    genai = pytest.importorskip("google.genai")
    with patch.object(genai, "Client") as client:
        request = client.return_value.__enter__.return_value.models.generate_content
        request.side_effect = genai.errors.APIError(429, {"message": "private payload"})
        with pytest.raises(PipelineError, match="quota") as exc:
            gemini.speech(context, chai().model_dump(), 8)
        assert request.call_count == 1
        assert "private" not in str(exc.value)
        assert request.call_args.kwargs["config"].response_json_schema
