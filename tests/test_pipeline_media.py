"""Offline checks. Only the local FFmpeg integration needs video dependencies."""

import json
import shutil
from pathlib import Path

import pytest

from backend.pipeline import PipelineError, run_stage, weights
from backend.pipeline.media import tool
from backend.pipeline.models import Frame
from backend.pipeline.sampling import Candidate, select


def test_model_preparation_fails_closed_on_bad_artifact(tmp_path, monkeypatch):
    prepared = tmp_path / "prepared"
    prepared.mkdir()
    (prepared / "model.bin").write_bytes(b"not the pinned model")
    monkeypatch.setenv("WHISPER_ROOT", str(tmp_path / "weights"))
    with pytest.raises(RuntimeError, match="Invalid prepared artifact"):
        weights.prepare(prepared)
    monkeypatch.setenv("AWS_LAMBDA_FUNCTION_NAME", "test")
    with pytest.raises(RuntimeError, match="Rebuild"):
        weights.prepare()


def test_uniform_and_adaptive_use_identical_budgets():
    pool = [
        Candidate(Frame(source_id="x", id=f"f{i:03}", time=i, pts=i * 30), 50 if i == 3 else 1, b"")
        for i in range(17)
    ]
    uniform = select(pool, [6], 4, "uniform")
    adaptive = select(pool, [6], 4, "adaptive")
    assert len(adaptive) == len(uniform) == 4
    assert [x.frame.time for x in adaptive] == [0, 3, 6, 16]
    assert [x.frame.time for x in uniform] == [0, 5, 11, 16]


@pytest.mark.parametrize(
    "mime,limit,code",
    [
        ("image/png", 1024, "invalid_media"),
        ("video/mp4", 2, "size"),
        ("video/webm", 1024, "invalid_media"),
    ],
)
def test_invalid_inputs_fail_before_model_calls(tmp_path, mime, limit, code):
    (tmp_path / "source.mp4").write_bytes(b"invalid data")
    with pytest.raises(PipelineError) as exc:
        run_stage("validate", tmp_path, {"job_id": "a", "mime": mime, "max_bytes": limit})
    assert exc.value.code == code


def test_ffmpeg_decode_and_pts(tmp_path, monkeypatch):
    pytest.importorskip("av")
    if not all(
        shutil.which(name) or shutil.which(name, path=str(Path(".andaaz/bin").absolute()))
        for name in ("ffprobe", "ffmpeg")
    ):
        pytest.skip("FFmpeg integration requires ffmpeg and ffprobe")
    ctx = {"job_id": "test", "mime": "video/mp4"}
    path = tmp_path / "source.mp4"
    tool(
        "ffmpeg",
        "-f",
        "lavfi",
        "-i",
        "testsrc2=duration=3:size=128x96:rate=10",
        "-f",
        "lavfi",
        "-i",
        "anullsrc=r=16000:cl=mono",
        "-t",
        "3",
        "-c:v",
        "libx264",
        "-c:a",
        "aac",
        path,
    )
    with pytest.raises(PipelineError, match="seconds"):
        run_stage("validate", tmp_path, {**ctx, "max_seconds": 2})
    with pytest.raises(PipelineError, match="changed"):
        run_stage("validate", tmp_path, {**ctx, "source_hash": "0" * 64})
    info = run_stage("validate", tmp_path, ctx)
    (tmp_path / "validate.json").write_text(json.dumps(info))
    (tmp_path / "transcribe.json").write_text('{"utterances":[]}')
    monkeypatch.setenv("MAX_FRAMES", "3")
    manifest = run_stage("frames", tmp_path, ctx)
    frames = manifest["frames"]
    assert len(frames) == len(list(tmp_path.glob("*.jpg"))) == 3
    assert frames[-1]["time"] == pytest.approx(2.5)
    assert frames[-1]["pts"] > frames[-1]["time"]
    path.write_bytes(path.read_bytes()[:60])
    with pytest.raises(PipelineError):
        run_stage("validate", tmp_path, ctx)


def test_asr_receives_pcm_without_a_second_container_decode(tmp_path, monkeypatch):
    from types import SimpleNamespace

    import numpy as np

    from backend.pipeline import media

    def transcribe(pcm, **kwargs):
        assert pcm.dtype == np.float32 and len(pcm) == 16000
        assert kwargs["word_timestamps"] and kwargs["language"] == "hi"
        return [SimpleNamespace(start=0.1, end=1.0, text="chai", words=[])], None

    monkeypatch.setattr(media, "model", lambda: SimpleNamespace(transcribe=transcribe))
    monkeypatch.setattr(media, "tool", lambda *args: np.zeros(16000, dtype="<f4").tobytes())
    result = media.transcribe(
        tmp_path / "source.mp4", {"source_id": "a", "duration": 1.0, "format": "mov"}, "hi"
    )
    assert result["raw"][0]["text"] == "chai"


def test_long_pause_splits_replay_without_rewriting_source():
    from types import SimpleNamespace

    from backend.pipeline.media import phrases

    segment = SimpleNamespace(
        start=2.5,
        end=10,
        text=" गिलास में डालें। फिर मिलाएँ।",
        words=[
            SimpleNamespace(start=2.5, end=3, word=" गिलास में"),
            SimpleNamespace(start=3.1, end=4, word=" डालें।"),
            SimpleNamespace(start=8.9, end=10, word=" फिर मिलाएँ।"),
        ],
    )
    assert phrases(segment) == [(2.5, 4, " गिलास में डालें।"), (8.9, 10, " फिर मिलाएँ।")]
    segment.words.pop()
    assert phrases(segment) == [(2.5, 10, segment.text)]
