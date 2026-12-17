# Andaaz · Winter Hacks

[Live app](https://main.d1ylxt9kkqzrh3.amplifyapp.com) · [Public illustration](https://main.d1ylxt9kkqzrh3.amplifyapp.com/sample)

**Problem.** A winter chai recipe often lives in a family video. Hindi and Hinglish cooks say “थोड़ा सा” or describe an ingredient after it is already in the pan. A transcript alone can leave the next cook guessing about the amount, action or final appearance.

**Solution.** Andaaz turns a short narrated demonstration into a recipe draft. It keeps the speaker’s original words and offers separate replay controls for narration and visible action. It asks the cook to clarify gaps, preserves their answer as a revision and gives the next cook a checklist and source clips.

**Engineering contribution.** An adaptive sampler combines time coverage, changed frames and ambiguous phrases. CPU Whisper transcribes speech. Gemini extracts speech facts and visual observations independently. A Python matcher checks action compatibility, ingredient agreement, contradictions and timing. It can reject a tie or leave a step unverified. This makes the basis of a proposed link inspectable.

**AWS implementation and status.** The SAM templates connect classic Amplify Hosting, Cognito, API Gateway, Lambda, private S3, DynamoDB and Step Functions Standard. ECR packages media processing, SSM stores the provider key and CloudWatch collects operational logs. The deployed Sydney workflow processed a 31.60-second demonstration in 155.41 seconds with 16 frames and three SSM-backed Gemini 3.5 Flash-Lite calls. A second account received 404 on all eight private resource checks.

**What we learned.** The [licensed clip](media.md) shows a tea pour. Vision suggested milk while the added Hindi voice said chai. All four steps remained unlinked. The reviewer could replay the disagreement and save a note without inventing a measurement. This was a controlled demonstration, with no claim of cook confirmation.

**Limitations.** The app accepts up to three minutes and 100 MiB per recording. It cannot determine exact quantities from an uncalibrated gesture. Noise, missing actions and occlusion can defeat alignment. The public example is an illustration. No held-out accuracy or user-study findings are claimed.

**AI assistance.** OpenAI Codex and its coding agents assisted with design, implementation, tests and documentation. OpenAI image generation created the sample cover. The application uses faster-whisper and the Google GenAI SDK. Codex assisted with the release and video. The screencast uses synthetic Kokoro voices. “Making chai in Kumbakonam” by [Arian Zwegers](https://commons.wikimedia.org/wiki/File:Making_chai_in_Kumbakonam.ogv), [CC BY 2.0](https://creativecommons.org/licenses/by/2.0/), was cropped, slowed and dubbed.

[Public repository](https://github.com/GauravSRC/andaaz) · [Evaluation protocol](evaluation.md) · [Architecture](architecture.md)
