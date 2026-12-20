# Proposed HTTP contracts

Prefix /api/v1. JSON unless marked. Bearer JWT except registration and login. Reject unknown fields. IDs are opaque strings. Use integer paise, basis points, base units and UTC ISO timestamps. Never accept trusted role, shop, employee, price or verification fields in command requests. Administrative changes take a target ID and requested role under owner authorization.

| Method and path | Input → result |
|---|---|
| POST /shops | shop, owner credentials → new shop and owner |
| POST /auth/login, /auth/logout, /auth/step-up | shop code and credentials → session token, revoke current session, or password plus action → scoped grant |
| POST /shifts, /shifts/current/end | current session → shift status |
| GET, POST /employees and PATCH /employees/{id} | scoped list, invite credentials, role or active change |
| POST, DELETE /me/voice-profile | multiple multipart samples or deletion with step-up → profile status |
| POST /me/voice-test | multipart sample → pyannoteAI match, repeat or reject |
| POST /voice/commands | bounded multipart audio, command ID, optional draft ID/version → status handle |
| GET /voice/commands/{id} | session-bound transient status, accepted transcript, operation, decision and draft or clarification |
| GET /products, /inventory, /inventory/movements | search, category, low stock, cursor → scoped rows |
| POST /bills, PATCH /bills/{id} | product IDs and quantities, discount bp, expected version on edits → priced draft and version |
| POST /bills/{id}/preview | version and tender → expiring action, lines and totals |
| POST /actions/{id}/confirm | explicit click, Idempotency-Key and step-up if needed → committed result |
| GET /bills, /bills/{id}/invoice | scoped history or printable receipt |
| GET /reports/sales, /audit | range and cursor → authorized data |
| POST /reports/exports, /purchases, /inventory/adjustments, /bills/{id}/refunds | validated proposal → pending action or denial |

Use a unique session/command ID and payload digest to suppress duplicate processing. Expire status buffers, retain minimal deduplication records and reject stale retries after restart. Return 202 for accepted processing. Error envelope contains code, safe message and request_id. Use 401 expired, 403 denied, 404 hidden resource, 409 stale or insufficient stock, 410 expired action, 413 size, 415 codec, 422 invalid or unclear, 429 busy, 503 unavailable and 504 timeout. Never leak cross-tenant existence or provider payloads.

## Implemented M1 subset

Use FastAPI /docs for request schemas. All paths here are relative to /api/v1. Use JSON and supply the access token as a Bearer token for protected routes. Codes and usernames normalize to lowercase with 2–48 ASCII letters, digits, hyphens or underscores. Passwords require 10–128 characters. Unknown fields are rejected.

| Route | Behavior |
|---|---|
| POST /shops | shop_code, shop_name, username, password → 201 owner employee with new Main branch |
| POST /auth/login | shop_code, username, password → access_token, token_type, expires_at, device_id, employee |
| GET /auth/me | employee, device_id and nullable shift_id |
| POST /auth/logout | 204, closes shift and revokes session |
| GET /employees | Owner only, shop employees without password hashes |
| POST /employees | Owner supplies username, password, role and confirm=true → 201 employee |
| PATCH /employees/{id} | Owner supplies role and/or active plus confirm=true. Protects final active owner |
| POST /shifts | 201 new shift, 409 if already open |
| POST /shifts/current/end | 200 closed shift, 409 if none open |

Each response includes X-Request-ID. Errors include the same request_id, numeric HTTP code and safe message. Registration and login share a 20-attempt per minute limit per client address in one process. The other endpoints above remain proposals.

## Implemented M2 routes

- POST /api/v1/auth/step-up accepts password, action (ManageVoice, ExportReport or Refund) and resource_id. The authenticated session receives grant_id and expires_at. The grant records password verification for up to five minutes or session expiry, whichever comes first. The existing throttle applies. A grant confers no business permissions. The relevant business service must bind it to its own resource and consume it in the protected transaction.
- GET /api/v1/audit requires an owner token. Returns a newest-first array of scoped authorization events including resource, principal ID, UTC timestamp, channel, outcome, safe reason, policy version and request ID. Use limit from 1 to 100 (default 50), cursor equal to the last event ID and optional timezone-aware start inclusive and end exclusive. Invalid ranges and unknown or foreign cursors return 422. Audit reads are themselves audited.

