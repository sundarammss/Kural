# Cloud speaker identification

```mermaid
flowchart LR
  A[Authenticated order] --> B[Decode and check consent]
  B --> C[pyannoteAI identify]
  C -->|No unique match or outage| D[Stop before STT]
  C -->|Only matching speech| E[Cedar Transcribe]
  E --> F[Amazon Transcribe Streaming or Deepgram]
  F --> G[Strands and OpenRouter]
  G --> H[Cedar and draft]
  H --> I[Review and confirm]
```

## Provider boundaries

Kural sends only the signed-in employee's cloud voiceprint and normalized audio to pyannoteAI for comparison. Rejected commands have already reached pyannoteAI. They never reach STT or the agent. No local identity comparison or fallback runs. Retain manual checkout on failure.

## Safe orchestration

Display IDLE → RECORDING → PROCESSING → VERIFYING → TRANSCRIBING → INTERPRETING → AUTHORIZING → AWAITING_CONFIRMATION → COMPLETED with REJECTED and ERROR exits. Drive progress from actual worker events. Show verification outcome, accepted transcript, requested operation and decision separately. On failure preserve the current draft and offer retry or manual entry.

Validate strict Pydantic tool shapes before dispatch. Authorize before scoped product lookup, then enforce business constraints. Match normalized Tamil, Tanglish and English aliases exactly first. Use RapidFuzz suggestions for uncertain terms and ask for clarification on close candidates. Resolve corrections against current draft version. Never let model text imply a completed transaction.

Use one overall deadline and bounded tool count. Disable stacked SDK retries. Retry transient connection failures, 429 respecting Retry-After and selected 5xx only within budget, with jitter. Never replay an executed tool or restart a partially applied turn. Drop late results. Track attempt cost even if no business action occurred.

## Benchmark protocol

Record the tested STT provider and model, language, date, pricing and supported parameters. Use identical consented, pyannoteAI-verified command clips for each eligible model. Target at least 10 command patterns × 3 languages × 3 speakers, with quiet and noisy repeats. Include numbers, similar products, corrections and denied exports. Keep enrollment audio excluded. Separate calibration speakers or sessions from evaluation.

Freeze agent model, prompt, aliases and reference item/quantity pairs. Report per language item precision/recall, exact quantity accuracy over reference lines counting missing as wrong, exact basket rate and failures. Compare human transcription labels separately to isolate reasoning errors. Measure cold and warm p50/p95 local verification, STT, agent, Cedar and record-stop to visible draft latency, peak RSS, requests, retries and billed cost per attempt and successful order. Record unavailable usage as unknown. Choose by exact basket accuracy across all languages, then latency and cost. No measurements yet.

## M5 setup

Run from backend after configuring JWT_SECRET and applying `uv run alembic upgrade head`. Use a single server worker. Create a separate random 32-byte VOICE_ENCRYPTION_KEY once, for example with `uv run python -c 'import base64,secrets; print(base64.b64encode(secrets.token_bytes(32)).decode())'` in a private terminal. Store this standard base64 string outside the database in private server configuration. Keep it stable. Use a fresh MODEL_DIR and change VOICE_KEY_VERSION when replacing keys or switching model artifacts. Replace old profiles after rotation.

1. Set PYANNOTE_API_KEY, PYANNOTE_TIMEOUT_SECONDS (default 15) and PYANNOTE_MATCH_THRESHOLD (default 70 on a 0–100 scale). This trial threshold needs evaluation with genuine and unrelated speakers in the target conditions. Previous local thresholds have no effect.
2. Restart the backend and open Voice. Replace any previous local enrollment. With consent, record three different sentences in a quiet space with one speaker. Local Silero checks speech quality. After password confirmation Kural sends the combined speech (maximum 30 seconds) to /v1/voiceprint. The previous encrypted profile is replaced only after success.
3. Choose Test voice. Kural sends the new recording and encrypted-at-rest profile's voiceprint to /v1/identify. One matching speaker must meet the cutoff. Overlap is excluded and at least one second of matching speech is required. No liveness or synthetic voice detection is provided.
4. Configure DEEPGRAM_API_KEY for STT and OPENROUTER_API_KEY and AGENT_MODEL for orders. Obtain consent from everyone in range. Review [provider handling](https://www.pyannote.ai/data-security) before use. Kural keeps no raw files locally. Cloud media and job results can be retained temporarily.

## M6 agent verification

In backend, synchronize with `uv sync --locked`. Run `uv run pytest tests/test_agent.py -q` for the local checks. The mock HTTP transport feeds streamed model tool calls to the real OpenAI client and Strands SDK. The voice route test uses a synthetic speaker encoder and simulated Deepgram WebSocket responses. The tests use temporary SQLite and real Cedar policies.

For the live text gate, configure OPENROUTER_API_KEY and a tool-capable AGENT_MODEL in private backend/.env. Set OPENROUTER_BASE_URL and CHAT_PATH if needed. The default combined URL is https://openrouter.ai/api/v1/chat/completions. Use `M6_LIVE=1 uv run pytest -q tests/test_agent.py::test_live_proposal`. This sends one synthetic Tanglish order with tool descriptions and may incur provider charges. It uses a test principal and synthetic verification context, requires all three quantities and ₹74 on the seeded catalog, and leaves production data untouched. It does not validate speech recognition.

Each verified command starts a fresh agent. The model receives the transcript and tool schemas. It can stage multiple edits in one response, or ask for one scoped read or export decision. The backend resolves “last” from session state. It never sends the previous conversation, catalog, authenticated identity, voice profile or tool results back to the model. Multi-round forecasting is outside this turn format. MAX_TOOL_CALLS defaults to 5. AGENT_TIMEOUT_SECONDS defaults to 15 across chat attempts. MAX_INFERENCE_RETRIES bounds OpenAI client retries, with Strands model retries disabled. Log elapsed time and provider token counts when available. Billing cost requires provider evidence.

### Multi-product acceptance

The live M6 check passed with AGENT_MODEL=scaledown/toolcall:free. For a basket, the agent can call add_order once with an items list of product and quantity pairs. The backend validates each pair and counts every line toward MAX_TOOL_CALLS. It also supports separate add_item calls. The live assertion requires two teas, one coffee, three vadai, a ₹74 draft, no tender and unchanged stock. A passing text example does not establish multilingual speech accuracy.

## Guided enrollment

The browser selects three distinct prompts and holds them fixed during enrollment. Kural encrypts the provider voiceprint and sample fingerprints with AES-GCM bound to the shop, employee, model and key version. Exact sample reuse is blocked.

Owner password login can warm one decoded reference in server memory. Reuse requires a matching authenticated session, shop, employee, profile ID, model and encryption key. Eligibility and the current profile are still checked against SQLite. Logout, profile changes and a new login invalidate the old reference. Commands still use the existing speaker similarity cutoffs.

## Speech providers

Select AWS or Deepgram separately for transcription and replies as described in README.md. Amazon Transcribe Streaming receives 16 kHz mono PCM and returns partial captions and final segments. Only completed streams with final text can trigger interpretation. Amazon Polly renders the same opt-in summary as MP3. Provider failures never switch the recipient of audio or text.

Deepgram Nova receives verified 16 kHz mono PCM. Interim results are display-only. After CloseStream, only finalized segments followed by Metadata go to the agent. Counter readback is opt-in. Deepgram Aura receives a server-rendered English summary of product names, quantities or amounts, excluding transcript and customer identifiers. MP3 playback is transient. No audio response can authorize or confirm a transaction.
