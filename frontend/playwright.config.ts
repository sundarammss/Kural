import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./e2e",
  workers: 1,
  timeout: 60000,
  use: {
    baseURL: "http://127.0.0.1:15173",
    viewport: { width: 1360, height: 870 },
    screenshot: "only-on-failure",
  },
  webServer: [
    {
      command: "uv run --directory ../backend python -m scripts.ui_test_server",
      url: "http://127.0.0.1:18761/openapi.json",
      timeout: 90000,
      stdout: "ignore",
    },
    {
      command: "pnpm exec vite --host 127.0.0.1 --port 15173 --strictPort",
      env: { KURAL_API: "http://127.0.0.1:18761" },
      url: "http://127.0.0.1:15173",
      timeout: 90000,
    },
  ],
});
