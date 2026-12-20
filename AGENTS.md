# Kural contributor guide

Planning is complete only when scope, risks and acceptance checks are recorded. Wait for explicit implementation instructions before changing the app.

- Read docs/DECISIONS.md and docs/MILESTONES.md first. Keep progress and evidence current.
- Inspect manifests, installed sources and lockfiles before changes. Use Context7 outside the sandbox for library questions via pnpm dlx ctx7@latest library then docs with the returned ID. Limit to three commands per question. Check official references against installed APIs. Never include secrets.
- Backend uses uv add, uv add --dev, uv sync and uv run exclusively. Keep Python 3.11 and explicit Torch CPU sources. Frontend uses pnpm add, pnpm add -D, pnpm exec and pnpm dlx. Preserve both locks.
- Keep domain services independent of routes and Strands. Test negative paths and concurrent writes with real SQLite and Cedar. Separate doubles from live model results.
- Follow the revised OpenRouter plan. Never upload enrollment samples, rejected commands or embeddings. Keep keys server-side. No live mail or real payments. Review staged files for private data.
