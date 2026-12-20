# Kural manual counter

Follow the [root setup](../README.md) and [demo](../docs/DEMO.md) to run Vite against the local FastAPI server. The frontend expects /api/v1 on the same origin. Use pnpm exclusively.

| Check | Command |
|---|---|
| TypeScript and production build | `pnpm run build` |
| ESLint | `pnpm run lint` |
| Isolated component tests | `pnpm exec vitest run` |
| Chromium against temporary FastAPI and SQLite | `pnpm exec playwright test` |
