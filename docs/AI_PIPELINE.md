# Hybrid inference plan

~~~mermaid
flowchart TD
 A[Push to talk] --> B[PyAV mono 16 kHz]
 B --> C[Silero speech and quality gate]
 C --> D[Local ECAPA]
 D -->|Enrollment only| E[Encrypted aggregate]
 D -->|Reject or uncertain| F[Stop locally]
 D -->|Verified command| G[Smallest AI Pulse transcription]
 G --> H[Strands via OpenRouter chat]
 H --> I[Typed request]
 I --> J[Cedar then business validation]
 J --> K[Draft or confirmation preview]
 K --> L[Explicit UI approval and reauthorization]
 L --> M[Transaction and result]
~~~

## Provider boundaries

| Port | Adapter and output |
|---|---|
| SpeakerVerificationProvider | SpeechBrain on CPU, profile and speech → local decision and score |
| SpeechToTextProvider | Verified command audio only → Smallest AI Pulse over WSS with signed 16-bit little-endian PCM at 16 kHz mono → transcript |
| AgentModelProvider | Strands OpenAIModel with backend key and OpenRouter /api/v1 base URL → POST /api/v1/chat/completions with configured tool-capable model |
| TextToSpeechProvider | Optional sanitized result → POST /api/v1/audio/speech → playback bytes |

Use settings for all endpoints, models, deadlines and thread counts. Validate HTTPS provider destinations. Disable optional TTS by default. Confirm provider retention terms and obtain consent before transmitting accepted command audio or transcript. Avoid unnecessary tool context. Keep enrollment and local tests isolated from cloud clients.

## Enrollment and recognition

Limit bytes before buffering and decoded length during PyAV processing. Reject unsupported, silent, short, clipped or insufficiently voiced recordings. Collect at least three distinct prompted samples. Normalize each embedding, average consistent samples and normalize again. Encrypt with authenticated encryption and bind employee, shop and model revision as associated data. Record key version and replace atomically. Clear transient buffers after processing. Compare cosine similarity only to current employee. Missing or incompatible profile, unset thresholds or unavailable model disables voice.

Plan a calibration script using separate enrollment, tuning and held-out utterances from consenting speakers. Compare genuine and unrelated trials across languages, microphones and shop noise. Report score distributions, sample counts, false accepts, false rejects and repeat rate by threshold. Select two operating thresholds on tuning data and freeze before evaluation. No security guarantee. Replay and synthetic speech may pass. Noise, short speech and overlap can distort scores or leak nearby voices. No liveness, separation or replay detection.

## Safe orchestration

Display IDLE → RECORDING → PROCESSING → VERIFYING → TRANSCRIBING → INTERPRETING → AUTHORIZING → AWAITING_CONFIRMATION → COMPLETED with REJECTED and ERROR exits. Drive progress from actual worker events. Show verification outcome, accepted transcript, requested operation and decision separately. On failure preserve the current draft and offer retry or manual entry.

Validate strict Pydantic tool shapes before dispatch. Authorize before scoped product lookup, then enforce business constraints. Match normalized Tamil, Tanglish and English aliases exactly first. Use RapidFuzz suggestions for uncertain terms and ask for clarification on close candidates. Resolve corrections against current draft version. Never let model text imply a completed transaction.

Use one overall deadline and bounded tool count. Disable stacked SDK retries. Retry transient connection failures, 429 respecting Retry-After and selected 5xx only within budget, with jitter. Never replay an executed tool or restart a partially applied turn. Drop late results. Track attempt cost even if no business action occurred.

## Benchmark protocol

Record the tested Smallest AI model, language, date, pricing and supported parameters. Use identical consented, locally verified command clips for each eligible model. Target at least 10 command patterns × 3 languages × 3 speakers, with quiet and noisy repeats. Include numbers, similar products, corrections and denied exports. Keep enrollment audio excluded. Separate calibration speakers or sessions from evaluation.

