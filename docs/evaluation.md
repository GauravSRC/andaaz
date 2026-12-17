# Evaluating alignment

## Controlled AWS acceptance

On 17 December 2026 at 20:25:48 UTC, one [licensed chai excerpt with synthetic Hindi narration](media.md) completed the live workflow in Sydney. The input was 31.60 seconds, 6,833,990 bytes. This is one observation, with no percentile or accuracy estimate. No natural Hindi/Hinglish recording, field pilot, independent annotation or held-out test was available.

| Standard state | Start offset | Elapsed |
| --- | ---: | ---: |
| Validate | 0.02 s | 10.36 s |
| Transcribe | 10.38 s | 114.12 s |
| Frames | 124.50 s | 15.62 s |
| Speech | 140.12 s | 5.20 s |
| Vision | 145.32 s | 9.61 s |
| Match | 154.93 s | 0.45 s |

Step Functions reported **SUCCEEDED in 155.41 seconds**, excluding the browser upload. The recipe’s worker timing was 147.772 seconds. The six CloudWatch worker reports showed a peak of 1,381 MiB against 3,008 MiB configured. The worker used the tagged SSM SecureString for one speech and two vision requests to `gemini-3.5-flash-lite`, processing 16 selected frames. No inference fixture was injected. The earlier Hydrogen probe failed with timeout and availability errors.

### What the reviewer could check

- The draft had four steps, six questions and **zero accepted visual links**. Speech extraction named chai. Vision labelled the liquid milk, which the image alone cannot establish. The matcher rejected the conflict on all four steps. This demonstrates an abstention and a model error. It cannot establish whether all rejections were correct.
- The reviewer replayed speech at 2.26 seconds and an independent unlinked action at 3.27 seconds. Those are seek positions. Repeated pours prevent treating their difference as a ground-truth lag. Whisper also misheard several words. A demonstration note left the amount unknown. Revision two survived reload with identical frames, utterances, observations and alignments. The source hash matched the sealed S3 copy.
- Two isolated browsers used hosted Cognito authorization code login with PKCE. The first received a grant and posted to private S3. Finalization launched the workflow. The second got HTTP 404 for job, recipe, media, revision, favorite, cancellation, finalization and deletion. An outdated owner edit got 409. Hosted sign-out passed. Expiry was checked by advancing the browser clock and triggering the visibility check.
- Mobile cooking, checklist, favorite search and Markdown export worked. The second daily grant tested the silent illustration as invalid input. It failed validation with zero model calls. Deleting it returned 204 and subsequent job and media lookups returned 404. Its quota record remained. A disposable second login was removed after verification.

## Offline and controlled checks

The Windows gate passed 59 Python tests, two Vitest tests and five Chromium journeys. Moto simulated AWS contracts. The local browser upload used real bytes with stubbed model replies. The suite checks mixed clauses, negative conditions, future actions, frame gaps, provider failures, malformed inputs, cancellation, stale writes and evidence integrity. Mangum still emits a Python 3.12 event-loop deprecation warning.

A network-disabled Linux Docker test with two CPUs and a 3,008 MiB limit took 4.60 seconds to validate the dubbed clip, 74.46 seconds to transcribe it, and 2.57 seconds to select 16 frames. For the deliberate starts at 2.50, 9.00, 18.00 and 25.00 seconds, it detected 2.26, 8.94, 17.96 and 25.00 seconds with the anchors गिलास, बर्तन, डाल and गिलास respectively. An earlier Windows repetition missed the nine-second check. Another recovered the word. These checks measure selected words and onset timing only.

A separate local Gemini development pass initially exceeded the provider grammar complexity limit. After simplifying the wire schema, extraction took one speech and two visual requests. Recompiling those cached results after adding chai/tea normalization produced one link. The later AWS extraction disagreed. Neither run is an independent evaluation set.

## Mechanical checks

