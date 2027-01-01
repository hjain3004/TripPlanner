import { readFileSync } from "node:fs";
import path from "node:path";
import { defineConfig } from "vitest/config";

/** `make test-world` leaves out the older tests that use one of the ten prepared cities. */
const olderTests = () =>
  readFileSync(path.resolve(__dirname, "../backend/evals/tests_on_the_ten_cities.txt"), "utf8")
    .split("\n")
    .filter((line) => line.startsWith("frontend/tests/"))
    .map((line) => line.replace("frontend/", ""));

export default defineConfig({
  resolve: { alias: { "@": path.resolve(__dirname, "src") } },
  test: {
    include: ["tests/**/*.test.ts"],
    exclude: process.env.TRIPWISE_EXCLUDE_PREPARED_CITIES === "1" ? olderTests() : [],
  },
});
