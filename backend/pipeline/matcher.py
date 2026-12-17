"""Inspectable temporal matching and conservative recipe compilation.

Scores rank candidates. They are not probabilities. No provider call occurs here.
"""

import re
from typing import Literal

from pydantic import Field

from .models import (
    Alignment,
    Clarification,
    Evidence,
    Fact,
    Ingredient,
    Quantity,
    Recipe,
    Record,
    Score,
    Step,
    Utterance,
    VisualEvent,
)


class Matcher(Record):
    strategy: Literal["semantic", "nearest", "transcript"] = "semantic"
    window: float = Field(default=12, gt=0, le=60)
    threshold: float = 0.62
    tie_margin: float = 0.055


GROUPS = [
    {"add", "pour", "sprinkle"},
    {"mix", "stir", "beat"},
    {"simmer", "boil", "heat", "cook"},
    {"slice", "chop"},
    {"grind", "crush", "blend"},
    {"strain", "drain"},
]
NONCURRENT = re.compile(
    r"\b(?:do not|don['’]?t|never|later|next time|will|baad mein|mat|nahi|nahin|dalenge|denge)\b"
    r"|(?:^|\s)(?:मत|नहीं|ना|बाद में|फिर कभी)(?:\s|[।,.]|$)|(?:ेंगे|ेंगी|ूँगा|ूँगी)(?:\s|[।,.]|$)",
    re.IGNORECASE,
)
VAGUE = re.compile(
    r"thod|thor[ai]|itn[ai]|some|little|enough|to taste|थोड|थोड़|इतना|इतनी|स्वादानुसार", re.IGNORECASE
)
DURATION = re.compile(
    r"(\d+|one|two|three|एक|दो|तीन)\s*(minutes?|mins?|seconds?|secs?|मिनट|सेकंड|सेकेंड)", re.IGNORECASE
)
NUMBERS = {"one": 1, "two": 2, "three": 3, "एक": 1, "दो": 2, "तीन": 3}


def timer(text: str, wording: str | None) -> int | None:
    if not wording or wording not in text or not (match := DURATION.fullmatch(wording.lower())):
        return None
    count, unit = match.groups()
    seconds = (int(count) if count.isdigit() else NUMBERS[count]) * (
        60 if unit.startswith(("m", "म")) else 1
    )
    return seconds if 0 < seconds <= 86400 else None


def distance(u: Utterance, e: VisualEvent) -> float:
    return abs((u.start + u.end - e.start - e.end) / 2)


def words(value: str | None) -> set[str]:
    name = " ".join((value or "").casefold().split())
    if name in {"clarified butter", "घी"}:
        name = "ghee"
    if name in {"chai", "चाय"}:
        name = "tea"
    return {w.removesuffix("s") for w in name.split()}


CLAUSE = re.compile(r"[।,;.!?]|\s+(?:लेकिन|मगर|परंतु|but|however)\s+", re.IGNORECASE)
CONDITION = re.compile(r"^(?:जब तक|jab tak|until)\s", re.IGNORECASE)


def current_clause(u: Utterance, fact: Fact) -> str | None:
    """Inspect the whole containing clause, even for a truncated provider excerpt."""
    if fact.intent != "current" or fact.action == "unknown":
        return None
    if not NONCURRENT.search(u.text):
        return u.text
    parts = [p.strip() for p in CLAUSE.split(u.text) if p.strip()]
    if fact.cue and CONDITION.match(fact.cue):
        parts = [p for p in parts if p != fact.cue]
    if fact.source_clause:
        parts = [p for p in parts if fact.source_clause.strip(" ।,;.!?") in p]
    if len(parts) != 1 or NONCURRENT.search(parts[0]) or CONDITION.match(parts[0]):
        return None
    return parts[0]


def score(fact: Fact, event: VisualEvent, delta: float, cfg: Matcher) -> Score:
    exact = fact.action == event.action
    compatible = any({fact.action, event.action} <= group for group in GROUPS)
    a, b = words(fact.ingredient), words(event.ingredient)
    overlap = bool(a & b)
    # Avoid matching "black pepper" and "black salt" merely on color.
    if a and b and not (a <= b or b <= a):
        overlap = False
    action = 0.4 if exact else 0.24 if compatible else 0
    ingredient = 0.32 if overlap else 0
    semantics = (0.1 if compatible or exact else 0) + (
        0.07 if words(fact.cue) & words(event.state) else 0
    )
    time = 0.18 * max(0, 1 - delta / cfg.window)
    contradiction = -1 if (a and b and not overlap) or not (compatible or exact) else 0
    return Score(
        action=action,
        ingredient=ingredient,
        semantics=semantics,
        time=time,
        contradiction=contradiction,
        total=action + ingredient + semantics + time + contradiction,
    )


