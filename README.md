# Kural · Voice checkout for small shops

**Winter Hacks 2026** · Built for a single laptop at a busy tea stall.

> “Rendu tea, oru coffee, moonu vadai.”<br>
> Two teas, one coffee, three vadai. **₹74.**

A cashier hears an order in a mix of Tamil and English while serving the next customer. Kural turns the spoken order into a bill the cashier can check. The shop’s catalog supplies the prices, Cedar checks the cashier’s permissions, and the cashier decides when to record the sale.

**The same counter works without cloud access.** If the microphone fails or the network drops, staff can finish the order manually.

[Run the demo](#run-the-demo) · [Try voice](#try-voice) · [How it works](#how-it-works) · [AWS setup](#aws-setup) · [Evidence and limits](#evidence-and-limits) · [Local development](#local-development)

## Run the demo

The seeded Docker demo needs **no cloud credentials**. The first build needs internet access and several GB of disk space. Use Docker Engine with BuildKit and Compose 2.24+ on Linux x86-64. From the repository root, run

```sh
docker compose --profile demo up --build -d --wait
```

Open **[Kural at 127.0.0.1:8080](http://127.0.0.1:8080)**. These synthetic accounts are for local judging only.

| Shop code | Username | Initial password |
|---|---|---|
| `kural` | `cashier`, `manager` or `owner` | `Kural-Panel-74` |

### Judge walkthrough

1. **Start a shift.** Sign in as `cashier`, select **Start shift**, and note the milk balance in **Inventory**.
2. **Build the order.** In **Counter**, press `/` and search for `chai` to find Tea. Press `Escape` to clear the search. Add the following quantities.

   | Item | Quantity | Unit price | Line total |
   |---|---:|---:|---:|
   | Tea | 2 | ₹12 | ₹24 |
   | Coffee | 1 | ₹20 | ₹20 |
   | Vadai | 3 | ₹10 | ₹30 |
   | **Total** | | | **₹74** |

3. **Test the permission boundary.** Enter a 6% discount and select **Apply**. Cedar denies it because a cashier can discount up to 5%. The bill stays at ₹74.
4. **Confirm once.** Set the discount to 0%, choose **Cash**, and select **Review bill**. Inventory stays unchanged until you select **Confirm bill**. Open the printable receipt.
5. **Check the result.** Milk drops by 260 ml and Vadai by 3 pieces. Sign in as `owner` to inspect **Audit** and **Sales**. On a fresh same-day demo, four receipts totaling ₹263 become **five receipts totaling ₹337**.

The demo preserves orders across restarts. Stop it with `docker compose --profile demo down`. For an offline restart after the first build, use `docker compose --profile demo up --no-build --pull never -d --wait`. See the [Docker guide](docs/DOCKER.md) for a fresh dataset, custom ports and the development profile.

## Try voice

Complete [provider setup](#aws-setup) first. With the speaker’s consent, open **Voice**, record the three prompted sentences and confirm enrollment with the account password. Start a shift, open **Counter → Speak**, and pause after speaking or stop the recording manually.

| Say | What to check |
|---|---|
| “Rendu tea, oru coffee, moonu vadai.” | Compare the transcript and **Verify voice bill** with the ₹74 order above. Correct any mistakes before confirming. |
| “How much milk is left?” | Compare the answer with the branch balance in **Inventory**. |
| “Add two litres of milk to stock.” | As a manager or owner, review the proposed adjustment before committing it. |
| “Check Kumar’s credit.” | As a manager or owner, look up an existing branch customer. Use a name from your ledger. |
| “Send today’s revenue report to my email.” | As a cashier, check the denial in the owner’s audit trail. No email is sent. |

Turn on **Read replies aloud** to hear a short English summary. **Confirm & speak next** reopens the microphone for the next order. See the [full demo script](docs/DEMO.md) for speaker rejection, credit and API walkthroughs.

## How it works

```mermaid
flowchart TD
    Voice["Verified voice order"] --> Identify["pyannoteAI speaker check"]
    Identify -->|Match and Cedar approval| STT["Amazon Transcribe Streaming or Deepgram Nova-3"]
    Identify -->|No match| Stop["Stop before transcription"]
    STT -->|Final transcript| Agent["Strands Agents in FastAPI"]
    Agent <-->|Text and tool calls| Model["OpenRouter"]
    Agent -->|Typed proposal| Policy["Local Cedar policy checks"]
    Manual["Manual entry"] --> Policy
    Policy -->|Allowed order| Draft["Priced draft for review"]
    Draft -.->|Optional summary| Speech["Amazon Polly or Deepgram Aura-2"]
    Draft -->|Cashier confirms| Check["Recheck permissions, prices and stock"]
    Check -->|Valid| Sale[("SQLite sale, tender and stock movements")]
    Sale --> Receipt["Printable receipt and sales report"]
```

### What the AI can do

**Strands Agents** runs inside the Python backend. It can propose bill edits, prepare stock and credit changes, and query shop data. The model has no tool to confirm payment, set a product price or change an employee’s role.

**Cedar** evaluates server-side identity, branch, shift, role and request channel. Missing authorization context or policy errors deny access. A denied request leaves an audit record. The [policies](backend/policies/) are available for inspection.

| Capability | Cashier | Manager | Owner |
|---|---|---|---|
| Take orders and check stock during a shift | Yes | Yes | Yes |
| Maximum bill discount | 5% | 15% | 15% |
| Manage inventory and branch credit | No | Yes | Yes |
| Manage employees and inspect shop audit history | No | No | Yes |

**SQLite** records the confirmed bill, tender and recipe-based stock deductions in one transaction. Retrying the same confirmation with the same idempotency key returns the original result. The [checkout tests](backend/tests/test_checkout.py) cover duplicate confirmation and competing sales.

### Where speech goes

- **Verified mode** uses local audio checks and pyannoteAI for enrollment and speaker identification. The backend encrypts the stored voice profile. Only accepted, authorized commands reach transcription. Interim captions stay out of the agent.
- **Free mode** is off by default. It skips speaker identification and streams microphone audio to the selected transcription service. Anyone in range can request actions with the signed-in employee’s permissions. Obtain consent before recording.
- **Spoken replies** send a server-generated summary of an authorized result to the selected speech service. The summary excludes the raw transcript and customer identifiers. A playback failure leaves the order intact.

## AWS setup

Choose recognition and readback independently. **Amazon Transcribe Streaming** handles 16 kHz mono audio. **Amazon Polly** returns MP3 readbacks. Both settings default to Deepgram, and Kural never switches providers automatically.

For Docker demo use `backend/.env.demo`. For local development use `backend/.env`. Keep both private. If you plan to use paid credentials, set a private `KURAL_DEMO_PASSWORD` in your shell before the first launch. Existing demo accounts retain their original passwords.

```dotenv
STT_PROVIDER=aws
AWS_REGION=ap-south-1
AWS_TRANSCRIBE_LANGUAGE_CODE=en-IN
TTS_PROVIDER=aws
AWS_POLLY_VOICE_ID=Aditi
AWS_POLLY_ENGINE=standard
TTS_ENABLED=true
```

1. Supply AWS credentials to the **backend runtime** through its role or environment. Grant `transcribe:StartStreamTranscription` for recognition and `polly:SynthesizeSpeech` for readback. Live requests can incur charges.
2. For verified orders, set `PYANNOTE_API_KEY` and a stable `VOICE_ENCRYPTION_KEY`. For agent interpretation, set `OPENROUTER_API_KEY` and choose a tool-capable `AGENT_MODEL`. See [key generation and enrollment](docs/AI_PIPELINE.md#m5-setup) and the [configuration template](.env.example).
3. Restart the local backend or rerun the Docker demo command to recreate the service. Check the provider names shown on **Counter** before recording.

For Deepgram, set either provider to `deepgram` and supply `DEEPGRAM_API_KEY`. The defaults are Nova-3 for recognition and Aura-2 for replies. To disable readback, set `TTS_ENABLED=false`.

## Evidence and limits

| Area | What has been verified |
|---|---|
| Voice and agent regression tests | 61 passed and 2 skipped in the [recorded run](docs/PROGRESS.md). The [eight AWS tests](backend/tests/test_aws_speech.py) use simulated responses. Live AWS recognition and playback remain unverified. |
| Language support | The catalog includes Tamil and Tanglish aliases. The sample AWS configuration uses Indian English. Noisy-shop Tamil and Tanglish accuracy still needs measurement with consenting speakers. |
| Speaker checks | The match threshold needs calibration. Voice matching provides no liveness or synthetic-voice detection. |
| Payments and records | Cash, UPI, card and credit are recorded locally. The demo moves no real money and sends no live email. Local audit history is not tamper-proof. |

The backend targets Python 3.11 and uses the [deprecated Amazon Transcribe streaming client](https://github.com/awslabs/amazon-transcribe-streaming-sdk). Revisit the client when upgrading to Python 3.12 or later.

## Local development

Use Python 3.11, uv, Node.js and pnpm. The local seed prompts for employee passwords and creates the catalog. The four sample receipts are specific to the Docker demo.

**Terminal 1 · FastAPI and SQLite**

```sh
cd backend
uv sync --locked
export JWT_SECRET="$(uv run python -c 'import secrets; print(secrets.token_urlsafe(48))')"
uv run alembic upgrade head
uv run python -m scripts.seed --demo
uv run uvicorn app.main:app --host 127.0.0.1 --workers 1
```

**Terminal 2 · React and TypeScript**

```sh
cd frontend
pnpm install --frozen-lockfile
pnpm run dev
```

Open the address printed by Vite. It proxies `/api` to the backend. Explore the [interactive API docs](http://127.0.0.1:8000/docs).

### Run checks

From the repository root, run each group in its own directory.

```sh
(
  cd backend &&
  uv run pytest -q &&
  uv run ruff check . &&
  uv run ruff format --check . &&
  uv run mypy app --ignore-missing-imports
)
(
  cd frontend &&
  pnpm run build &&
  pnpm run lint &&
  pnpm exec vitest run &&
  pnpm exec playwright test
)
```

### Explore the repository

| Area | Code and documentation |
|---|---|
| Product and demo | [Product scope](docs/PRD.md) · [Demo script](docs/DEMO.md) · [Docker](docs/DOCKER.md) |
| Implementation | [React screens](frontend/src/) · [Backend services](backend/app/) · [Architecture](docs/ARCHITECTURE.md) · [API contracts](docs/API_CONTRACTS.md) · [Database](docs/DATABASE.md) |
| Voice and authorization | [AI pipeline](docs/AI_PIPELINE.md) · [Security model](docs/SECURITY.md) · [Cedar policies](backend/policies/) |
| Engineering evidence | [Tests](backend/tests/) · [Progress](docs/PROGRESS.md) · [Decisions](docs/DECISIONS.md) · [Milestones](docs/MILESTONES.md) · [Feasibility](docs/M0.md) |
