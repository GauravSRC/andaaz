# Andaaz · Winter Hacks

**Problem.** A winter chai recipe often lives in a family video. Hindi and Hinglish cooks say “थोड़ा सा” or describe an ingredient after it is already in the pan. A transcript alone can leave the next cook guessing about the amount, action or final appearance.

**Solution.** Andaaz turns a short narrated demonstration into a recipe draft. It keeps the speaker’s original words and offers separate replay controls for narration and visible action. It asks the cook to clarify gaps, preserves their answer as a revision and gives the next cook a checklist and source clips.

**Engineering contribution.** An adaptive sampler combines time coverage, changed frames and ambiguous phrases. CPU Whisper transcribes speech. Gemini extracts speech facts and visual observations independently. A Python matcher checks action compatibility, ingredient agreement, contradictions and timing. It can reject a tie or leave a step unverified. This makes the basis of a proposed link inspectable.

**AWS implementation and status.** The SAM templates connect classic Amplify Hosting, Cognito, API Gateway, Lambda, private S3, DynamoDB and Step Functions Standard. ECR packages media processing, SSM stores the provider key and CloudWatch collects operational logs. The local app, Linux image and offline AWS contracts have been tested. Live AWS deployment and real Gemini processing remain pending.

**Limitations.** The app accepts up to three minutes and 100 MiB per recording. It cannot determine exact quantities from an uncalibrated gesture. Noise, missing actions and occlusion can defeat alignment. The public example is an illustration. No held-out accuracy or user-study findings are claimed.

**AI assistance.** OpenAI Codex and its coding agents assisted with design, implementation, tests and documentation. OpenAI image generation created the sample cover. The application uses faster-whisper and the Google GenAI SDK.

[Public repository](https://github.com/GauravSRC/andaaz) · [Evaluation protocol](evaluation.md) · [Architecture](architecture.md)