def align(u: Utterance, fact: Fact, events: list[VisualEvent], cfg: Matcher) -> Alignment:
    def link(event=None, parts=None, reason=None):
        return Alignment(
            utterance_id=u.id,
            narration_start=u.start,
            narration_end=u.end,
            start=event.start if event else None,
            end=event.end if event else None,
            event_id=event.id if event else None,
            score=parts,
            rejection=reason,
        )

    if cfg.strategy == "transcript":
        return link(reason="Transcript only")
    available = [e for e in events if distance(u, e) <= cfg.window and not e.ambiguous]
    if not available:
        return link(reason="No clear observation in the time window")
    if cfg.strategy == "nearest":
        return link(min(available, key=lambda e: distance(u, e)))
    candidates = [(e, score(fact, e, distance(u, e), cfg)) for e in available]
    candidates.sort(key=lambda item: item[1].total, reverse=True)
    event, parts = candidates[0]
    if parts.total < cfg.threshold or (fact.action in GROUPS[0] and not parts.ingredient):
        return link(parts=parts, reason="Insufficient agreement")
    if len(candidates) > 1 and parts.total - candidates[1][1].total < cfg.tie_margin:
        return link(parts=parts, reason="Two observations are too close to distinguish")
    return link(event, parts)


def quantity(u: Utterance, fact: Fact) -> Quantity:
    raw = fact.quantity if fact.quantity and fact.quantity in u.text else None
    supported = bool(raw and not VAGUE.search(raw))
    return Quantity(
        wording=raw or "Unspecified",
        provenance="spoken" if supported else "unresolved",
        evidence_ids=[u.id] if raw else [],
    )


def compile_recipe(evidence: Evidence, cfg: Matcher | None = None) -> Recipe:
    cfg = cfg or Matcher()
    events = {e.id: e for e in evidence.events}
    matches = []
    used = set()
    for u in sorted(evidence.utterances, key=lambda item: item.start):
        for fact in u.facts:
            if not current_clause(u, fact):
                continue
            link = align(u, fact, evidence.events, cfg)
            # One event can support distinct claims. Repeated additions of the same
            # ingredient cannot both be verified by the same visual occurrence.
            if link.event_id and fact.action in GROUPS[0] and cfg.strategy == "semantic":
                key = (link.event_id, frozenset(words(fact.ingredient)))
                if key in used:
                    link = link.model_copy(
                        update={
                            "event_id": None,
                            "start": None,
                            "end": None,
                            "rejection": "Repeated addition without separate evidence",
                        }
                    )
                used.add(key)
            matches.append((u, fact, link))
    matches.sort(key=lambda item: item[2].start if item[2].start is not None else item[0].start)
    steps, alignments, ingredients, questions = [], [], [], []
    for i, (u, fact, link) in enumerate(matches, 1):
        step_id = f"step{i}"
        event = events.get(link.event_id)
        ids = []
        if fact.ingredient and (
            fact.action in GROUPS[0]
            or fact.quantity
            or not any(words(x.name) == words(fact.ingredient) for x in ingredients)
        ):
            amount = quantity(u.model_copy(update={"text": current_clause(u, fact)}), fact)
            ids.append(f"i{i}")
            ingredients.append(Ingredient(id=ids[0], name=fact.ingredient, quantity=amount))
            if amount.provenance == "unresolved":
                questions.append(
                    Clarification(
                        id=f"q{len(questions) + 1}",
                        step_id=step_id,
                        question=f"How much {fact.ingredient} did you use here?",
                        kind="quantity",
                    )
                )
        if not event:
            questions.append(
                Clarification(
                    id=f"q{len(questions) + 1}",
                    step_id=step_id,
                    question=f"What instruction should we keep from “{u.text[:90]}”? The action is unverified.",
                    kind="action",
                )
            )
        instruction = f"{fact.action.capitalize()} {fact.ingredient or ''}".strip() + "."
        steps.append(
            Step(
                id=step_id,
                instruction=instruction,
                quote=u.text,
                cue=fact.cue if fact.cue and fact.cue in u.text else None,
                observed_state=event.state if event else None,
                prohibitions=[
                    f.source_clause
                    for f in u.facts
                    if f.intent == "negated" and f.source_clause and f.source_clause in u.text
                ],
                start=link.start,
                end=link.end,
                narration_start=u.start,
                narration_end=u.end,
                ingredient_ids=ids,
                evidence_ids=[u.id] + ([event.id] if event else []),
                timer_seconds=timer(current_clause(u, fact), fact.duration_text),
            )
        )
        alignments.append(link)
    data = evidence.model_dump()
    data["metadata"]["matcher"] = cfg.model_dump()
    return Recipe(
        **data,
        version=1,
        steps=steps,
        alignments=alignments,
        ingredients=ingredients,
        clarifications=questions,
    )
