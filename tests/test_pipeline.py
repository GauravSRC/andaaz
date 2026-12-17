import pytest

from backend.pipeline import Recipe, confirm, sample
from backend.pipeline.fixture import chai
from backend.pipeline.matcher import Matcher, compile_recipe, timer


def test_lead_lag_and_nonnumeric_quantity():
    recipe = sample()
    first, second, *_ = recipe.steps
    assert first.narration_end < first.start and second.end < second.narration_start
    amount = recipe.ingredients[0].quantity
    assert amount.wording == "थोड़ा सा" and amount.value is None
    assert amount.provenance == "unresolved"
    assert all(not s.timer_seconds for s in recipe.steps)
    assert timer("Cook for 2 minutes", "2 minutes") == 120
    assert timer("Cook until dark", "2 minutes") is None


def test_revisions_preserve_observations():
    original = sample()
    new = confirm(original, {"q1": "one pinch"})
    assert new.version == 2 and original.version == 1
    assert new.utterances == original.utterances
    assert new.ingredients[0].quantity.provenance == "cook-confirmed"
    assert original.clarifications[0].answer is None
    for answers in ({}, {"q0": "unknown"}, {"q1": " "}):
        with pytest.raises(ValueError):
            confirm(original, answers)


@pytest.mark.parametrize(
    "text", ["Do not add ginger", "मैं बाद में डालूँगी", "We will add ginger later", "अदरक मत डालो"]
)
def test_future_and_negation_not_current(text):
    data = chai()
    data.utterances[0].text = text
    assert "u1" not in {a.utterance_id for a in compile_recipe(data).alignments}


@pytest.mark.parametrize(
    "other,intent", [("चीनी नहीं डालें", "negated"), ("चीनी बाद में डालेंगे", "future")]
)
def test_mixed_actions_stay_in_their_clause(other, intent):
    data = chai()
    u = data.utterances[0]
    u.text = "अदरक डालें, लेकिन " + other + "।"
    u.facts[0].source_clause = "अदरक डालें"
    sugar = u.facts[0].model_copy(
        update={"source_clause": other, "ingredient": "sugar", "intent": intent}
    )
    u.facts.append(sugar)
    first = compile_recipe(data).steps[0]
    assert "ginger" in first.instruction and first.quote == u.text
    assert first.prohibitions == ([other] if intent == "negated" else [])
    sugar.intent = "current"
    for anchor in ("चीनी", other, None):
        sugar.source_clause = anchor
        assert len(compile_recipe(data).steps) == 4


@pytest.mark.parametrize("cue", ["जब तक दूध दिखाई नहीं दे", "जब तक रंग गहरा हो जाए"])
def test_condition_is_not_a_prohibition_or_observation(cue):
    data = chai()
    u = data.utterances[2]
    u.text = cue + ", पकाएँ।"
    u.facts[0].cue = cue
    data.events[2].state = "Liquid remains pale."
    step = compile_recipe(data).steps[2]
    assert step.cue == cue and step.observed_state == "Liquid remains pale."
    assert not step.prohibitions and step.quote == u.text
    assert compile_recipe(data).steps[0].cue is None


def test_small_ingredient_aliases_preserve_source_and_distinctions():
    data = chai()
    data.utterances[0].facts[0].ingredient = "clarified butter"
    data.events[0].ingredient = "ghee"
    recipe = compile_recipe(data)
    assert recipe.alignments[0].event_id == "v1"
    assert recipe.ingredients[0].name == "clarified butter"
    assert recipe.events[0].ingredient == "ghee"
    data.utterances[0].facts[0].ingredient = "chai"
    data.events[0].ingredient = "tea"
    assert compile_recipe(data).alignments[0].event_id == "v1"
    data.utterances[0].facts[0].ingredient = "black pepper"
    data.events[0].ingredient = "black salt"
    assert compile_recipe(data).alignments[0].event_id is None


def test_off_camera_and_ambiguous_abstentions():
    data = chai()
    data.events[0].ambiguous = True
    assert compile_recipe(data).alignments[0].event_id is None
    data.events.clear()
    result = compile_recipe(data)
    assert all(a.event_id is None and a.rejection for a in result.alignments)
    assert all(s.start is None for s in result.steps)


def test_repeated_addition_requires_distinct_observation():
    data = chai()
    data.utterances[1].facts = data.utterances[0].facts
    data.events[1].ingredient = data.events[0].ingredient
    assert [a.event_id for a in compile_recipe(data).alignments][:2] == ["v1", "v2"]
    data.events.pop(1)
    assert [a.event_id for a in compile_recipe(data).alignments][:2] == ["v1", None]
    data.events.append(data.events[0].model_copy(update={"id": "tie"}))
    assert "distinguish" in compile_recipe(data).alignments[0].rejection


def test_comparisons_share_evidence():
    data = chai()
    data.events[0].ingredient, data.events[1].ingredient = "tea leaves", "grated ginger"

    def links(strategy):
        return {
            a.utterance_id: a.event_id
            for a in compile_recipe(data, Matcher(strategy=strategy)).alignments
        }

    assert links("nearest")["u1"] == "v1"
    assert links("semantic")["u1"] == "v2"
    assert set(links("transcript").values()) == {None}
    assert compile_recipe(data, Matcher(window=1)).alignments[0].event_id is None


@pytest.mark.parametrize(
    "section,key,value",
    [
        ("frames", "time", 22),
        ("events", "source_id", "other"),
        ("events", "frame_ids", ["f999"]),
        ("utterances", "end", 99),
        ("steps", "start", 7),
        ("steps", "timer_seconds", 120),
        ("steps", "evidence_ids", ["u2"]),
    ],
)
def test_broken_evidence_is_rejected(section, key, value):
    data = sample().model_dump()
    data[section][0][key] = value
    with pytest.raises(ValueError):
        Recipe.model_validate(data)


def test_quantity_wording_cannot_be_invented_from_an_existing_reference():
    data = sample().model_dump()
    data["ingredients"][1]["quantity"]["wording"] = "200 grams"
    with pytest.raises(ValueError, match="Unanchored quantity"):
        Recipe.model_validate(data)
    data = sample().model_dump()
    data["ingredients"][0]["quantity"].update(value=100, unit="ml")
    with pytest.raises(ValueError, match="cannot assert"):
        Recipe.model_validate(data)
