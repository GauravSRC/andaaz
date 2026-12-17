"""Synthetic evaluation mechanics only. No model performance is inferred."""

from collections import Counter

import pytest

from backend.pipeline import sample
from scripts.evaluate import NA, Review, Sheet, metrics, report, score, variants


def test_missing_judgments_not_perfect():
    result = metrics(Counter())
    assert result["coverage"]["value"] == NA
    assert result["mean_processing_seconds"]["value"] == NA
    runs = dict(variants(sample()))
    assert runs["adaptive"].events == runs["nearest"].events
    assert not runs["transcript"].events
    totals = score(runs["transcript"], {})
    assert totals["abstained"] == 4
    assert metrics(totals)["precision"]["value"] == NA
    evaluated = score(
        runs["adaptive"],
        {
            "step1": Review(interval=[4, 5], correct_link=False),
            "step2": Review(supported_quantity=False),
        },
    )
    assert evaluated["error_seconds"] == 1
    assert metrics(evaluated)["precision"] == {"numerator": 0, "denominator": 1, "value": 0}
    assert evaluated["unsupported_quantities"] == 1
    with pytest.raises(ValueError, match="Outside"):
        score(runs["adaptive"], {"step1": Review(interval=[0, 100])})
    condition = Review(condition_expected=True, condition_recovered=True)
    with pytest.raises(ValueError, match="Missing stated"):
        score(runs["adaptive"], {"step1": condition})
    assert score(runs["transcript"], {"step3": condition})["stated"] == 1
    with pytest.raises(ValueError, match="Missing visual"):
        score(runs["transcript"], {"step3": Review(cue_expected=True, cue_recovered=True)})


def test_paired_frozen_evaluation_and_duplicate_detection(tmp_path):
    fake = sample()
    fake.metadata.pop("illustrative")
    fake.metadata.update(
        source_hash="b" * 64,
        sampling="adaptive",
        frame_budget=8,
        vision={"model": "stub", "prompt": "test"},
        processing_seconds=4.3,
    )
    runs = dict(variants(fake))
    alternate = fake.model_copy(deep=True)
    alternate.metadata["sampling"] = "uniform"
    runs["uniform"] = alternate
    for folder in ("first", "duplicate"):
        root = tmp_path / folder
        root.mkdir()
        for name, recipe in runs.items():
            (root / (name + ".json")).write_text(recipe.model_dump_json(), encoding="utf8")
        sheet = Sheet(
            consent=True, source_hash="b" * 64, split="development", reviews={k: {} for k in runs}
        )
        (root / "annotation.json").write_text(sheet.model_dump_json())
        if folder == "first":
            results = report(tmp_path)
            assert (
                results["development"]["paired_adaptive"]["mean_processing_seconds"]["value"] == 4.3
            )
            assert results["held-out"]["adaptive"]["mean_processing_seconds"]["value"] == NA
    with pytest.raises(ValueError, match="Duplicate"):
        report(tmp_path)