Freeze agent model, prompt, aliases and reference item/quantity pairs. Report per language item precision/recall, exact quantity accuracy over reference lines counting missing as wrong, exact basket rate and failures. Compare human transcription labels separately to isolate reasoning errors. Measure cold and warm p50/p95 local verification, STT, agent, Cedar and record-stop to visible draft latency, peak RSS, requests, retries and billed cost per attempt and successful order. Record unavailable usage as unknown. Choose by exact basket accuracy across all languages, then latency and cost. No measurements yet.

## M5 setup

Run from backend after configuring JWT_SECRET and applying `uv run alembic upgrade head`. Use a single server worker. Create a separate random 32-byte VOICE_ENCRYPTION_KEY once, for example with `uv run python -c 'import base64,secrets; print(base64.b64encode(secrets.token_bytes(32)).decode())'` in a private terminal. Store this standard base64 string outside the database in private server configuration. Keep it stable. Use a fresh MODEL_DIR and change VOICE_KEY_VERSION when replacing keys or switching model artifacts. Replace old profiles after rotation.

1. Prepare the pinned ECAPA cache once with `uv run --env-file .env python -m scripts.audio speaker /private/sample.wav --repeat 1`. This downloads weights only. Use a clear local voice sample. Silero ships with the installed dependency. The server and calibration script load offline.
2. Gather five or more separate recordings per consenting speaker outside the repo. Include multiple sessions, shop noise, devices, and English, Tamil and Tanglish. Run `uv run python -m scripts.calibrate --speaker /private/a/*.wav --speaker /private/b/*.wav` with one group per person. Use ordered filenames. The first three clips form each profile, the fourth sets trial cutoffs and the rest measure genuine and unrelated decisions. Duplicate clips are rejected. The default heuristic splits the tuning gap into thirds. Overlap requires further evaluation. Use `--reject LOW --accept HIGH` to evaluate fixed cutoffs on new data. Review repeat rates separately from false accept and false reject rates. Set VOICE_REJECT_THRESHOLD and VOICE_ACCEPT_THRESHOLD only after evaluation. The server has no default cutoffs.
3. For a reproducible offline regression, place a [Free Spoken Digit Dataset](https://github.com/Jakobovski/free-spoken-digit-dataset) repository ZIP at models/probes/fsdd/samples.zip. Run `uv run python -m scripts.calibration_samples` to join digits 0 through 9 per recording index, then `uv run python -m scripts.calibrate --speaker models/probes/fsdd/jackson*.wav --speaker models/probes/fsdd/nicolas*.wav`. Use these only for local testing. Never upload public fixtures.
4. Restart the backend. On localhost or HTTPS, sign in and choose **Voice profile** before starting a shift. Consent to the voice profile, then read the three prompted sentences naturally. Stop each recording and play it back. Choose **Use recording** to run the local quality check and advance, or **Re-record** to try the same sentence again. Aim for 10–20 seconds of speech across the three recordings. Enter your password and confirm once all three checks pass. Test a new phrase locally. Replace or delete using a fresh password check. Start a shift and open **Voice** to access transcription.
5. Configure SMALLEST_API_KEY, SMALLEST_MODEL and SMALLEST_LANGUAGE server-side and confirm provider retention and participant consent first. Record a new command and explicitly choose **Verify and send to Smallest AI**. Only after local verification and Cedar approval does the backend send normalized command audio as raw PCM. The server opens SMALLEST_STT_URL after verification, sends 4096-byte chunks and [closes the stream](https://docs.smallest.ai/changelog/pulse-stt/2026/4/21) to flush the remaining speech. Only final segments through is_last are used. An interrupted stream fails without resending the audio. M5 ends at the transcript. Use Counter for billing.

Matching the exact normalized audio of a current enrollment clip blocks accidental reuse. This cannot detect replay, synthetic voices, overlapping speakers or re-encoded enrollment samples. Noise and short phrases can lead to repeats or wrong decisions. No liveness or speaker separation. Voice always requires login. Temporary buffers are released without guaranteed secure memory erasure.

## M6 agent verification

In backend, synchronize with `uv sync --locked`. Run `uv run pytest tests/test_agent.py -q` for the local checks. The mock HTTP transport feeds streamed model tool calls to the real OpenAI client and Strands SDK. The voice route test uses a synthetic speaker encoder and simulated Smallest AI WebSocket responses. The tests use temporary SQLite and real Cedar policies.

For the live text gate, configure OPENROUTER_API_KEY and a tool-capable AGENT_MODEL in private backend/.env. Set OPENROUTER_BASE_URL and CHAT_PATH if needed. The default combined URL is https://openrouter.ai/api/v1/chat/completions. Use `M6_LIVE=1 uv run pytest -q tests/test_agent.py::test_live_proposal`. This sends one synthetic Tanglish order with tool descriptions and may incur provider charges. It uses a test principal and synthetic verification context, requires all three quantities and ₹74 on the seeded catalog, and leaves production data untouched. It does not validate speech recognition.

Each verified command starts a fresh agent. The model receives the transcript and tool schemas. It can stage multiple edits in one response, or ask for one scoped read or export decision. The backend resolves “last” from session state. It never sends the previous conversation, catalog, authenticated identity, voice profile or tool results back to the model. Multi-round forecasting is outside this turn format. MAX_TOOL_CALLS defaults to 5. AGENT_TIMEOUT_SECONDS defaults to 15 across chat attempts. MAX_INFERENCE_RETRIES bounds OpenAI client retries, with Strands model retries disabled. Log elapsed time and provider token counts when available. Billing cost requires provider evidence.

### Multi-product acceptance

The live M6 check passed with AGENT_MODEL=scaledown/toolcall:free. For a basket, the agent can call add_order once with an items list of product and quantity pairs. The backend validates each pair and counts every line toward MAX_TOOL_CALLS. It also supports separate add_item calls. The live assertion requires two teas, one coffee, three vadai, a ₹74 draft, no tender and unchanged stock. A passing text example does not establish multilingual speech accuracy.

## Guided enrollment

The browser selects three distinct prompts from the language-specific pool in frontend/src/enrollmentSentences.ts and keeps them fixed until enrollment closes. The backend checks decoded audio and Silero speech duration for every recording. Each clip needs at least 1.25 seconds of detected speech. Allow two seconds of startup and stopping time before testing whether the clip is mostly silence. The final upload repeats these checks, computes one normalized embedding per recording, averages them and normalizes the result before storing one encrypted profile. Raw audio is held only for capture, playback and processing. The check measures speech quality and duration. It does not transcribe the sentence or check its wording. Later verification remains text-independent.

Owner password login can warm one decoded reference in server memory. Reuse requires a matching authenticated session, shop, employee, profile ID, model and encryption key. Eligibility and the current profile are still checked against SQLite. Logout, profile changes and a new login invalidate the old reference. Commands still use the existing speaker similarity cutoffs.

## Optional pyannoteAI command separation

Set PYANNOTE_API_KEY in the backend environment. For Docker demo use backend/.env.demo and rebuild the demo. The browser discloses the extra provider and attaches X-Diarization-Consent to a command submission. Capture audio only with everyone’s consent. Enrollment and local voice tests stay local.

Local speaker verification and Cedar first screen the authenticated command. pyannoteAI receives the verified WAV through its temporary media upload, then returns anonymous diarization turns. Kural removes overlapping turns and compares each speaker’s remaining audio locally against the signed-in employee’s embedding. Only a single confident match goes to Smallest AI transcription. If diarization is unavailable, the prior local verification path can continue. A completed diarization without a unique match asks for a fresh recording. The cloud API does not receive enrollment clips or profile embeddings.

Uploaded command files use pyannoteAI’s temporary storage and its [retention policy](https://www.pyannote.ai/data-security). Voice creates or updates a draft. Review and confirm the bill to record payment and deduct recipe stock atomically.
