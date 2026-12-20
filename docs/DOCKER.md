# Running Kural with Docker Compose

Use Docker Engine with BuildKit and Compose 2.24+ on Linux x86-64. Run these commands from the project root. The first build needs internet and several GB of disk for CPU Torch and the frontend build. Both profiles bind only to loopback.

## Panel demo

~~~sh
docker compose --profile demo up --build -d --wait
~~~

Open http://127.0.0.1:8080 and use shop code **kural**. The synthetic users **owner**, **manager** and **cashier** initially share **Kural-Panel-74**. Keep this local demo off public networks. To choose your own password set KURAL_DEMO_PASSWORD in the shell before the first launch (10–128 characters). Later starts preserve accounts and orders.

Start a shift as owner and open Sales. On first launch four synthetic orders total ₹263 with Cash, UPI and Card receipts. Inspect Inventory for ten menu products' ingredients, low Bajji stock and recipe deductions. Audit includes the authorized sales. A new cashier shift shows only its own sales. Sell two teas, one coffee and three vadai for ₹74. Verify the owner total rises to ₹337 on a fresh same-day demo. Payment methods are records only.

The first launch populates an empty database through the regular authenticated checkout services. Daily totals are based on the original seed date in India. For a fresh dataset on panel day, stop the previous demo and use a new project name, for example `docker compose -p kural-panel-day --profile demo up --build -d --wait`. Use that same -p value for subsequent commands. This leaves existing data intact.

## Development

~~~sh
docker compose --profile dev up --build -d --wait
docker compose --profile dev exec dev-api uv run --no-sync python -m scripts.seed --demo
~~~

The development database starts empty. The optional seed prompts for passwords and adds the catalog without completed sales. Alternatively register a shop at http://127.0.0.1:8000/docs. Open http://127.0.0.1:5173 for the Vite frontend. The API reloads Python under app and scripts. Vite watches frontend source. Restart the API for policy changes and rebuild for dependency changes. Dev and demo have separate database and model volumes. Override KURAL_DEV_PORT, KURAL_API_PORT or KURAL_DEMO_PORT for port conflicts.

## Image policy and offline rehearsal

All services use locally built Kural tags with `pull_policy: build`. No registry is expected to publish Kural. Dockerfiles pin official Python, Node and Nginx images and the Astral uv and pnpm publisher images by digest. BuildKit fetches missing base images. `build.pull: false` permits cached layers. For a registry refresh use `docker compose --profile demo build --pull`. Updating a pinned version requires reviewing and changing its digest. Python packages use uv.lock, PyPI and the explicit CPU Torch index. Frontend packages use pnpm-lock.yaml and a frozen install.

After a successful build, restart for a manual demo without rebuilding or pulling:

~~~sh
docker compose --profile demo up --no-build --pull never -d --wait
docker compose --profile demo ps
docker compose --profile demo down
~~~

Use the matching profile for dev. Plain down preserves named volumes. Avoid down -v when retaining shop data. Do not share rendered Compose configuration or container inspection output because they can include backend secrets.

## Optional voice configuration

Manual billing requires no API key. The API loads optional backend/.env for dev and backend/.env.demo for demo. The latter deliberately does not inherit developer credentials. Set a private demo password before using paid provider keys. Configure a stable JWT_SECRET to retain valid sessions across restarts, otherwise startup creates a fresh in-memory signing secret. Compose always selects the profile database and model paths. The demo uses zero tax.

Follow [voice setup](AI_PIPELINE.md#m5-setup) for encryption, calibrated thresholds, Smallest AI and OpenRouter settings. To prime the pinned ECAPA weights once in the demo model volume without sending audio, run:

~~~sh
docker compose --profile demo exec demo-api uv run --no-sync python -c 'from app.core import Settings; from app.audio import Speaker; from pathlib import Path; s=Settings(); Speaker(s.speaker_model_id, Path(s.model_dir)/"ecapa", s.cpu_threads, s.speaker_model_revision, online=True)'
~~~

Use dev and dev-api for development. Recreate the service after env file changes. Local inference uses the persistent cache. Cloud commands still require internet and a consenting speaker. Voice profiles and recordings are never seeded.
