"""Illustrative observations for the original twenty-second Masala chai animation."""

from .models import Evidence, Fact, Frame, Utterance, VisualEvent


def chai(source_id: str = "sample") -> Evidence:
    rows = [
        (
            0.1,
            1.8,
            "थोड़ा सा कद्दूकस किया हुआ अदरक डालें।",
            "add",
            "grated ginger",
            "थोड़ा सा",
            2,
            4,
            "Ginger is scattered across the surface.",
        ),
        (
            9.2,
            10.9,
            "एक चम्मच चाय पत्ती डाली है।",
            "add",
            "tea leaves",
            "एक चम्मच",
            7,
            9,
            "Tea leaves spread through the water.",
        ),
        (
            11,
            13.8,
            "जब तक रंग गहरा हो जाए, धीमी आँच पर पकाएँ।",
            "simmer",
            None,
            None,
            11,
            14,
            "The tea turns deep amber.",
        ),
        (
            14,
            15.9,
            "आधा कप दूध डालें।",
            "pour",
            "milk",
            "आधा कप",
            16,
            18,
            "The tea turns a creamy tan.",
        ),
    ]
    utterances, events, frames = [], [], []
    for i, (a, b, text, action, name, amount, x, y, state) in enumerate(rows, 1):
        utterances.append(
            Utterance(
                source_id=source_id,
                id=f"u{i}",
                start=a,
                end=b,
                text=text,
                language="hi",
                provenance="illustration",
                facts=[
                    Fact(
                        action=action,
                        ingredient=name,
                        quantity=amount,
                        cue="जब तक रंग गहरा हो जाए" if action == "simmer" else None,
                        duration_text=None,
                        intent="current",
                    )
                ],
            )
        )
        pair = [Frame(source_id=source_id, id=f"f{t:03}", time=t, pts=t * 1000) for t in (x, y)]
        frames.extend(pair)
        events.append(
            VisualEvent(
                source_id=source_id,
                id=f"v{i}",
                start=x,
                end=y,
                frame_ids=[f.id for f in pair],
                action=action,
                ingredient=name,
                state=state,
                ambiguous=False,
            )
        )
    return Evidence(
        source_id=source_id,
        duration=20,
        frames=frames,
        utterances=utterances,
        events=events,
        metadata={"illustrative": True, "time_base": "1/1000"},
    )
