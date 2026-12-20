# Kural · Your voice. Your business.

**A policy-governed, multilingual voice POS built for Winter Hacks 2026.**

Busy tea stalls and small shops need fast English, Tamil, and Tanglish order entry without losing control of cash, inventory, or employee permissions. Kural combines **manual checkout**, **speaker-verified voice commands**, **typed AI tool proposals**, and **local Cedar policy enforcement** in a single-counter app where **every payment and sensitive change still requires human confirmation**.

[Quick Start](#-quick-start-docker) · [Demo Walkthrough](#-try-it-in-60-seconds) · [Architecture](#-architecture) · [Voice Commands](#-voice-commands) · [Cedar Policy Matrix](#-roles--cedar-policy-matrix) · [Local Setup](#-local-development-without-docker) · [Docs](#-documentation)

---

## Why Kural

- **Fast at the counter, resilient offline:** The full manual POS (search, categories, aliases, discounts, stock deductions, printable receipts, credit, sales, and audit) works with **zero cloud credentials or internet access**.
- **Voice that knows who is speaking:** Push-to-talk commands run through **pyannoteAI** speaker verification before reaching **Deepgram Nova-3** speech-to-text. Unmatched speakers stop before transcription and never reach the agent.
- **AI that proposes, never executes money:** Locally running **AWS open-source Strands Agents** (via **OpenRouter**, no AWS account required) converts transcripts into typed tool calls—never confirmed payments, role changes, or fabricated prices.
- **Fail-closed authorization with Cedar:** Every protected service call and AI tool is checked by local **cedarpy** policies against server-derived state (shop, branch, shift, role, discount cap, step-up password grant, and channel). Evaluation diagnostics or missing context always deny.
- **Atomic, auditable SQLite state:** Draft previews, confirmed bills, recipe-based ingredient deductions, payment records, customer credit entries, and authorization decisions commit together using `BEGIN IMMEDIATE` transactions and idempotency keys.

---

## Key Features

| Area | What's built |
|---|---|
| **Manual POS (`/`)** | Searchable product grid with keyboard shortcuts (`/` search, `Escape` clear/cancel), category filters, mobile bill drawer, Tamil/Tanglish aliases, integer paise math, discounts, Cash/UPI/Card/Credit tender selection, and sandboxed printable HTML receipts. |
| **Voice Verification (`/voice`)** | Guided three-sentence enrollment with local **Silero VAD** speech-quality checks, password step-up confirmation, AES-GCM encrypted profile storage, replacement/deletion, and standalone verification & transcription testing. |
| **Voice Orders & Replies** | Counter **Speak** flow with pause detection or manual stop, **Verify voice bill** review modal, consecutive **Confirm & speak next** workflow, optional **Free mode** dictation WebSocket (off by default), and opt-in **Deepgram Aura-2** English spoken readback. |
| **Inventory (`/inventory`)** | Branch-scoped ingredients and recipes, exact unit conversions (`ml`/`l`, `g`/`kg`, `piece`), low-stock thresholds, recipe capacity checks, movement ledger, and voice-proposed stock updates/item creation for owners & managers. |
| **Branch Credit (`/credit`)** | Case-insensitive unique customer labels within a branch, credit-tender bills (with stock deduction), standalone debt charges, repayments, receipt links, and balance history. |
| **Sales & Audit (`/sales`, `/audit`)** | Daily revenue, average bill, paid vs. credit split, ranked item performance, receipt drill-down, and owner-only audit trail covering protected permits, denials, and rollbacks. |
| **Employees (`/employees`)** | Shop bootstrap, owner-managed employee creation, role assignment, active shifts, session revocation, and single-use password step-up grants. |

---

## Architecture

One **FastAPI** modular monolith backs a **React + TypeScript** POS. AI providers handle only their scoped stage; business rules, authorization, and persistence stay local.

```mermaid
flowchart LR
  UI["React POS"] --> API["FastAPI"]
  API --> Local["PyAV / Silero quality checks"]
  Local -->|consented audio| Speaker["pyannoteAI voiceprint & identify"]
  Speaker -->|matched speech + Cedar Transcribe| STT["Deepgram Nova-3 STT"]
  STT --> Agent["Strands Agents (local)"]
  Agent <--> LLM["OpenRouter chat model"]
  Agent --> Tools["Typed scoped tools"]
  Tools --> Services["Domain services"]
  API --> Services
  Services --> Cedar["Local cedarpy policies"]
  Services --> DB[("SQLite + audit ledger")]
  Services --> Receipt["HTML invoice renderer"]
  API -.->|opt-in summary only| TTS["Deepgram Aura-2 TTS"]
```

**Provider boundaries:**

- **No AWS account required.** `strands-agents` runs locally inside the API process and talks to OpenRouter.
- **No rejected audio goes to STT or the LLM.** Unmatched speakers stop at pyannoteAI before Deepgram or OpenRouter are called.
- **No payment tool exists.** The agent can stage draft edits, credit proposals, stock proposals, and read queries—never confirm bills, modify roles, supply prices, or send email exports.
- **Keys stay server-side.** Frontend environment variables never hold provider secrets.

---

## Quick Start (Docker)

Requires Docker Engine with BuildKit and Compose 2.24+ on Linux x86-64. Both profiles bind strictly to loopback (`127.0.0.1`).

### Panel demo (pre-seeded, works offline)

```sh
docker compose --profile demo up --build -d --wait
```

Open **[http://127.0.0.1:8080](http://127.0.0.1:8080)** and sign in with:

- **Shop code:** `kural`
- **Users:** `owner`, `manager`, or `cashier`
- **Password:** `Kural-Panel-74` *(override before first run via `KURAL_DEMO_PASSWORD`)*

The first launch seeds **10 tea-stall menu items** (with Tamil/Tanglish aliases and ingredient recipes), low **Bajji** stock (`4` remaining, minimum `5`), and **4 sample receipts totaling ₹263** across Cash, UPI, and Card. Subsequent restarts keep existing accounts and orders.

### Development stack

```sh
docker compose --profile dev up --build -d --wait
docker compose --profile dev exec dev-api uv run --no-sync python -m scripts.seed --demo
```

- Frontend (Vite): **[http://127.0.0.1:5173](http://127.0.0.1:5173)**
- Backend API & Swagger: **[http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)**

### Offline restart & cleanup

```sh
docker compose --profile demo up --no-build --pull never -d --wait
docker compose --profile demo ps
docker compose --profile demo down   # preserves volumes; avoid -v if keeping data
```

See [Docker setup](docs/DOCKER.md) for custom ports, image digest policy, and fresh panel-day datasets.

---

## Try It in 60 Seconds

### 1. Manual checkout (no API keys needed)

1. Sign in as `cashier` (shop `kural`) and click **Start shift**.
2. Open **Inventory** and note the current **Milk** balance.
3. On **Counter**, press `/` to search `chai`, add **2 × Tea** (₹12), **1 × Coffee** (₹20), and **3 × Vadai** (₹10). Total should be **₹74** (at `TAX_BP=0`).
4. Try applying a **6% discount** — Cedar denies it (cashier limit is 5%) and leaves the bill unchanged.
5. Reset discount to `0%`, pick **Cash**, click **Review bill**, then **Confirm bill** once.
6. View/print the receipt, start a new order, and verify **Milk** dropped by **260 ml** (plus sugar −30 g, tea powder −6 g, coffee powder −5 g, vadai −3 pieces).
7. Sign in as `owner` to see updated **Sales** (₹337 on a fresh same-day demo) and the **Audit** trail.

### 2. Voice & agent walkthrough (requires cloud keys)

First complete [voice setup](docs/AI_PIPELINE.md#m5-setup), enroll three prompted sentences in **Voice**, then start a shift and use **Counter → Speak**:

| Goal | Example phrase | What happens |
|---|---|---|
| **Multilingual order** | *"Rendu tea, oru coffee, moonu vadai."* | Opens **Verify voice bill** with 2 × Tea, 1 × Coffee, 3 × Vadai (₹74) for manual review. |
| **Correction** | *"Make that two instead."* | Adjusts the last item from the session's recent voice draft (or name the product). |
| **Inventory restock** | *"Add two litres of milk to stock."* | Owner/manager proposes a stock change; review and confirm manually. |
| **New ingredient** | *"Create a new inventory item Cardamom with 200 grams and minimum 50 grams."* | Proposes creating the item for confirmation. |
| **Stock queries** | *"How much milk is left?"* / *"Which products are low on stock?"* | Returns live balance or recipe-checked low-stock status. |
| **Customer credit** | *"One vadai on Kumar's credit."* / *"Check Kumar's credit."* | Owner/manager credit proposal (review before confirm) or balance check. |
| **Sales diagnostics** | *"How did coffee sell today?"* / *"How was my day?"* | Returns live item ranking or shift/branch sales summary. |
| **Policy denial** | *"Send today's revenue report to my email."* | Denied by Cedar, recorded in **Audit**, zero email sent. |
| **Speaker rejection** | Unrelated speaker speaks into Counter mic | Rejected by pyannoteAI; zero STT or agent requests. |

Use **Confirm & speak next** to save/acknowledge the displayed result and reopen the mic. Toggle **Read replies aloud** before speaking for opt-in English **Deepgram Aura-2** readback (sends only a limited server-rendered summary, not the raw transcript or customer identifiers).

For the full judge/demo script including the manual API walkthrough, see [DEMO.md](docs/DEMO.md).

---

## Voice Commands & Provider Configuration

Manual checkout needs **no** cloud keys. To enable voice features, configure private server-side environment files (`backend/.env` for local/dev, `backend/.env.demo` for Docker demo) and restart or recreate the API service.

| Variable | Purpose | Default / Note |
|---|---|---|
| `JWT_SECRET` | Session signing secret (≥ 32 chars) | Generated in memory in Docker if unset |
| `VOICE_ENCRYPTION_KEY` | Base64 32-byte key for AES-GCM voiceprint storage | Keep stable & outside SQLite |
| `PYANNOTE_API_KEY` | Required for cloud enrollment & speaker ID | Enrollment required after setup |
| `PYANNOTE_MATCH_THRESHOLD` | Speaker match cutoff (0–100 scale) | `70` (trial cutoff; validate with speakers) |
| `DEEPGRAM_API_KEY` | Deepgram Nova-3 STT & optional Aura-2 TTS | Server-side only |
| `DEEPGRAM_STT_MODEL` | Speech recognition model | `nova-3` |
| `DEEPGRAM_LANGUAGE` | Recognition language | `en` (try `multi` for multilingual testing) |
| `DEEPGRAM_TTS_MODEL` / `TTS_ENABLED` | Optional spoken replies | `aura-2-thalia-en` / `true` |
| `OPENROUTER_API_KEY` | OpenRouter key for Strands agent | Text-only reasoning |
| `AGENT_MODEL` | Tool-capable OpenRouter model ID | `scaledown/toolcall:free` |
| `TAX_BP` | Tax in basis points (`0` = 0%, `500` = 5%) | `0` |
| `DATABASE_URL` | SQLite database path | `sqlite:///./kural.db` |
| `SESSION_MINUTES` | JWT/session lifetime | `60` |

See [`.env.example`](.env.example) for the complete list and [AI_PIPELINE.md](docs/AI_PIPELINE.md#m5-setup) for key generation and enrollment consent guidelines.

> **About Free mode (off by default):** Counter includes an explicit opt-in Free mode over WebSocket (`/api/v1/voice/dictation`) that skips speaker verification so anyone in mic range can dictate using the signed-in employee's shift permissions. Cedar restricts `channel == "FREE"` to read and proposal actions only—payments, credit entries, and stock deductions still require manual confirmation.

---

## Roles & Cedar Policy Matrix

Policies live under [`backend/policies/`](backend/policies/) (`foundation.cedar`, `operations.cedar`, `agent.cedar`, and `schema.json`) and are validated at server startup.

| Capability | Cashier | Manager | Owner |
|---|:---:|:---:|:---:|
| View products & stock *(shift req. for non-owners)* | Yes | Yes | Yes |
| Create / edit / confirm own-shift drafts | Yes | Yes | Yes |
| Max bill discount | **5%** (`500 bp`) | **15%** (`1500 bp`) | **15%** (`1500 bp`) |
| Own-shift sales | Yes | Yes | Yes |
| Branch sales & credit ledger *(active shift)* | — | Yes | Yes |
| Manage inventory / prepare voice stock changes | Query only | Yes | Yes |
| Record purchases, cancel bills *(owner approval)*, refunds *(step-up, ≤ ₹5,000)* | — | Yes | Yes |
| Manage employees, roles, catalog, recipes, settings | — | — | Yes (confirmed REST) |
| View shop sales & audit trail | — | — | Yes |
| Export reports *(confirmed + password step-up)* | — | — | Yes |
| Manage own voice profile *(confirmed + step-up)* | Yes | Yes | Yes |

Every `ConfirmBill`, `RecordCredit`, `ManageInventory`, `ManageVoice`, and `ExportReport` write requires `channel == "REST"` and explicit manual confirmation.

---

## Local Development (Without Docker)

**Prerequisites:** Python 3.11, [`uv`](https://docs.astral.sh/uv/), Node.js, and [`pnpm`](https://pnpm.io/).

### Backend

```sh
cd backend
uv sync --locked
export JWT_SECRET="$(uv run python -c 'import secrets; print(secrets.token_urlsafe(48))')"
uv run alembic upgrade head
uv run python -m scripts.seed --demo
uv run uvicorn app.main:app --host 127.0.0.1 --workers 1
```

On first seed, you'll be prompted for passwords for `owner`, `manager`, and `cashier` under shop code `kural`. Open **[http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)** for interactive Swagger docs.

### Frontend

In a second terminal:

```sh
cd frontend
pnpm install --frozen-lockfile
pnpm run dev
```

Open the localhost URL printed by Vite. It proxies `/api` to `http://127.0.0.1:8000`.

### Checks & tests

```sh
# Backend
cd backend
uv run pytest -q
uv run ruff check .
uv run ruff format --check .
uv run mypy app --ignore-missing-imports

# Frontend
cd frontend
pnpm run build
pnpm run lint
pnpm exec vitest run
pnpm exec playwright test   # runs against an isolated loopback server (install chromium once if needed)
```

---

## Tech Stack

| Layer | Technologies |
|---|---|
| **Backend** | Python 3.11, FastAPI, SQLAlchemy 2.0, Alembic, SQLite (`BEGIN IMMEDIATE`), Argon2 (`pwdlib`), PyJWT, SlowAPI, structlog, PyAV, RapidFuzz |
| **Authorization** | `cedarpy` 4.12.2 (local schema + policy validation, fail-closed diagnostics handling) |
| **AI & Voice** | Strands Agents 1.70.0 (`strands-agents[cedar,openai]`), OpenAI SDK (OpenRouter), pyannoteAI (voiceprint/identify), Deepgram (Nova-3 STT, Aura-2 TTS), Silero VAD 6.3, Torch/TorchAudio 2.8.0 CPU |
| **Frontend** | React 19, TypeScript, Vite 8, Tailwind CSS v4, shadcn/ui, TanStack (Router, Query, Table, Form), Zustand, Zod, WaveSurfer.js, Recharts, Lucide |
| **Testing & Packaging** | pytest, Ruff, mypy, Vitest, Testing Library, Playwright, Docker Compose (digest-pinned base images, locked `uv.lock` & `pnpm-lock.yaml`) |

---

## Project Structure

```text
Kural/
├── backend/
│   ├── app/              # FastAPI routes, domain services, Cedar, Strands agent, voice adapters
│   ├── migrations/       # Alembic SQLite migrations
│   ├── policies/         # Cedar schema & policy files (foundation, operations, agent)
│   ├── scripts/          # Seeding, Docker startup, calibration, UI test server
│   └── tests/            # Foundation, policy, checkout, credit, agent, voice & inventory tests
├── frontend/
│   ├── e2e/              # Playwright browser tests
│   ├── public/           # Static assets & PCM AudioWorklet (pcm.js)
│   └── src/              # Counter, Voice, Inventory, Credit, Sales, Employees, Audit screens
├── docs/                 # Architecture, API contracts, security, AI pipeline, progress & demo guide
├── demo-video/           # HyperFrames demo video project & dubbing tool
├── compose.yaml          # Loopback Docker Compose profiles (demo & dev)
└── .env.example          # Server-side configuration template
```

---

## Current Status & Honest Limitations

- **Scope:** Designed for a **single laptop and single counter**. Payment methods record declared tender only—no live payment processing and no live email sending (`EMAIL_ENABLED=false`).
- **Voice evidence:** Backend and Playwright automated voice tests run with isolated test doubles. Live synthetic text checks passed on OpenRouter, and individual provider smoke checks passed for pyannoteAI and Deepgram, but **full noisy-shop Tamil/Tanglish microphone evaluation and calibrated biometric thresholds remain open** (see [PROGRESS.md](docs/PROGRESS.md)).
- **Security boundaries:** Local SQLite audit history is not tamper-proof. Session device IDs are server-issued identifiers (no hardware attestation). Cloud voiceprint matching provides **no liveness or synthetic-voice detection**.
- **Session persistence:** Access tokens and in-memory draft selections clear on page reload. If confirmation is interrupted, use **Retry confirmation** in the same tab and check **Sales** before re-entering.

---

## Documentation

| Document | Contents |
|---|---|
| [PRD.md](docs/PRD.md) | Product scope, demo goals, and UX principles |
| [ARCHITECTURE.md](docs/ARCHITECTURE.md) | Modular monolith design and agent tool sequence |
| [SECURITY.md](docs/SECURITY.md) | Trust model, Cedar enforcement, step-up grants, and limits |
| [AI_PIPELINE.md](docs/AI_PIPELINE.md) | Voice setup, pyannoteAI/Deepgram/OpenRouter pipeline, and benchmarks |
| [API_CONTRACTS.md](docs/API_CONTRACTS.md) | REST/WebSocket endpoint contracts and opt-in agent behavior |
| [DATABASE.md](docs/DATABASE.md) | Schema, constraints, and migration details |
| [DEMO.md](docs/DEMO.md) | Live M7, manual API, browser, and credit walkthroughs |
| [DOCKER.md](docs/DOCKER.md) | Compose profiles, credentials, image policy, and offline startup |
| [PROGRESS.md](docs/PROGRESS.md) | Verified milestone results and open live-acceptance items |
| [DECISIONS.md](docs/DECISIONS.md) | Engineering decisions log |
| [MILESTONES.md](docs/MILESTONES.md) | Delivery plan and extended scope |
| [M0.md](docs/M0.md) | Feasibility benchmarks and local probe reproduction |
