import react from "@vitejs/plugin-react";
import tailwind from "@tailwindcss/vite";
import { defineConfig } from "vitest/config";
import { fileURLToPath } from "node:url";
export default defineConfig({
  plugins: [react(), tailwind()],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  server: {
    proxy: {
      "/api": {
        target: process.env.KURAL_API || "http://127.0.0.1:8000",
        ws: true,
      },
    },
  },
  test: { environment: "jsdom", include: ["src/**/*.test.tsx"] },
});
