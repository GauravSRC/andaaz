"""Disposable local service for browser tests. This module is excluded from both Lambda packages."""

import json
import os
from types import SimpleNamespace

from backend.api import app
from backend.pipeline import gemini, media

if app.state.store.mode != "local" or not os.environ.get("ANDAAZ_DATA_DIR"):
    raise RuntimeError("An isolated local test server is required")


class SyntheticSpeech:
    def transcribe(self, pcm, **kwargs):
        assert pcm.dtype == "float32" and 319000 < len(pcm) < 321000
        return [SimpleNamespace(text="थोड़ा सा अदरक डालें।", start=0.1, end=1.8, words=[])], None


def observe(key, model, contents, schema, tokens):
    if schema == gemini.Speech:
        return json.dumps(
            {
                "rows": [
                    {
                        "utterance_id": "u1",
                        "facts": [
                            {
                                "action": "add",
                                "ingredient": "ginger",
                                "quantity": "थोड़ा सा",
                                "cue": None,
                                "duration_text": None,
                                "intent": "current",
                            }
                        ],
                    }
                ]
            }
        ), "offline"
    event = {
        "action": "add",
        "ingredient": "ginger",
        "state": "Ginger spreads.",
        "ambiguous": False,
        "frame_ids": [contents[3].split()[0]],
    }
    other = dict(event, ingredient="milk", frame_ids=[contents[5].split()[0]])
    return json.dumps(
        {"events": [event, other] if contents[1].startswith("f000 ") else []}
    ), "offline"


os.environ.update(GEMINI_API_KEY="stub", GEMINI_FREE_TIER_VERIFIED="true", MAX_FRAMES="8")
media.model = SyntheticSpeech
gemini.generate = observe