## M3 manual checkout API

All paths use /api/v1 and the authenticated session. OpenAPI contains the full request types. Server-generated prices and totals are integer paise.

| Method and path | Contract |
|---|---|
| GET /products | Optional q matches name or alias, category matches exactly. Check available before selecting. Recipe quantities are base units. |
| POST /products, PUT /products/{key} | Owner supplies name, category, price_paise, available, aliases, recipe and confirm=true. PUT replaces the product definition. Recipe entries contain ingredient_id, quantity as decimal string and unit. |
| POST /inventory | Manager or owner creates ingredient with name, unit, opening and minimum as decimal strings and confirm=true. Units are piece, g, kg, ml and l. |
| GET /inventory | Optional q and low=true. Returns balance, minimum, base unit and low flag. |
| GET /inventory/movements | Optional ingredient_id. Last 100 movements. Cashiers see only their current shift sales movements. |
| POST /bills | items array of distinct product_id and integer quantity (1–999), optional discount_bp (defaults to zero). Returns priced draft, id and version. |
| GET, PATCH /bills/{key} | Fetch a bill or replace the entire basket using version, items and discount_bp. Include the current discount to retain it. Remove a line by omitting it. |
| DELETE /bills/{key}?version=1 | Abandon own draft without stock deductions. |
| POST /bills/{key}/preview | Supply version and tender (Cash, UPI or Card). Review returned action_id, expires_at, lines and total. No stock reservation. |
| POST /actions/{action_id}/confirm | Explicit JSON {"confirm":true} and Idempotency-Key header. Keep the key and action ID together through retries. Returns confirmed bill including invoice ID in id. |
| GET /bills | Up to 50 recent confirmed sales scoped to current cashier shift, manager branch or owner shop. |
| GET /bills/{key}/invoice | Fetch printable HTML with the same bearer token. |
| GET /reports/sales | Optional day=YYYY-MM-DD, default today in Asia/Kolkata. Returns date, bill_count and total_paise for authorized scope. |

A 409 requires inspecting the conflict. Reprice a draft by submitting a fresh PATCH with its current version. A 410 requires a new preview. On a transport failure retry the identical action and key. A session cannot reuse the key on another action. No provider payment is initiated.

## M4 browser integration

POST /auth/login additionally returns shop_name from the authenticated employee’s shop. The Vite frontend uses same-origin /api/v1 paths. The browser sends a bearer header for authenticated JSON and HTML receipt requests and clears the session on a matching 401.

## M5 voice endpoints

All paths use /api/v1 and the session bearer token. Upload multipart files named audio, up to 4 MB and 20 seconds each by default. Voice uploads have a separate per-client limit of 20 per minute.

- GET /me/voice-profile returns enrolled, created_at, configuration_error, cloud and max_seconds. Cloud indicates configuration only.
- POST /me/voice-profile takes three files, X-Enrollment-Consent and X-Confirm set to yes, and X-Grant-ID from step-up with ManageVoice and your own employee ID. DELETE uses JSON with grant_id and confirm set to true. Both consume a fresh grant on success.
- POST /me/voice-test accepts one fresh file. Results include VERIFIED, REPEAT or REJECTED and speech_seconds for the selected speech. Voice tests and commands also return detected_seconds for the union of speech intervals and verification_reason for failed comparisons. Only uniquely verified, non-overlapping speech reaches transcription. No transcript.
- POST /me/voice-profile, /me/voice-test and /voice/commands require X-Pyannote-Consent set to yes. Legacy consent headers alone cannot authorize cloud identification.
- POST /voice/commands sends verified audio to Deepgram and requires a shift, one new file, X-Command-ID UUID and X-Transcription-Consent set to yes. Returns 202 with command_id, state and verified. Duplicate submissions return 409. Poll GET /voice/commands/{command_id} in the same session for up to four minutes. VERIFYING may lead to REJECTED, REPEAT, ERROR or TRANSCRIBING. COMPLETED includes transcript. ERROR includes a safe message. No tools or draft changes in M5.
- Upload or service errors include 413 size, 422 invalid recording, 429 busy, 503 unavailable and 504 inference timeout. Use manual checkout on failure.

