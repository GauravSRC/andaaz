# Evaluating alignment

**Real Hindi/Hinglish accuracy, timing, cue recovery, unsupported claims and end-to-end latency are not measured.** No consented pilot recordings, human annotations or live model entitlement were available. Software tests and synthesized speech cannot establish recipe quality.

## Release checks

On Windows, the release suite passed 50 Python tests, two Vitest tests and five Chromium journeys. The final local run used FFmpeg and FFprobe 9.1. The separate Windows speech timing below used an earlier FFmpeg binary. Moto simulated AWS service contracts. Browser login used intercepted Cognito responses. The private local journey uploaded real bytes and decoded both tracks, with speech and visual responses replaced at the model boundaries. The key-free demo also ran in a separate environment without media dependencies.

An earlier browser run recorded console errors without enough detail to identify their source. The check now captures sanitized messages and the local journey passed five successive repetitions. A separate mobile focus race was fixed and the keyboard journey passed five successive repetitions. A Mangum event-loop deprecation warning remains on Python 3.12. CI and these tests provide no evidence of live AWS authorization or model quality.

## Mechanical checks

| Input | Where | Input seconds | Validation | CPU int8 Whisper small | Segments | Frame selection |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Synthetic English speech decoded with Hindi settings | Windows, local dependencies | 12.53 | 0.98 s | 49.03 s | 4 | 16 in 0.94 s |
| eSpeak NG Hindi over a test pattern | [Linux image run](https://github.com/GauravSRC/andaaz/actions/runs/50058585437), 2 CPUs, 4 GiB, network disabled | 16.93 | 0.20 s | 19.74 s | 5 | 16 in 0.09 s |

Each row is one observation, including first-use model initialization. Differences in content, CPU and load make these unsuitable as a speed comparison. The Linux workflow builds the API archive and container before timing. Rerun it with `gh workflow run package.yml --ref main`. Neither run exercised Gemini, Lambda or the full 180-second limit. Begin with short clips and inspect Lambda duration and memory on the target account.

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

5. Use the same ground-truth intervals and expected cues for equivalent facts across variants, accounting for reordered step IDs. For a wrong visual match set `correct_link` false. Leave it null on abstention. Mark quantities only when a quantity is asserted. Mark a missing expected cue false. Repeat `python scripts/evaluate.py` for aggregated counts by split. The tool rejects duplicate source hashes across folders, baseline drift and mismatched paired budgets. Delete private review copies when consent or retention ends. They are separate from the app's recipe deletion.

## Comparisons and denominators

- Compare `paired_adaptive` and `uniform` on the paired subset only. They share the source, raw transcript, speech tuples, matcher and total selected frame count. Uniform selection distributes its whole budget across the same deduplicated candidate pool. The visual model can vary between requests.
- Compare `adaptive` and `nearest` using the same speech and visual observations. Nearest picks the closest eligible midpoint. `transcript` uses less information and removes all frames and events before recompilation.
- Precision is correct links over assessed links. Coverage is linked steps over generated steps, with raw abstentions reported separately. These metrics cannot measure instructions entirely omitted by ASR. Audit omissions separately.
- Timing error is the mean distance in seconds from a predicted event midpoint to the nearest boundary of the annotated interval, zero inside the interval. Only linked steps with an annotated interval count.
- Cue recovery counts correctly recovered visual cues over assessed expected cues. Unsupported quantity and instruction rates divide unsupported assertions by their respective reviewed totals.
- Primary processing latency runs from worker start to recipe compilation. It excludes upload and queue time. Recompiling cached baselines has no comparable end-to-end latency. Missing denominators are reported as `not measured`. No quality percentage is inferred from matcher weights.