| Input | Where | Input seconds | Validation | CPU int8 Whisper small | Segments | Frame selection |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Synthetic English speech decoded with Hindi settings | Windows, local dependencies | 12.53 | 0.98 s | 49.03 s | 4 | 16 in 0.94 s |
| eSpeak NG Hindi over a test pattern | [Linux image run](https://github.com/GauravSRC/andaaz/actions/runs/50058585437), 2 CPUs, 4 GiB, network disabled | 16.93 | 0.20 s | 19.74 s | 5 | 16 in 0.09 s |

Each row is one observation, including first-use model initialization. Differences in content, CPU and load make these unsuitable as a speed comparison. The Linux workflow builds the API archive and container before timing. Rerun it with `gh workflow run package.yml --ref main`. Neither run exercised Gemini, Lambda or the full 180-second limit. The controlled AWS timings above use different media.

## Private annotation workflow

1. Obtain consent for recording, provider processing and evaluation. Keep pilot data out of Git and public demonstrations unless separately authorized. Include examples of leading and lagging narration, repetitions, off-camera actions, silence and vague amounts. Assign cooks and recordings to development or held-out **before** tuning. Keep near-duplicates in one split. Freeze configuration before held-out review.
2. Run local mode and process a clip. Copy its job ID from the recipe path. Revision one is the immutable baseline even after a correction. A second visual extraction with `--uniform` sends additional images to Gemini and consumes the remaining call budget of that job. Without the flag, preparation reuses cached results offline.
3. From the repository root run the following, substituting the actual job ID and assigned split.

```powershell
python scripts/evaluate.py --prepare JOB_ID --split development --consent --uniform
python scripts/evaluate.py --prepare OTHER_JOB_ID --split held-out --consent --uniform
python scripts/evaluate.py
```

4. Inspect the recording first and record ground truth independently. Review each variant by step ID in `.andaaz/evaluation/<sha256>/annotation.json`. Use its sibling JSON for the exact transcript, frame IDs, event intervals, model versions, prompts, extraction cache flag and matcher settings. Record objective evidence of the action and object, including contradictory or missing footage. A valid frame ID by itself is insufficient. Leave unassessed fields null. A single step entry might look like this illustrative schema.

```json
{
  "step1": {
    "interval": [2.0, 4.0],
    "correct_link": true,
    "cue_expected": true,
    "cue_recovered": false,
    "supported_quantity": null,
    "supported_instruction": true
  }
}
```

5. Use the same ground-truth intervals and expected cues for equivalent facts across variants, accounting for reordered step IDs. For a wrong visual match set `correct_link` false. Leave it null on abstention. Mark quantities only when a quantity is asserted. Mark a missing expected cue false. Review the source stopping condition independently using `condition_expected` and `condition_recovered`. Repeat `python scripts/evaluate.py` for aggregated counts by split. The tool rejects duplicate source hashes across folders, baseline drift and mismatched paired budgets. Delete private review copies when consent or retention ends. They are separate from the app's recipe deletion.

## Comparisons and denominators

- Compare `paired_adaptive` and `uniform` on the paired subset only. They share the source, raw transcript, speech tuples, matcher and total selected frame count. Uniform selection distributes its whole budget across the same deduplicated candidate pool. The visual model can vary between requests.
- Compare `adaptive` and `nearest` using the same speech and visual observations. Nearest picks the closest eligible midpoint. `transcript` uses less information and removes all frames and events before recompilation.
- Precision is correct links over assessed links. Coverage is linked steps over generated steps, with raw abstentions reported separately. These metrics cannot measure instructions entirely omitted by ASR. Audit omissions separately.
- Timing error is the mean distance in seconds from a predicted event midpoint to the nearest boundary of the annotated interval, zero inside the interval. Only linked steps with an annotated interval count.
- Cue recovery counts correctly recovered visual cues over assessed expected cues. Spoken condition recovery counts correctly retained source conditions over assessed expected conditions. Unsupported quantity and instruction rates divide unsupported assertions by their respective reviewed totals.
- Primary processing latency runs from worker start to recipe compilation. It excludes upload and queue time. Recompiling cached baselines has no comparable end-to-end latency. Missing denominators are reported as `not measured`. No quality percentage is inferred from matcher weights.
