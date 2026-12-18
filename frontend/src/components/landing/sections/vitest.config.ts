import path from "node:path";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

const sectionsDir = path.dirname(fileURLToPath(import.meta.url));
const frontendRoot = path.resolve(sectionsDir, "../../../..");

export default defineConfig({
  resolve: {
    alias: {
      "@": path.join(frontendRoot, "src"),
    },
  },
  test: {
    root: frontendRoot,
    include: ["src/components/landing/sections/**/*.test.ts"],
  },
});
