# M7 voice checkout · 2026-12-19

**Live acceptance remains open.** The local integration is implemented. The workspace has no /dev/snd microphone device, Smallest AI credential, profile encryption key or calibrated voice thresholds. No consented shop trial was run. Complete [voice setup](AI_PIPELINE.md#m5-setup) and [live walkthrough](DEMO.md) before marking M7 complete. M8 has not started.

- Counter now uses the shared recorder, verified command API and versioned current draft. The result shows the transcript, requested actions, policy outcome and lines for review. Manual checkout remains the only payment confirmation path.
- The backend test exercised real Strands, Cedar and temporary SQLite with a synthetic encoder and simulated provider responses. It checked corrections, stale and foreign drafts, rejection, denied export audit, a ₹74 invoice, repeated confirmation, one successful sale audit, five exact deductions, owner totals and a ₹12 manual sale with transcription disabled.
- Chromium used a synthetic microphone and isolated speech and agent doubles with actual HTTP endpoints, profile storage, authorization, billing and invoice rendering. Verified enrollment, ₹74 receipt, speaker rejection, export denial, provider outage and manual fallback. This does not establish biometric performance or live multilingual accuracy.
- Backend passed 155 tests with four warnings and the opt-in M6 live test skipped. Ruff, mypy and lock checks passed. TypeScript, Vite, ESLint, 3 Vitest tests and all 5 Chromium tests passed. No dependency changes.

# M6 agent accepted · 2026-12-19

The real OpenRouter model scaledown/toolcall:free passed the synthetic Tanglish order twice after adding a typed multi-product tool. The Strands and Cedar path produced a temporary ₹74 draft with Tea × 2, Coffee × 1 and Vadai × 3. Tender remained unset and inventory unchanged. Earlier trials encountered a 429 and incomplete single-line orders. Review is still required before checkout.

- Added tests for the complete basket, injected price, operation cap and unchanged draft after an unknown line. Strengthened live assertions for draft state and stock.
- From backend, M6_LIVE=1 HF_HUB_OFFLINE=1 M0_PUBLIC_FIXTURES=1 uv run pytest -q passed all 156 tests with 4 warnings. Ruff lint and formatting, mypy and uv lock --check passed. ESLint, TypeScript and Vite build, 3 Vitest tests and 4 Chromium tests passed.
- Live coverage used text, a synthetic verification context and temporary SQLite. No employee audio was submitted. The Smallest AI key was missing. M5 live transcription and consented multilingual trials remain open before M7 integration. M7 has not started.

# Provider migration · 2026-12-19

Smallest AI Pulse now handles verified command transcription over WebSocket. The Strands agent continues to use OpenRouter for text. See [provider configuration](../README.md#voice-providers). Earlier OpenRouter STT notes are historical.

- Local WebSocket regression checked authorization, query parameters, signed PCM frames, close_stream, final segment assembly and transient handshake retry. Simulated Pulse and chat responses exercised the verified route through the real provider adapters, Strands, Cedar and SQLite.
- Backend passed 153 tests with 4 warnings and 1 skipped live agent test. Ruff formatting and lint, mypy, uv lock check, frontend build, ESLint, 3 Vitest tests and 4 Playwright tests passed.
- Live Smallest AI transcription remains pending. The later M6 check verified OpenRouter. English is the configured default. No live Tamil or Tanglish accuracy measurements. The browser retains transcription-only behavior.

# M6 agent · 2026-12-19

Initial M6 verification was pending credentials. See the later live acceptance results above.

- Added opt-in agent handling to verified voice commands, typed Strands tools, an SDK Cedar allowlist and transaction-scoped application checks. Implemented add, correct, remove, price, stock, current draft, sales and export authorization. No tool can confirm a sale or transmit a report.
- The local route test used a synthetic speaker encoder and simulated STT and chat responses with real Strands, Cedar, SQLite and billing. A rejected speaker stopped before interpretation. The accepted order produced a ₹74 draft, then a same-session correction produced ₹64 and an export was denied. Tests also cover ambiguity, multilingual aliases, invalid quantities, extra identity and price fields, wrong session, stale versions, denied tools, call limits, timeout and rate limits. These results do not measure model understanding.
- Backend suite with HF_HUB_OFFLINE=1 and M0_PUBLIC_FIXTURES=1 passed 147 tests with 4 warnings. Only test_live_proposal skipped. Ruff check and formatting, mypy and uv lock --check passed. ESLint, TypeScript and Vite build, 3 Vitest tests and 4 Chromium tests passed.
- The browser retains M5 transcription-only behavior. No live provider cost, latency or multilingual interpretation accuracy measured. M0 cloud trials and M5 live transcription remain open.

# M5 speech · 2026-12-19

Local implementation and regression checks passed. Live transcription remains unverified. No OpenRouter credential, configured STT model or consented multilingual shop recordings were available. M6 follows this milestone.

- Added the Voice screen at check-in and during shifts, microphone recording, waveform, encrypted three-sample enrollment, replacement, deletion, local verification, calibration, command tracking and accepted-only OpenRouter adapter. Apply revision 71972414d75a. See [setup and calibration](AI_PIPELINE.md#m5-setup).
- Real CPU Silero and ECAPA regression used two public FSDD speakers with five clips each. Per speaker, three clips formed the profile, one tuned trial cutoffs and one was held out. Held-out same-speaker similarities were 0.78476 and 0.85121, unrelated similarities were 0.21807 and 0.25746. Trial reject and accept cutoffs were 0.39613 and 0.64235. Observed 0/2 false rejects, 0/2 false accepts and 0/4 repeats. This tiny English digit sample cannot establish deployment thresholds.
- Backend passed 134 tests with 4 warnings using HF_HUB_OFFLINE=1 M0_PUBLIC_FIXTURES=1 uv run pytest -q. Real model tests ran separately from the HTTP gate tests using a deterministic encoder and mock OpenRouter transport. Rejected and reused enrollment audio made zero mock calls. Verified timeout and rate-limit handling, session isolation, grant reuse, duplicate commands, key and profile failures. Ruff, mypy, lock check and migration round trip passed.
- TypeScript and Vite build, ESLint, three Vitest tests and four Chromium tests passed. Voice browser test used simulated microphone input and mocked voice endpoints. Manual checkout tests retained the real local backend.
- Still needed for live validation are approved fresh commands, calibrated thresholds and server-side OpenRouter configuration. Confirm transcript, cost, latency and multilingual accuracy before the demo. M5 makes no AI bill edits.

# M4 manual counter · 2026-12-19

M4 acceptance criteria passed. M5 followed this milestone. M0 authenticated cloud and multilingual trials remain open.

- Implemented sign-in, shift start/end, logout, owner employee creation, illustrated searchable POS, category filtering, quantity and discount edits, tender review, explicit idempotent checkout, printable receipts, inventory, sales and owner audit. Login returns the actual shop name. See README and DEMO.md.
- Three Chromium tests passed against the real FastAPI, Cedar and migrated temporary SQLite backend without AI. Verified the ₹74 sale, rejected 6% cashier discount, receipt, milk refresh from 20000 to 19740 ml, sales, employee creation, audit, keyboard search, Escape and a 375 × 720 mobile checkout. Inspected desktop and mobile screenshots. Three separate Vitest and RTL tests with mocked fetch passed, including retry key reuse.
- pnpm run build (TypeScript and Vite), pnpm run lint, backend mypy, Ruff lint and formatting passed. 125 backend tests passed with offline cached models and three existing audio warnings. No dependency changes.
- Session and draft selection are in memory. A reload requires sign-in and does not restore the previous draft. Receipt rendering verified in Chromium. Physical printing, other browser engines and real payment processing were not tested.

# M3 checkout · 2026-12-19

All M3 acceptance criteria passed. M4 followed this milestone. M0 authenticated cloud and consented multilingual trials remain open.

- Implemented the branch catalog, unit conversion, recipes, inventory balances, low-stock filter, movements, priced draft lifecycle, expiring preview, atomic confirmation, tender recording, printable HTML invoices, scoped history and daily sales. Apply revision f218331b945e with uv run alembic upgrade head. Rerun uv run python -m scripts.seed --demo for an empty demo catalog.
- The ₹74 API fixture verified one sale and payment, a stable receipt, the owner total, five ingredient deductions and one successful ConfirmBill audit. Checked stale price, tax and recipe changes, discount boundaries, half-up rounding, insufficient stock, injected failure after payment insertion, cross-shop isolation and preview expiry. Raced separate physical SQLite connections for retry, conflicting key and last units.
- 12 checkout tests, 125 full backend tests passed in 43.26 s with three existing audio deprecation warnings. Ruff lint and formatting, mypy on 12 app modules, lock check, upgrade/downgrade and Alembic drift checks passed. No frontend edits or checks. See DEMO.md for manual API steps.

# M2 authorization and audit · 2026-12-19

M2 acceptance criteria passed. M3 followed this milestone. Authenticated M0 cloud and multilingual trials remain open.

- Added centralized local Cedar enforcement, a validated schema, two policy files, session-bound step-up grants, and owner-only audit history. Run uv run alembic upgrade head in backend for revision f98e9b2c2a0b.
- Tested 29 actions across three roles with real cedarpy. Negative cases include stale identity, missing context, wrong branch or shop, invalid device, ended shift, foreign drafts, rejected voice, expired or reused step-up, policy diagnostics and invalid startup policy. Checked discount and refund boundaries, independent cancellation approval, API pagination and rollback durability. Future domain records and voice evidence are synthetic test fixtures.
- Full backend suite with cached offline M0 models passed 113 tests in 25.81 s. Three upstream TorchAudio and Silero deprecation warnings. Ruff lint and formatting passed, mypy passed for nine application modules, uv lock check and Alembic drift, downgrade and upgrade checks passed. No frontend edits or checks.

# M1 foundation · 2026-12-19

M1 acceptance criteria passed. M0 authenticated provider and multilingual trials remain blocked as described below. M2 was the next milestone at that point.

- Implemented settings, request IDs, safe errors, Argon2 credentials, signed expiring sessions, owner bootstrap and employee administration, Cedar checks and transactional shifts.
- Alembic revision 1c5af5e89b17 upgrades an empty SQLite database. Checked model drift, downgrade and upgrade. Twice-seeded one demo shop, one branch and three employees. Verified rollback and protection for a non-demo shop.
- Seven foundation tests passed. Covered invalid credentials, expiry, issuer, audience, role spoofing, cross-shop access, inactive accounts, revocation, Cedar errors, rate limits and concurrent shift starts. Full backend regression with cached M0 models passed 17 tests with three warnings. Ruff lint and formatting, mypy on app, uv lock check and temporary main app startup/registration passed. No frontend changes or frontend checks.
- See README for launch instructions. No persistent test database or credentials required.

# M0 progress · 2026-12-19

Local feasibility verified. Authenticated cloud and multilingual evaluation remain open. M1–M9 had not started at the time of this M0 run. Planning documents and the initial scaffold are preserved. See [reproduction instructions](M0.md) and [dependency decisions](DECISIONS.md).

## Observed on this CPU laptop

Python 3.11, two configured inference threads, Torch 2.8.0+cpu. Linux process peak RSS includes imports and native model allocations. Individual runs below are wall-clock samples, not percentiles or production guarantees. Load includes lazy imports. Public fixtures only.

| Probe | Observation |
|---|---|
| PyAV 18.1.1 | 5 s stereo 48 kHz WebM/Opus plus 6 s WAV decoded in 116.292 ms total to float32 mono 16 kHz |
| Silero 6.3 and SpeechBrain 1.1.2 | Combined load 3878.111 ms. VAD 167.166 / 62.190 ms first pass, 107.502 / 145.797 ms second pass for the two clips |
| ECAPA | 192 dimensions. First pass 1295.103 / 1548.211 ms, second 1150.599 / 1792.500 ms. Peak 536.49 MiB across both passes |
| Cosine | Two non-overlapping JFK excerpts 0.618458 twice, calculation 0.190 / 0.133 ms. Independent offline reload with SpeechBrain example1.wav added returned 0.618458 and −0.034117 against the first excerpt. Peak 537.00 MiB |
| Negative gate | 2.48 s train whistle rejected by real VAD in 106.300 ms. Test confirmed zero calls to mocked sender. Separate synthetic vectors tested mismatch and positive dispatch |
| Faster-Whisper 1.2.1 | Multilingual tiny CPU INT8 beam 1. 11 s JFK FLAC decoded in 46.640 ms. Load 825.407 ms. Full segment iteration 2151.689 then 1566.769 ms. English detected, same intelligible 104-character transcript twice. Peak 356.90 MiB |
| cedarpy 4.12.2 | First allow 10.161 ms, deny 0.642 ms, missing attribute diagnostics 0.476 ms. Error rejected despite another permitting policy |
| Strands 1.70.0 | Direct allowed and denied tool pair 9.568 ms, peak process RSS 93.66 MiB. Quantity 2 returned 2400 paise, quantity 6 denied before tool body. No model selection involved |
| OpenRouter | Public transcription catalog reachable, 37 IDs, 434.864 ms. Live agent preflight stopped on missing settings |

## Checks

- uv lock --check passed. SQLite Alembic in-memory create/drop smoke check passed on SQLAlchemy 2.0.59.
- Ruff passed. Default suite checks nine cases plus an opt-in public regression. HF_HUB_OFFLINE=1 M0_PUBLIC_FIXTURES=1 uv run python -m pytest -q passed 10 tests in 16.71 s. Deprecation warnings include TorchAudio and pytest-asyncio defaults.
- The current user requested local Faster-Whisper testing. The original small cache was incomplete. Only tiny was benchmarked. The partial cache was preserved. No raw employee audio or biometric profiles were created or uploaded.

## Outstanding evidence

No configured OPENROUTER_API_KEY or AGENT_MODEL, no consented labeled shop speech or calibrated threshold. Authenticated LLM connectivity, model-selected tools, cloud transcription, exact basket accuracy, billed cost and end-to-end cloud latency remain unverified. No threshold or error rates can be inferred from these few public recordings. Run the protocol in AI_PIPELINE.md before selecting providers or deploying voice access.

## Voice command diagnosis

The demo saved enrollment but the following command returned REPEAT in 937 ms with Transcribe denied. Added recording playback, voiced duration and separate retry explanations. No command audio was available for retrospective scoring.

Offline SpeechBrain check on six public FSDD speakers used NumPy default_rng seeded with each repetition index to shuffle digits. Enrollment used all ten digits for indices 0–2, probes the first six shuffled digits for indices 3–7 (tuning) and 8–12 (held out). At 0.64235, 2/30 genuine held-out comparisons requested a repeat. No unrelated comparisons passed (0/150). The existing calibration formula gives a trial accept cutoff near 0.53541 from tuning extrema 0.44486 unrelated and 0.58069 genuine. On held-out digits this accepts 30/30 genuine and 0/150 unrelated. This does not establish performance for shop speech, languages or microphones.

## Compose validation

Built both profiles and verified all four services healthy in an isolated project. The demo proxy served a deep link, authenticated the owner, returned ten products and four bills totaling ₹263 and served a printable invoice. The dev proxy rejected the demo credentials. Recreating demo with --no-build --pull never retained four payments totaling 26300 paise. Verified Torch 2.8.0+cpu inside the image. All nine foundation tests passed, including repeat seeding. Ruff and mypy passed for the startup scripts. See [Docker instructions](DOCKER.md). Live voice acceptance remains separate.

## pyannoteAI voiceprints

Switched enrollment and verification to pyannoteAI. The provider tutorial identified one speaker at 95 and left another unmatched at 16. Public samples do not establish shop accuracy. Existing employees need a new enrollment. Automated browser tests use doubles.

Live Kural adapter test with the provider's public tutorial clips used a 15-second voiceprint sample. Full conversation confidence was 90 for the matching speaker and 16 for the other speaker. A 9-second excerpt starting at the matched speaker verified in 5.22 seconds. A separate 18-second excerpt of the other speaker was rejected in 4.81 seconds. These are individual timings including network time, excluding STT and checkout. Automated checks passed with 172 backend tests, 3 skipped, 5 Vitest and 5 Playwright tests.

## Customer credit, diagnostics and voice intent

Added branch credit for active owners and managers, customer history, due checks, repayments, credit checkout and item performance in the existing sales scope. Credit checkout and inventory movements commit together. A ₹10 sale and a ₹20 sale followed by ₹10 repaid left ₹20 due in the browser test. The migration test preserved four seeded payments and all foreign keys through downgrade and upgrade.

The full backend run passed 188 tests with three optional tests skipped. TypeScript, Vite, ESLint, Ruff, mypy with missing third-party imports ignored, five Vitest tests and six Chromium scenarios passed. Chromium replaces the remote speech and agent stages. Live synthetic text calls to OpenRouter initially misclassified two credit phrases. After narrowing credit tool selection, the live model correctly proposed a product on credit, a rupee-only charge, a due check and credit for an existing bill. Item and daily sales requests also selected the expected tools. No end-to-end shop microphone test was performed. The browser captures one utterance and waits for speaker identification before STT. This is not continuous background transcription.

## Verification after enrollment

Confirmed that the demo profile persisted. Short commands were rejected while a longer test passed. Do not infer identity or an operating threshold from a few attempts. The profile screen opens Test voice after enrollment. Both verification screens distinguish detected duration from selected speech and guide a longer retry. Counter retries use manual stop to allow a natural pause mid-sentence. Threshold and authorization checks are unchanged. Rejected audio is never submitted for transcription.

## Deepgram voice replies

Tested the demo Deepgram key on synthetic English speech. Aura produced 2.688 seconds of MP3 in 1946 ms and Nova returned the original order in 3090 ms. This single sample does not evaluate recognition in a shop, Tamil, Tanglish or biometric verification.

## Free mode

Free mode is off by default. Anyone within microphone range can request actions with the signed-in employee’s permissions while recording. Obtain consent before using it. The /api/v1/voice/dictation WebSocket accepts token and consent, optional interpret=true, previous command UUID and draft_id/version, then 16 kHz mono PCM and stop. Without interpret it returns captions only. The counter enables interpretation. Only the final Deepgram transcript goes to the agent. The server binds its turn to the employee, session and active shift. Cedar evaluates each tool with channel FREE and verified=false. Results include a job or an error. Draft edits, credit proposals, price, stock, sales and due queries share the verified workflow. Payments, credit entries and stock deductions still require a separate manual confirmation. No voiceprint is involved.

Live check in an isolated seeded SQLite shop with synthetic English speech, Deepgram and OpenRouter returned two add_item proposals, an authorized ₹44 draft (two teas and one coffee) and verified=false. The agent stage took 6985 ms for this sample. No checkout was requested. Separate Playwright coverage uses simulated speech and agent responses with real Cedar and checkout.

## Voice inventory and consecutive commands

The first OpenRouter text check timed out on restocking, missed a minimum, and misrouted a milk query to credit. After narrowing the inventory tools, five synthetic English text checks returned the expected tool and parameters for restock, item creation with minimum, stock, low products and customer credit. These are agent checks, not microphone measurements.

## AWS speech workflow · 2026-12-20

Added independent Amazon Transcribe Streaming and Amazon Polly options for verified orders, Free mode and opt-in readback. Deepgram remains the default. Backend checks with `uv run --locked pytest -q tests/test_aws_speech.py tests/test_voice.py tests/test_replies.py tests/test_agent.py` outside the sandbox passed 61 tests with 2 skips. The eight AWS tests use doubles. Frontend `pnpm exec tsc -b` passed. Live AWS credentials, latency, recognition quality and Polly playback remain unverified. The Python 3.11 streaming SDK is deprecated.
