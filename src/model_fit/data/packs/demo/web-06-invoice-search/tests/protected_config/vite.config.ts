import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

export default defineConfig({
  root: "web",
  plugins: [react()],
  build: { outDir: "../dist/web", emptyOutDir: true },
  server: { proxy: { "/api": "http://localhost:4000" } },
  test: {
    root: ".",
    globals: true,
    projects: [
      {
        extends: true,
        test: { name: "server", include: ["tests/server/**/*.test.ts"], environment: "node" },
      },
      {
        extends: true,
        test: { name: "web", include: ["tests/web/**/*.test.{ts,tsx}"], environment: "jsdom" },
      },
    ],
  },
});
