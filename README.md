# Kural · Winter Hacks

## Docker Compose

Run `docker compose --profile demo up --build -d --wait` for the [panel demo](http://127.0.0.1:8080). Sign in with shop **kural**, username **owner** and password **Kural-Panel-74**. Start a shift and open Sales for four sample receipts. For development run `docker compose --profile dev up --build -d --wait` and open [Vite](http://127.0.0.1:5173). See [Docker setup](docs/DOCKER.md) for developer seeding, credentials, image policy and offline startup.

**Manual POS and local voice checks are available.** See [voice setup](docs/AI_PIPELINE.md#m5-setup) for calibration, recording and the optional cloud transcription path. Sign in, start a shift, sell items and print a receipt without cloud credentials. [Progress](docs/PROGRESS.md) lists the remaining voice work.

Tea stall staff need a quick way to enter multilingual orders while keeping sales, stock and employee permissions consistent. Kural will support manual checkout and push-to-talk English, Tamil and Tanglish orders. The first release targets one laptop and one counter.

Local CPU inference checks speech and speaker identity. Smallest AI Pulse transcribes verified command audio. OpenRouter handles agent reasoning over text. Both cloud features require internet access and separate backend credentials. AWS open-source Strands Agents proposes typed operations and local Cedar governs every protected service. No AWS account required. See [architecture](docs/ARCHITECTURE.md), [security limitations](docs/SECURITY.md) and [model evaluation](docs/AI_PIPELINE.md).

## Local setup on Arch Linux

Use uv with Python 3.11 and pnpm with Node. Existing dependencies can be synchronized in their respective directories using `uv sync --locked` and `pnpm install --frozen-lockfile`. Review [version decisions](docs/DECISIONS.md) before changing dependencies.

## Run the backend

From backend, use a private backend/.env with JWT_SECRET set to a random secret of at least 32 characters. Alternatively run these commands in one Bash session to keep a temporary secret in memory. Replacing the secret invalidates existing tokens.

~~~sh
cd backend
uv sync --locked
export JWT_SECRET="$(uv run python -c 'import secrets; print(secrets.token_urlsafe(48))')"
uv run alembic upgrade head
uv run python -m scripts.seed --demo
uv run uvicorn app.main:app --host 127.0.0.1 --workers 1
~~~

The seed prompts for passwords for owner, manager and cashier on first run. Use shop code kural. It creates ten products, aliases, recipes and opening stock. Rerun after upgrading an M1 or M2 demo database to populate an empty catalog. Skip it to register your own shop. Use http://127.0.0.1:8000/docs to log in, paste the returned token in Authorize, start a shift and check /api/v1/auth/me. As owner, inspect GET /api/v1/audit after a cashier tries to list employees. See [contracts](docs/API_CONTRACTS.md). The default database is backend/kural.db. DATABASE_URL and SESSION_MINUTES are configurable. No cloud credentials or model downloads are needed for the API.

Run backend checks with `uv run pytest -q`, `uv run ruff check .`, `uv run ruff format --check .` and `uv run mypy app --ignore-missing-imports`. For public fixtures and first-time model downloads follow [M0](docs/M0.md).

## Checkout demo

The frontend still contains the Vite starter. From frontend use `pnpm run dev` for the starter and `pnpm run build` for its build. The planned [demo](docs/DEMO.md) enrolls a cashier, sells ₹74, checks stock and demonstrates a rejected speaker and denied export. Payment methods record tender only. Use the [manual API walkthrough](docs/DEMO.md) today.

[Requirements](docs/PRD.md) · [Database](docs/DATABASE.md) · [Milestones](docs/MILESTONES.md) · [Decisions](docs/DECISIONS.md)
## Run the frontend

Leave the backend running on port 8000. In another terminal from the project root run the following.

~~~sh
cd frontend
pnpm install --frozen-lockfile
pnpm run dev
~~~

Open the localhost URL printed by Vite. Use shop code kural, a seeded username and its password. Choose Start shift. The dev server proxies /api to the local backend. The static build requires an equivalent same-origin reverse proxy. Never put provider keys in frontend environment variables.

Follow the [manual POS walkthrough](docs/DEMO.md) for the ₹74 sale. The UI records tender only. A page reload discards the in-memory token and draft selection. If confirmation is interrupted, use Retry confirmation in the same tab. Check sales before re-entering an uncertain transaction.

From frontend run `pnpm run build` for TypeScript and Vite, `pnpm run lint`, `pnpm exec vitest run` and `pnpm exec playwright test`. If Chromium is missing use `pnpm exec playwright install chromium`. Playwright starts a separate loopback API and Vite server on ports 18761 and 15173 with a temporary SQLite database. It requires the backend environment and has no dependency on cloud services.

[Requirements](docs/PRD.md) · [Database](docs/DATABASE.md) · [Milestones](docs/MILESTONES.md) · [Decisions](docs/DECISIONS.md)

## Voice providers

Set SMALLEST_API_KEY in private backend/.env for transcription. SMALLEST_MODEL defaults to pulse and SMALLEST_LANGUAGE defaults to en. Keep OPENROUTER_API_KEY and AGENT_MODEL for the Strands agent. The old STT_MODEL and STT_PATH settings are ignored. Restart the backend after changing settings. Speaker enrollment and verification run locally. See [voice setup](docs/AI_PIPELINE.md#m5-setup) for the separate profile key and calibrated thresholds.

## Agent draft checks

The voice API supports opt-in Strands interpretation after local speaker verification. In Counter choose Speak, record a phrase and select Verify and run command. Review the transcript, authorization result and draft. Choose Back to bill and confirm payment manually. The separate Voice screen retains transcription-only testing. See [agent verification](docs/AI_PIPELINE.md#m6-agent-verification) for offline tests and the credentialed ₹74 acceptance check, and [API details](docs/API_CONTRACTS.md#m6-agent-opt-in) for correction and authorization behavior.
