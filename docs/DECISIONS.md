# Planning decisions · 2026-12-19

## Workspace evidence

No Git metadata at the project root. No backend application or migrations. Preserve backend/.python-version, pyproject.toml, uv.lock, .venv and existing unused 67 MiB Whisper cache. Preserve frontend starter, pnpm-lock.yaml, components.json, CSS, utilities and shadcn components. No dependency or cache cleanup in planning.

Arch target, 8 logical CPUs visible, 15 GiB RAM with about 5.9 GiB available and 3.8 GiB swap occupied at inspection. This snapshot cannot predict model performance. uv 0.14.0, Python 3.11 environment, Node 26.15.1 and pnpm 12.29.0.

- Installed FastAPI 0.168.3, SQLAlchemy 2.1.10, cedarpy 4.12.2, Strands 1.70.0, OpenAI 3.74.1, HTTPX 0.29.0, PyAV 18.1.1, SpeechBrain 1.1.2 and Torch/TorchAudio 2.8.0+cpu. Backend declares auth, migrations, reporting and test packages. Preserve the explicit pytorch-cpu index.
- SQLAlchemy manifest requires >=2.1.10. Target requested 2.0.x via a controlled uv resolution and migration smoke test before schema work. Inspect lock diff. Remove obsolete Ollama extra while retaining cedar and openai. No local LLM or Whisper runtime needed. Add missing silero-vad and declare the HTTP client directly if imported. Test dependency resolution with CPU pins.
- React 19.3.1, Vite 8.4.4 and Tailwind 4.3.5 present. Manifest includes requested TanStack libraries, WaveSurfer, charts and test tools. CSS imports Tailwind but Vite config only enables React. Verify Tailwind Vite plugin, @ alias in app and bundler, Router setup, Table v9 API, browser binaries and test configuration before UI work.
- Source inspection found SpeechBrain encode_batch, Strands OpenAIModel client_args, CedarAuthorization intervention and cedarpy is_authorized plus diagnostics.errors. Verify actual imports and behavior in M0. Force the Strands chat path and test streamed tool calls. Avoid assuming generic OpenAI audio serialization works for every model.

## Feasibility references

