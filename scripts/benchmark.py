"""Exercise synthetic media in a scratch directory. Never print transcripts."""

import json
import os
import sys
import time
import traceback
from pathlib import Path


def benchmark(folder):
    from backend.pipeline import run_stage

    context = {"job_id": "benchmark", "language": "hi", "mime": "video/mp4"}
    for stage in ("validate", "transcribe", "frames"):
        start = time.perf_counter()
        try:
            result = run_stage(stage, folder, context)
        except Exception as exc:
            if os.getenv("SYNTHETIC_CI") == "1" and exc.__context__:
                traceback.print_exception(exc.__context__)
            raise
        print(f"{stage} {time.perf_counter() - start:.2f}s")
        if stage == "validate":
            print(f"Input duration {result['duration']:.2f}s")
        if stage == "transcribe":
            print(len(result["utterances"]), "segments")
            if "--chai-offset" in sys.argv:
                # For the explicitly dubbed fixture only. Never passed into ASR.
                targets = [(2.5, "गिलास"), (9, "बर्तन"), (18, "डाल"), (25, "गिलास")]
                if len(result["utterances"]) != len(targets):
                    raise ValueError("Unexpected Hindi phrase count")
                for row, (expected, token) in zip(result["utterances"], targets, strict=True):
                    print(
                        f"Anchor {expected}s, observed {row['start']:.2f}s, word present: {token in row['text']}"
                    )
                    if token not in row["text"] or abs(row["start"] - expected) > 1:
                        raise ValueError(f"Review content and timing at {expected}s")
        if stage == "frames":
            print(len(result["frames"]), "frames")
        (folder / f"{stage}.json").write_text(json.dumps(result), encoding="utf-8")


if __name__ == "__main__":
    if (Path(__file__).parent / "bootstrap.py").exists():
        import bootstrap  # noqa: F401
    benchmark(Path(sys.argv[1]))
