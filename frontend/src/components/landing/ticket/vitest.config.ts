import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

/**
 * Runs only the ticket tests, which live beside the component. The repo's own vitest.config.ts
 * includes just `tests/**`, so these are run explicitly:
 *   npx vitest run --config src/components/landing/ticket/vitest.config.ts
 */
const root = fileURLToPath(new URL("../../../../", import.meta.url));

export default defineConfig({
  root,
  resolve: { alias: { "@": fileURLToPath(new URL("../../../", import.meta.url)) } },
  test: { include: ["src/components/landing/ticket/__tests__/**/*.test.{ts,tsx}"] },
});