## M6 agent opt-in

POST /api/v1/voice/commands keeps the M5 transcription-only default. To send an accepted transcript to the OpenRouter chat model, also set `X-Interpret: yes`. The client must obtain consent for this use. No request field accepts a transcript, tool, price, role or verification result.

- Omit X-Previous-Command for a new order. To edit or read a voice draft, supply the UUID of the last command returning that draft in X-Previous-Command. The server recovers the draft ID, version and last product from the same session's four-minute job cache. A stale version or expired reference causes a conflict. Use the newest successful draft result for subsequent corrections.
- Poll as in M5. INTERPRETING and AUTHORIZING are additional transient states. Successful jobs include actions and authorized. Results can contain draft, sales, stock or a quoted name and price_paise. Only a draft can be created or edited. An order still requires the POS preview and explicit authenticated confirmation.
- ERROR contains message and, for handled failures, code. A policy denial includes authorized false. Ask again on ambiguous or invalid input (422). Use manual entry on rate limits, unavailability or timeout. Reusing a command UUID cannot replay tools.

## M7 counter

GET /me/voice-profile includes agent, a configuration flag for the model and key. Neither cloud nor agent indicates network health. Counter sends X-Interpret and transcription consent. For an existing draft supply both X-Draft-ID and X-Draft-Version. They select a candidate bill and never grant access. The authenticated service checks the scoped record, Cedar ModifyDraft and current version before editing it. If X-Previous-Command is also present, its session-scoped draft and version must match. Missing pairs return 422. Stale or conflicting references return 409. Results still require the ordinary preview and idempotent manual confirmation.

POST /me/voice-profile/sample accepts one multipart audio file and X-Enrollment-Consent set to yes in an authenticated session. It returns speech_seconds after local decoding and Silero checks. Rejected clips return a 422 message and can be re-recorded. Sample checks do not change the stored profile.

GET /me/voice-profile returns verification_provider and needs_replacement for legacy profiles. Command results use speaker_path pyannote. Confirmation and stock mutation use the existing checkout endpoints.

## Credit and diagnostics

Active owner and manager sessions can GET /credit for branch totals or GET /credit?customer=Kumar for the customer's ledger. POST /credit requires Idempotency-Key and JSON with customer, kind (charge or repayment), positive integer amount_paise and confirm true. Reject overpayment. Preview an itemized credit sale using tender Credit and customer, then use ordinary bill confirmation. GET /reports/sales includes average_paise, credit_paise and products with units and gross_paise before discounts and taxes. Daily boundaries use IST. Voice adds get_due, credit_bill, credit_order, charge_credit and get_item_sales. No tool can commit a payment or balance change.

## Deepgram voice replies

POST /voice/commands/{command_id}/reply with X-Speech-Consent set to yes returns uncached audio/mpeg for an authorized completed command in the same active session and shift context. No text input. A missing, expired or ineligible job returns 404. Synthesis failure leaves the result and confirmation unchanged.

## Free mode

Free mode is off by default. Anyone within microphone range can request actions with the signed-in employee’s permissions while recording. Obtain consent before using it. The /api/v1/voice/dictation WebSocket accepts token and consent, optional interpret=true, previous command UUID and draft_id/version, then 16 kHz mono PCM and stop. Without interpret it returns captions only. The counter enables interpretation. Only the final Deepgram transcript goes to the agent. The server binds its turn to the employee, session and active shift. Cedar evaluates each tool with channel FREE and verified=false. Results include a job or an error. Draft edits, credit proposals, price, stock, sales and due queries share the verified workflow. Payments, credit entries and stock deductions still require a separate manual confirmation. No voiceprint is involved.

## Voice inventory and consecutive commands

Both voice modes support add_stock, create_inventory, check_stock, low_stock and get_due. A stock_change includes a shift-bound id, current and proposed base quantities, minimum and create flag. POST /api/v1/inventory/changes/{id}/confirm with {"confirm":true} applies it once. A repeated success returns the original result. Expired or stale previews require a new request. No purchase expense is recorded.