[OpenRouter audio APIs](https://openrouter.ai/blog/announcements/announcing-audio-apis/) document transcription and speech. [Catalog](https://openrouter.ai/docs/api_reference/models) supports discovery. [Strands OpenAI provider](https://strandsagents.com/docs/user-guide/sdk/model-providers/openai/index) supports client configuration. Test key, credit, latency, routing privacy and tool compatibility before committing to models.

[ECAPA model card](https://huggingface.co/speechbrain/spkrec-ecapa-voxceleb) and [Silero FAQ](https://github.com/snakers4/silero-vad/wiki/FAQ) inform the 16 kHz path. Verify local loading and cache reuse. [Cedar semantics](https://docs.cedarpolicy.com/auth/authorization.html) require explicit diagnostics handling for our stricter failure rule. [SQLite transactions](https://www.sqlite.org/lang_transaction.html) support early write locking with possible busy failures. Benchmark under concurrent clicks.

## M0 findings · 2026-12-19

- Added Silero VAD 6.3 and HTTPX directly, removed the Ollama extra, and resolved SQLAlchemy 2.0.59. Retained Torch and TorchAudio 2.8.0+cpu. SpeechBrain emits a TorchAudio backend deprecation warning. Test newer pairs before upgrading.
- The latest M0 instruction requests Faster-Whisper. Keep 1.2.1 in the dev group as a CPU INT8 comparison only. The existing small cache contains incomplete files. Used multilingual tiny for a bounded smoke test. No local LLM dependency. Production transcription remains through OpenRouter.
- Use packaged Silero JIT weights and pre-existing ECAPA cache. Test model reload with HF_HUB_OFFLINE=1. No threshold chosen from the public fixtures. The verification gate in scripts/router.py is a controlled experiment, without production authentication, replay defense or profile persistence.
- Strands 1.70.0 permits direct tool calls with an OpenAIModel instance without contacting AWS. Its Cedar intervention uses Resource::"agent" and context.input. Keep business resource authorization separate and inspect cedarpy diagnostics even on Allow. The probe's quantity restriction is a disposable test policy.
- Public catalog reachability does not establish authenticated chat or STT support. Keep cloud model IDs unset until live verification. See M0.md for exact commands.

## M1 foundation · 2026-12-19

- Follow the cloud-stall fallback in MILESTONES.md. The manual foundation has no dependency on provider selection. Keep the M0 cloud gate open.
- Use one active session per employee for this single-counter demo. A successful replacement login, logout, role change or deactivation closes open shifts and revokes old sessions in the same transaction. Expired tokens cannot operate. A stale shift row closes on subsequent login or revocation. Device IDs are session-scoped server identifiers and provide no hardware attestation.
- Store one constrained role per employee. Use composite tenant and session foreign keys, UTC epoch seconds, and a partial unique index for one open shift. Serialize writes with BEGIN IMMEDIATE through response validation and commit before delivery. Password hashing inside this lock is a throughput tradeoff for the one-counter prototype.
- Use the application service layer for local Cedar decisions on protected M1 operations. Only bootstrap, login and the local demo seed establish identity without an existing session. Owner changes require explicit confirmation. Full Cedar entity schema, context and durable decision audit remain M2.
- The interactive demo seed never overwrites accounts or passwords and refuses an existing non-demo shop with the same code. Later domain fixtures will be added when their tables exist.

## M2 authorization and audit

- Reuse cedarpy 4.12.2. Compile the local policy set and schema once. Validate at application creation and reject evaluation diagnostics even when another permit matches. No authorization decisions are cached.
- Scope resources before Cedar. Use role and branch membership in Cedar and server-derived attributes for shift ownership, discounts, approval and verification. Keep policy inputs separate from request DTOs. Require persisted, expiring, single-use password grants for sensitive actions.
- Protected GETs now also write audit events. Use SQLite BEGIN IMMEDIATE to avoid read-to-write lock upgrades. Commit successful decisions with business writes. On rollback, release the lock then persist denials and mark prior permits ROLLED_BACK in a separate transaction. This leaves a crash window between transactions. An audit storage failure propagates rather than allowing a business commit without history.
- No billing, voice or report operations were introduced. Their authorization contracts are exercised using synthetic resource facts with real Cedar. M3 must source those facts from authoritative rows.

## M3 manual checkout

- Use the existing write transaction and Cedar service. Apply the discount to the subtotal and then tax to the discounted amount. Round each half up with integer arithmetic. TAX_BP is server configuration, default 0. PENDING_ACTION_TTL_SECONDS defaults to 120, capped by session expiry.
- Preview is a review point and never reserves inventory. Recheck the server quote at confirmation. Conditional status/version transition and guarded balance updates share a transaction with movements, payment, consumed flag and audit. A matching retry reads the sale under ShiftSales and creates no second ConfirmBill operation.
- Keep a branch-local catalog and one balance per ingredient. Opening stock and recipe creation accept explicit units, reject mismatched dimensions and fractional base units, and convert litres and kilograms exactly. Populate only empty demo catalogs to protect administrator edits.
- Render authenticated HTML receipts from committed snapshots. Payment records capture the declared tender. PDF, real payment processing, purchasing, refunds and cancellation approvals are outside this checkout milestone. No historical purchases or sales are fabricated by the seed.

## M4 manual POS

- Use the existing React, Tailwind v4, shadcn and TanStack dependencies. Code-based Router routes keep the counter mounted while moving between screens. Query caches live inside a single signed-in workspace. Zustand holds the session only in memory and the server remains authoritative for identity, role, session expiry and shift.
- Authenticate by shop code and typed username without publishing a pre-login employee directory. The login response adds the authenticated shop name for the header. Starting a shift is explicit. The owner-only navigation is a convenience, with Cedar still enforcing access.
- Draft writes are serialized and priced by the server. Quantities and amounts update from its response. Confirm requires an explicit preview and click. Retain the same key and action on an ambiguous network result. Fetch receipts with the bearer token and display them in a sandboxed print frame. No browser storage of tokens or payment details.
- Use Vite proxying during development. Browser tests create an isolated database with synthetic credentials, run migrations and seed the real API. RTL tests use mocked fetch only. No production fake services or cloud calls.

## M5 speech · 2026-12-19

- Use one lazy offline CPU worker. A timeout leaves the worker busy until native inference actually finishes. Keep database transactions short and check session and profile again after inference.
- Encrypt the aggregate and three normalized recording fingerprints with AES-GCM. Bind shop, employee, model revision and key version as associated data. Password grants authorize self-service replacement and deletion. A changed profile invalidates in-flight verification.
- Require explicit submission and local Cedar Transcribe approval before cloud dispatch. Only the backend constructs voice proof. Keep transcripts transient and scope polling by session. Persist command IDs so retries cannot start another job. Transient HTTP retries may incur additional provider usage.
- Separate calibration, local testing and cloud commands. Avoid shipping cutoffs from a small public digit dataset. Agent actions remain in M6.

## M6 agent · 2026-12-19

- Keep transcription-only requests unchanged. Opt into interpretation explicitly. Reuse the authenticated command cache to locate a previous draft and last line without shared model history. Revalidate profile, shift, session, voice proof, policy and version at dispatch.
- The Strands Cedar intervention uses a separate agent resource and tool allowlist in policies/agent.cedar. Application Cedar remains authoritative for actual shop resources. Carry server-created proof in the one short SQLAlchemy transaction so nested services audit VOICE and apply the same business rules as manual entry.
- Validate raw tool arguments before SDK coercion. Compare them with the typed calls actually executed. Reject the whole batch on mismatch, policy failure or excess calls. Sequential staging preserves spoken order. One model turn prevents a second prompt from leaking tool results or replaying a mutation.
- Declare the already locked OpenAI 3.74.1 and httpx2 2.18.1 directly. The installed OpenAI async client uses httpx2. M5 continues using httpx. No CPU dependency changes.

## Provider change · Smallest AI Pulse

The current provider split supersedes the OpenRouter transcription plan. Use the Smallest AI live WebSocket only after the complete command passes local speaker verification and Cedar. Keep speaker profiles, enrollment and rejected recordings local. Send only accepted transcripts to the opt-in Strands agent on OpenRouter. Use independent credentials and model settings. Preserve the supplied Pulse English default pending multilingual evaluation. Retry transient handshakes within the STT deadline. Discard incomplete streams without retrying audio already sent.

## M6 live order acceptance · 2026-12-19

Two live model trials returned just one line when asked to issue a separate tool call for each product. Preserve the single-turn limit and support a typed add_order list for multi-product utterances. The Strands intervention checks the tool allowlist. Each validated line consumes one operation from MAX_TOOL_CALLS and becomes an existing add_item request. The application authorizes one atomic draft write using catalog prices. A malformed or unresolved line aborts the entire change. Staff still need to review the draft for omissions.

The previously blank local AGENT_MODEL is set to scaledown/toolcall:free after a successful live Tanglish order. The model remains configurable. Availability and tool accuracy can vary. The live test uses a synthetic text order and a temporary database. Smallest AI evaluation remains separate.

## M7 counter integration

- Share the browser recorder between transcription testing and the explicit Counter command flow. Hold the command dialog open during submission and polling. Only accept verified, authorized draft responses. No provider receives payment controls.
- Bind commands to the visible bill ID and version. Reuse session-local command history for implicit corrections. Manual edits clear the previous voice reference, so subsequent corrections can name products without relying on stale line order.
- Keep automated browser doubles inside the temporary loopback test server. No production switch bypasses speaker verification. Record live microphone and provider acceptance separately from automation.

## Docker Compose profiles

Use local builds with digest-pinned upstream images and frozen package locks. Keep API and frontend behind loopback ports. The demo uses a static Vite build and Nginx, separate optional credentials and its own persistent database. Seed only the empty demo shop through normal checkout in one transaction. Do not refresh sales on every restart or overwrite existing accounts.

## pyannoteAI voiceprints

Cloud identification supersedes local speaker checks. Explicit consent covers new enrollment samples, the resulting voiceprint and commands sent to pyannoteAI. Previous ECAPA embeddings never leave Kural. No fallback runs if identification fails. Only uniquely matched speech is eligible for Cedar-authorized transcription.

## Branch credit

Use normalized, case-insensitive customer labels within a branch. Never fuzzy-match customer identities. Use distinct labels for namesakes. Only owners and managers with active shifts can access branch credit. Standalone ledger adjustments and repayments never change sales or stock. Credit tender is included in sales and reported separately from paid sales. Checkout binds the customer to its preview and commits the ledger, payment record, audit and stock together. The voice model proposes financial changes for manual review. Voice capture starts automatically from Speak, with client-side pause detection and an explicit stop option. Keep speaker identification ahead of transcription.

## Deepgram voice replies

Use Deepgram for recognition and optional readback with one backend credential. Keep pyannoteAI identification and OpenRouter tool proposals. Isolate synthesis in a consent-gated request after successful dispatch so a failed readback never retries the order.

## Free mode

Free mode is off by default. Anyone within microphone range can request actions with the signed-in employee’s permissions while recording. Obtain consent before using it. The /api/v1/voice/dictation WebSocket accepts token and consent, optional interpret=true, previous command UUID and draft_id/version, then 16 kHz mono PCM and stop. Without interpret it returns captions only. The counter enables interpretation. Only the final Deepgram transcript goes to the agent. The server binds its turn to the employee, session and active shift. Cedar evaluates each tool with channel FREE and verified=false. Results include a job or an error. Draft edits, credit proposals, price, stock, sales and due queries share the verified workflow. Payments, credit entries and stock deductions still require a separate manual confirmation. No voiceprint is involved.

## Voice inventory and consecutive commands

PrepareInventory permits owners and managers to propose changes in an active shift. ManageInventory is rechecked on manual confirmation. The stock_changes table binds a base-unit snapshot to the shift and branch. The SQLite writer transaction checks stale values and persists the movement and consumed flag together. Low inventory means balance at or below minimum. Product availability is the number of servings possible from the current recipe, evaluated separately for each product. Any low ingredient or zero capacity flags an affected product.

## AWS speech providers

Select STT and TTS independently, defaulting to Deepgram for existing consent. Support Amazon Transcribe Streaming in verified and Free modes and Amazon Polly for optional summaries. Never retry speech with another provider. Keep pyannoteAI, OpenRouter and Cedar unchanged. Check final-only dispatch, disconnects, consent labels, MP3 bounds and provider failures offline. Live credentials, regional availability, cost and language accuracy require separate validation. Python 3.11 requires the older amazon-transcribe client because aws-sdk-transcribe-streaming requires 3.12.
