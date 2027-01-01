import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: ".",
  // The D1 live-stack smoke needs the Compose stack; it has its own config and runner.
  testIgnore: "**/d1-live-stack-smoke.spec.ts",
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: 0,
  workers: 1,
  reporter: "list",
  use: {
    baseURL: "http://localhost:3000",
    // Lets a container with its own Chromium run the suite without downloading another one.
    launchOptions: process.env.PLAYWRIGHT_CHROMIUM_PATH ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_PATH } : {},
  },
  projects: [
    {
      name: "chromium",
      use: { browserName: "chromium", viewport: { width: 1440, height: 900 }, baseURL: "http://localhost:3000" },
    },
    {
      name: "mobile",
      use: { browserName: "chromium", viewport: { width: 390, height: 844 }, baseURL: "http://localhost:3000" },
    },
    {
      name: "tablet",
      use: { browserName: "chromium", viewport: { width: 768, height: 1024 }, baseURL: "http://localhost:3000" },
    },
    {
      name: "reduced-motion",
      use: {
        browserName: "chromium",
        viewport: { width: 1440, height: 900 },
        baseURL: "http://localhost:3000",
        contextOptions: { reducedMotion: "reduce" },
      },
    },
  ],
  webServer: {
    command: "npm run build && npm run start",
    port: 3000,
    cwd: "..",
    // Invented answers are for tests only; the live-integration specs ask for "live" themselves.
    env: { NEXT_PUBLIC_API_MODE: process.env.NEXT_PUBLIC_API_MODE ?? "mock" },
    reuseExistingServer: !process.env.CI,
  },
});
