# Delivery plan

Estimates are focused person-hours for a thin demo with existing scaffolding. Two developers can overlap UI and backend work. A solo 48-hour window is tight. Reserve integration time before adding secondary screens.

| Stage | Hours | Work and exit criteria |
|---|---:|---|
| M0 Feasibility | 5 | Resolve CPU pins, Silero and SQLAlchemy. Load cached ECAPA and VAD twice, measure memory and latency. Run real Cedar permit, deny and error. Invoke one typed Strands tool through OpenRouter. Compare available STT candidates on consented English, Tamil and Tanglish commands, record cost and failures. Verify rejected audio causes zero cloud calls. Log blockers explicitly. |
| M1 Foundation | 5 | Settings, request IDs, SQLite migrations, shop bootstrap, employees, sessions, shifts and seed. Empty database upgrades and second seed creates no duplicates. Test valid, invalid, expired and inactive login, revocation and shift lifecycle. |
| M2 Policy | 4 | Schema, policies, trusted context and audit. Test every role/action pair through real cedarpy, own vs other draft, branch and shop mismatch, ended shift, missing attributes, device, voice failure, step-up, 5/15 percent boundaries, refund cap and diagnostics. Denial survives rollback. |
| M3 Checkout | 7 | Products, recipes, draft edits, previews, payment, stock, receipt and owner summary. Verify ₹74 fixture, price change conflict, snapshot stability, discount/tax rounding, insufficient stock and injected failure rollback. Race two connections on same bill and last units. Same key returns original result and new key cannot consume action twice. |
| M4 Manual counter | 5 | Wire authentication, employee creation, shifts, manual POS, receipt, inventory, sales and audit views. Vitest/RTL and Playwright cover login, quantity edits, checkout, denial and stock refresh with AI disabled. Verify keyboard and narrow display. |
| M5 Speech | 5 | Enrollment, replacement, deletion, calibration, recording, waveform, verification and accepted-only transcription. Test invalid, empty, short, noisy and unrelated audio, profile mismatch and key errors. Compare real speakers and report measured errors separately from mocked network tests. |
| M6 Agent | 4 | Bind typed tools and Cedar to authenticated context. Test multilingual aliases, ambiguity, corrections, invalid quantities, injected identity or price, cross-session isolation, denied export, tool limit, timeout and retries. Real provider must produce the intended draft proposal. |
| M7 Integration | 4 | Run DEMO.md with real microphone and provider. Verify one ₹74 receipt, movements, audit, speaker rejection, export denial and owner summary. Disconnect cloud and complete another manual sale. |
| M8 Extensions | 2 | Within demo budget polish low-stock, printable invoice and summary from live records. Verify filters and totals reconcile. Defer expanded scope below until core passes. |
| M9 Rehearsal | 4 | Run backend and UI suites, clean setup, repeat seed and demo twice. Publish measured latency, usage, memory, accuracy and known failures. Confirm no secrets, samples or weights in deliverables. |

Total 45 hours plus 3 hours contingency. Critical path M0 → M1 → M2 → M3 → M4 → M7 → M9. M5 can begin after M0 and M1, M6 integrates M2, M3 and M5. Both must pass before M7. Start recruiting consenting testers in M0. If cloud access stalls, advance manual checkout and report the voice gate as open. Drop M8 polish first.

## Extended scope estimate

Allow another 30–55 hours before production hardening. Catalog and recipe edits must affect future previews only. Purchases and adjustments must reconcile with movements and supplier totals. Cancellation and refund tests must prove independent approval, amount caps, idempotency and exact compensation. Dashboard, date filters, PDF and Excel must reconcile to committed sales with fresh export authentication. Verify forecasting against known consumption, authorized recipient checks with a fake mail sink, and optional TTS failure without disrupting checkout.
