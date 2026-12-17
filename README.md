# Andaaz

**Turn a Hindi or Hinglish cooking video into a recipe you can check.** A cook might say “एक चम्मच चाय पत्ती डाली है” after the leaves are already in the pan. Andaaz lets you replay the words and the action separately. If the cook says “थोड़ा सा”, it asks how much.

**[Open Andaaz on AWS](https://main.d1ylxt9kkqzrh3.amplifyapp.com)** · [Try the public illustration](https://main.d1ylxt9kkqzrh3.amplifyapp.com/sample) · [Public repository](https://github.com/GauravSRC/andaaz) · [Checks](https://github.com/GauravSRC/andaaz/actions/workflows/check.yml) · [Linux packaging and speech test](https://github.com/GauravSRC/andaaz/actions/runs/50058585437)

![The hosted Andaaz library with the illustrated masala chai example](docs/screens/library.png)

## Why two replay controls matter

In the [dubbed chai test](docs/media.md), the voice said chai and the visual model suggested milk. Andaaz left **all four instructions unlinked**. Speech replay at 2.26 seconds and an independent action observation at 3.27 seconds let the reviewer inspect the conflict. A note saved in revision two leaves the original transcript, frames and model outputs intact.

This controlled 31.60-second upload completed on AWS in 155.41 seconds using CPU Whisper and three Gemini 3.5 Flash-Lite requests. [See the six measured stages and limitations](docs/evaluation.md). Uploads require an administrator-created pilot account. The public illustration is available without sign-in.

## Try it in PowerShell

Use [Python 3.12](https://www.python.org/downloads/), [Node 22.14.0](https://nodejs.org/download/release/v22.14.0/) with npm and [Git](https://git-scm.com/downloads). Run commands from the repository root. Skip cloning if the folder is already open.

```powershell
git clone https://github.com/GauravSRC/andaaz.git
Set-Location andaaz
python -m pip install uv==0.8.12
uv sync --locked
npm.cmd ci --prefix frontend
python scripts/doctor.py
python scripts/dev.py --mode demo
```

Open [localhost](http://127.0.0.1:5173/). **View sample** opens a read-only, silent 20-second illustration with a scripted Hindi transcript. Select the second step. The action starts at 0:07 and the narration at 0:09. **Upload video → Continue in demo → Use sample video** creates an editable copy. Save an answer, try cook mode, search, favorite, export Markdown or JSON, print or delete it. No account, FFmpeg, model weights or API key is needed for the demo.

Press **Ctrl+C** to stop both servers. The API listens on loopback port 8000. Keep ports 5173 and 8000 free when running the check script. Demo and local files are isolated under ignored `.andaaz/demo` and `.andaaz/local`. Each is a single shared workspace on this computer. Cloud mode uses individual Cognito accounts.

## Process a real recording locally

Install a current [FFmpeg and FFprobe build](https://ffmpeg.org/download.html) on PATH or place the executables under `.andaaz/bin/`. On Windows the tested [Gyan FFmpeg 9.1 Essentials ZIP](https://github.com/GyanD/codexffmpeg/releases/tag/9.1) contains both tools. Use a short, non-sensitive recording with permission from every participant. MP4 with H.264 and AAC is recommended. The server also accepts supported MOV and WebM files up to 1080p, 60 fps, 180 seconds and 100 MiB. Browser playback varies by codec.

```powershell
uv sync --locked --extra media
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
.venv\Scripts\python.exe -m backend.pipeline.weights
```

Verify the [model and free tier](https://aistudio.google.com/docs/pricing#gemini-4-hydrogen) on your [AI Studio project](https://aistudio.google.com/api-keys). Put the server-only key in `GEMINI_API_KEY` in the root `.env`. The repository defaults to `gemini-4-hydrogen`. To reproduce the hosted configuration select `GEMINI_MODEL=gemini-3.5-flash-lite` and check [that model’s tier](https://aistudio.google.com/docs/pricing#gemini-3.5-flash-lite). Set `GEMINI_FREE_TIER_VERIFIED=true` only after confirming eligibility. Review [Google's terms](https://aistudio.google.com/docs/terms) for your region and intended professional use. Gemini receives transcript text and selected frames. Free-tier data may be reviewed by people or used for product improvement.

```powershell
python scripts/doctor.py --probe-gemini
python scripts/dev.py --mode local
```

Whisper runs on the CPU with pinned multilingual small weights, about 486 MB. No OpenAI key is needed. The first real job can also prepare missing weights. Provider failures remain visible. The app never substitutes an example for a real recording.

## How it works

[The matcher](backend/pipeline/matcher.py) ranks candidate events by action, ingredient, semantic agreement and time. It rejects contradictions, weak matches and ambiguous ties. The compiler preserves quotes, visual cues and unresolved quantities. Replies become a new revision. The source recording and raw observations stay unchanged.

| Review the evidence | Cook from the saved revision |
| --- | --- |
| ![Desktop evidence timeline and clarification](docs/screens/sample.png) | ![Mobile cook mode with a checked ingredient](docs/screens/cook.png) |

[Architecture and failure handling](docs/architecture.md) · [Evaluation and measured timings](docs/evaluation.md) · [Recorded demo](docs/demo.md) · [Submission draft](docs/submission.md)

## Checks and AWS

```powershell
uv sync --locked --extra media
Push-Location frontend
npx.cmd playwright install chromium
Pop-Location
python scripts/check.py
python scripts/evaluate.py
```

Checks require FFmpeg and FFprobe. They run Ruff, pytest, Vitest, TypeScript, the Vite build, a secret scan and Chromium journeys with isolated storage. The local integration journey replaces the two model responses and exercises actual upload, decoding, sampling, review and persistence. CI also validates both infrastructure templates.

The [deployment guide](docs/deployment.md) covers temporary AWS login, costs, account checks, private key transfer, deployment, smoke checks and teardown. Classic Amplify serves the SPA. Cognito authenticates pilot users. API Gateway and Lambda issue private S3 upload grants. Step Functions runs the ECR-packaged media worker. DynamoDB controls ownership, quotas and revision publication. SSM protects the provider key and CloudWatch collects runtime logs. AWS usage may consume credits or incur charges. The Sydney pilot currently permits two new jobs per UTC day across all users, including failed and abandoned uploads.

**Limitations.** The test data cannot establish real recipe accuracy. A noisy or partial recording can lead to missed steps or wrong matches. Timers require explicit supported phrases. Visual gestures never produce estimated grams. The [controlled test](docs/evaluation.md) used licensed, slowed footage with added synthetic Hindi speech. Naturally narrated accuracy and field performance remain unmeasured. Export before the 30-day retention period ends.

## Credits

OpenAI Codex and its coding agents assisted with implementation, design, testing and documentation. OpenAI image generation produced the chai cover. The MP4 is an original programmatic animation with fixture observations. Screenshots show the hosted illustration. The repository excludes recordings, credentials and model weights. [Arian Zwegers’ chai footage and Kokoro voice credits](docs/media.md) cover the separate demonstration. Codex assisted with deployment and the screencast, which uses synthetic Hindi and English voices.

[MIT](LICENSE) applies to original code and documentation. Third-party media, weights, libraries and fonts retain their respective licenses.

Prior work includes [ReelChef](https://github.com/rishika1099/Reel-Chef-Video-To-Recipie-Extractor), [video-recipe-extractor-skill](https://github.com/cloudwallker/video-recipe-extractor-skill) and [CHEF](https://ricelab.github.io/papers/liu2026chef/). Andaaz focuses on inspectable narration offsets and cook clarification.

[faster-whisper](https://github.com/SYSTRAN/faster-whisper) and the [pinned converted weights](https://huggingface.co/Systran/faster-whisper-small/tree/536b0662742c02347bc0e980a01041f333bce120) use MIT licensing. [FFmpeg licensing](https://ffmpeg.org/legal.html) depends on build options. No binaries or weights are committed. Newsreader, DM Sans and Noto Sans Devanagari use the SIL Open Font License. Lucide uses ISC. The production frontend publishes dependency notices in `/licenses.txt`.
