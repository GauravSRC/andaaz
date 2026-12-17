"""Evidence contracts. Every cache record is scoped to a single source."""

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

Text = Annotated[str, Field(min_length=1, max_length=160)]
Action = Literal[
    "add",
    "pour",
    "sprinkle",
    "stir",
    "mix",
    "beat",
    "knead",
    "roll",
    "shape",
    "chop",
    "slice",
    "grate",
    "grind",
    "blend",
    "crush",
    "peel",
    "wash",
    "soak",
    "boil",
    "simmer",
    "heat",
    "cook",
    "steam",
    "fry",
    "roast",
    "bake",
    "flip",
    "cover",
    "rest",
    "cool",
    "drain",
    "strain",
    "remove",
    "serve",
    "unknown",
]


class PipelineError(Exception):
    """Only curated messages are suitable for display or operational logs."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_strip_whitespace=True)


class Fact(Record):
    source_clause: Text | None = None
    action: Action
    ingredient: Text | None
    quantity: Text | None
    cue: Text | None
    duration_text: Text | None
    intent: Literal["current", "future", "negated", "unclear"]


class Interval(Record):
    source_id: Text
    id: Text
    start: float = Field(ge=0)
    end: float = Field(ge=0)

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.end < self.start:
            raise ValueError("Reversed interval")
        return self


class Utterance(Interval):
    text: str = Field(min_length=1, max_length=2000)
    language: Text
    provenance: Text
    facts: list[Fact] = Field(default_factory=list)


class Frame(Record):
    source_id: Text
    id: str = Field(pattern=r"^f\d{3,6}$")
    pts: int
    time: float = Field(ge=0)


class VisualEvent(Interval):
    frame_ids: list[Text] = Field(min_length=1)
    action: Action
    ingredient: Text | None
    state: Text | None
    ambiguous: bool


class Score(Record):
    action: float
    ingredient: float
    semantics: float
    time: float
    contradiction: float
    total: float


class Alignment(Record):
    utterance_id: Text
    event_id: Text | None
    narration_start: float
    narration_end: float
    start: float | None
    end: float | None
    score: Score | None
    rejection: Text | None


class Quantity(Record):
    wording: Text
    value: float | None = None
    unit: Text | None = None
    provenance: Literal[
        "spoken", "visible-text", "cook-confirmed", "reviewer-provided", "unresolved"
    ]
    evidence_ids: list[Text]


class Ingredient(Record):
    id: Text
    name: Text
    quantity: Quantity


class Step(Record):
    id: Text
    instruction: str
    cue: Text | None
    observed_state: Text | None = None
    prohibitions: list[Text] = Field(default_factory=list)
    start: float | None
    end: float | None
    quote: str
    narration_start: float
    narration_end: float
    timer_seconds: int | None = Field(default=None, gt=0, le=86400)
    ingredient_ids: list[Text]
    evidence_ids: list[Text]


class Clarification(Record):
    id: Text
    step_id: Text
    question: str
    answer: Text | None = None
    kind: Literal["quantity", "action"]


class Change(Record):
    version: int
    clarification_id: Text
    answer: Text


def index(records: list) -> dict:
    result = {r.id: r for r in records}
    if len(result) != len(records):
        raise ValueError("Duplicate ID")
    return result


class Evidence(Record):
    source_id: Text
    duration: float = Field(gt=0)
    frames: list[Frame]
    events: list[VisualEvent]
    utterances: list[Utterance]
    metadata: dict = Field(default_factory=dict)

    @model_validator(mode="after")
    def references(self) -> Self:
        frames = index(self.frames)
        for item in index([*self.frames, *self.events, *self.utterances]).values():
            if item.source_id != self.source_id:
                raise ValueError("Cross-source reference")
            if (item.time if isinstance(item, Frame) else item.end) > self.duration:
                raise ValueError("Evidence outside duration")
        for event in self.events:
            if not set(event.frame_ids) <= frames.keys():
                raise ValueError("Unknown frame ID")
            times = [frames[f].time for f in event.frame_ids]
            if (event.start, event.end) != (min(times), max(times)):
                raise ValueError("Event outside its frames")
        return self


class Recipe(Evidence):
    version: int = Field(ge=1)
    steps: list[Step]
    alignments: list[Alignment]
    ingredients: list[Ingredient]
    clarifications: list[Clarification]
    changes: list[Change] = Field(default_factory=list)

    @model_validator(mode="after")
    def links(self) -> Self:
        spoken, seen = index(self.utterances), index(self.events)
        steps, questions, ingredients = (
            index(self.steps),
            index(self.clarifications),
            index(self.ingredients),
        )
        for ingredient in ingredients.values():
            quantity = ingredient.quantity
            if not set(quantity.evidence_ids) <= (spoken.keys() | seen.keys()):
                raise ValueError("Unknown quantity evidence")
            if quantity.provenance == "spoken" and not any(
                uid in spoken and quantity.wording in spoken[uid].text
                for uid in quantity.evidence_ids
            ):
                raise ValueError("Unanchored quantity wording")
            if quantity.provenance == "unresolved" and (
                quantity.value is not None or quantity.unit
            ):
                raise ValueError("Unresolved quantities cannot assert a measurement")
        for q in questions.values():
            if q.step_id not in steps:
                raise ValueError("Question missing step")
        for change in self.changes:
            if change.clarification_id not in questions or not 1 < change.version <= self.version:
                raise ValueError("Change missing revision or question")
        for step, link in zip(self.steps, self.alignments, strict=True):
            speech = spoken.get(link.utterance_id)
            event = seen.get(link.event_id)
            if speech is None or (link.event_id is not None and event is None):
                raise ValueError("Unknown linked evidence")
            if step.cue and (
                step.cue not in speech.text
                or not any(f.intent == "current" and f.cue == step.cue for f in speech.facts)
            ):
                raise ValueError("Unanchored completion condition")
            if step.observed_state and (not event or event.state != step.observed_state):
                raise ValueError("Unanchored appearance")
            if any(p not in speech.text for p in step.prohibitions):
                raise ValueError("Unanchored prohibition")
            if step.timer_seconds is not None:
                from .matcher import timer

                if not any(
                    f.intent == "current"
                    and timer(speech.text, f.duration_text) == step.timer_seconds
                    for f in speech.facts
                ):
                    raise ValueError("Unsupported timer")
            expected = [speech.id] + ([event.id] if event else [])
            times = (
                speech.start,
                speech.end,
                event.start if event else None,
                event.end if event else None,
            )
            if (
                step.evidence_ids != expected
                or step.quote != speech.text
                or any(
                    (item.narration_start, item.narration_end, item.start, item.end) != times
                    for item in (step, link)
                )
            ):
                raise ValueError("Mismatched linked evidence")
            for key in step.ingredient_ids:
                ingredient = ingredients.get(key)
                if not ingredient or not set(ingredient.quantity.evidence_ids) <= set(expected):
                    raise ValueError("Missing ingredient evidence")
        return self


def confirm(recipe: Recipe, answers: dict[str, str]) -> Recipe:
    """Create a new version while leaving ASR, visual events and prior versions intact."""
    result = recipe.model_copy(deep=True)
    result.version += 1
    questions = index(result.clarifications)
    steps, ingredients = index(result.steps), index(result.ingredients)
    if not answers or not answers.keys() <= questions.keys():
        raise ValueError("Choose at least one existing question")
    for key, raw in answers.items():
        if not isinstance(raw, str) or not 1 <= len(answer := raw.strip()) <= 160:
            raise ValueError("Answers must contain 1–160 characters")
        question = questions[key]
        question.answer = answer
        step = steps[question.step_id]
        if question.kind == "quantity":
            ingredients[step.ingredient_ids[0]].quantity = Quantity(
                wording=answer,
                provenance="reviewer-provided" if recipe.metadata.get("asr") else "cook-confirmed",
                evidence_ids=[],
            )
        else:
            step.instruction = answer
        result.changes.append(Change(version=result.version, clarification_id=key, answer=answer))
    return Recipe.model_validate(result.model_dump())
