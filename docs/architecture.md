# How a step gets its evidence

A cook can say “थोड़ा सा” before the ginger appears or describe the tea leaves after adding them. Andaaz preserves both clocks. An instruction can survive as an unverified draft when its source action is unclear.

## Processing

```mermaid
flowchart LR
    Source[Sealed recording] --> Validate[FFprobe and full decode]
    Validate --> ASR[FFmpeg audio and CPU Whisper]
    ASR --> Speech[Gemini speech facts]
    Validate --> Candidates[PTS and motion candidates]
    ASR -->|phrase times only| Candidates
    Candidates --> Vision[Gemini frame observations]
    Speech --> Match[Python matcher]
    Vision --> Match
    Match --> Draft[Version 1 and questions]
    Draft -->|owner confirmation| Revision[New revision]
```

1. Validate the file signature, stream layout, codec, dimensions, duration, size and frame rate. FFmpeg reads local files only. The worker computes SHA-256 over the sealed bytes. FFmpeg produces mono 16 kHz float audio, padding a late audio track. Whisper small runs with CPU int8, VAD and word timestamps. Raw segments and words live separately from extracted facts.
2. PyAV decodes presentation timestamps in the stream timebase relative to the container start. At roughly 450 ms intervals OpenCV computes a small image difference and rejects duplicates. Half the default 16-frame budget covers the clip. Motion, distance from selected frames and proximity to phrases such as “इतना” compete for the rest. Motion alone proves nothing.
3. The speech request uses only utterance IDs and text. The visual model receives groups of up to eight ordered frames and IDs without a transcript. These prompts and schemas live in [gemini.py](../backend/pipeline/gemini.py). The adapter checks exact excerpts, ID membership and contiguous frame spans. A request can be repaired or retried once within a shared job budget. A 429 is reported directly.
4. [matcher.py](../backend/pipeline/matcher.py) considers clear events within 12 seconds between midpoints. Exact action contributes 0.40, a compatible action 0.24, ingredient agreement 0.32, semantic agreement 0.10, cue overlap 0.07 and temporal proximity up to 0.18. Contradictions subtract 1. The default acceptance threshold is 0.62 with a 0.055 ambiguity margin. These are heuristics. No calibrated probability is implied. Repeated additions require distinct observations. A supporting event can still explain several different claims.
5. The compiler omits non-current facts and asks the cook about unresolved amounts and unmatched actions. Instructions use a restricted English action vocabulary. Original words remain visible. Timing comes from speech or observed frames as labelled. Timers come only from explicit supported duration phrases. This MVP keeps cook-entered amounts as text and does not infer timers from free-form corrections.

## Runtime boundaries

```mermaid
flowchart TD
    Browser[React on Amplify Hosting] <-->|code and PKCE| Auth[Cognito]
    Browser -->|ID token| API[HTTP API and FastAPI Lambda]
    Browser -->|restricted POST| Temp[Private S3 temporary upload]
    API -->|conditional copy| Data[Private S3 sources and evidence]
    Temp --> Data
    API <--> Jobs[DynamoDB jobs, quotas and versions]
    API -->|IDs only| Flow[Step Functions Standard]
    Flow --> Worker[Media Lambda from ECR]
    Worker <--> Jobs
    Worker <--> Data
    Worker --> SSM[SSM SecureString]
    Worker -->|speech text or frames| Gemini[Gemini API]
    API --> Logs[CloudWatch]
    Worker --> Logs
```

- Cognito ID tokens require a valid signature, issuer, audience, expiration and token type. Every private lookup checks the subject. A successful media request issues a ten-minute bearer link. Keep the URL private. The public sample has no private storage path.
- Job creation and both daily counters share a transaction. A five-minute POST binds a random key, MIME type and exact size. Finalization checks object metadata and uses the checked ETag for a conditional copy into a unique application-sealed key. Only a successful compare-and-swap can publish that key. The bucket is private. Application sealing is distinct from S3 Object Lock.
- Duplicate finalizations reuse the same Standard execution name and input. A status request can recover a queued job if startup was interrupted. State transitions publish a stage only after its artifacts are written. Redelivery skips completed stages. Step Functions retries transient invocation failures and calls a failure stage. Status polling also checks for failed executions. External calls may still occur more than once.
- The source, raw ASR, selected JPEGs, stage manifests and detailed JSON revisions live in S3. DynamoDB stores the owner index, job metadata, revision pointer, processing state and quotas. A human answer creates an independent object and conditionally advances the pointer. A stale edit gets HTTP 409.
- Cancellation marks the record before stopping the workflow. A running provider request can finish. Workers recheck status before publication. Deletion fences writes, erases the prefix and leaves a short-lived tombstone. Remaining temporary uploads expire after a day. Job retention is 30 days. Cloud lifecycle and TTL deletion are asynchronous.
- Local and demo modes use distinct SQLite databases and local files under ignored `.andaaz/`. A single local worker resumes unfinished stages on startup and expired jobs are purged at startup. These modes share one loopback workspace per mode with everyone using that computer. Only demo accepts the fixed animation and at no point can a failed real upload become the sample.

## Evidence and replay

Whisper runs on the stripped audio track with presentation offsets preserved. When word text reconstructs the segment exactly, a pause of 1.2 seconds or longer separates replay intervals. The raw segment and word timings stay intact. Gemini receives either transcript text or batches of up to eight time-labelled images. Each frame includes its source timestamp and gap from the previous sample. A multi-frame event that crosses a gap over two seconds is marked ambiguous. A single sampled frame gives a seek point, without establishing the duration of an action.

The provider schema preserves fields, types and enumerations. Pydantic applies length and count bounds locally because nested bounds exhausted the provider’s grammar limit. Quotes, quantities, durations and extracted clauses must occur in the source. A mixed instruction requires enough information to isolate the current clause. A negative completion condition can belong to a current action. Review and cook mode keep that condition separate from observed appearance.

The matcher normalizes a short list of equivalent labels such as chai and tea, retains their original text and penalizes ingredient conflict. Its score is a ranking. Rejected observations remain available to compare manually when the visual extraction itself is clear. A replay never promotes an unlinked observation to a match. Real upload corrections are labelled reviewer-provided.

API Gateway handles preflight for the single configured origin. Only GET, POST, PUT and DELETE route to FastAPI. A successful workflow task returns the job and attempt identifiers for the next task. On failure the Catch path keeps those identifiers and invokes the failure recorder.
