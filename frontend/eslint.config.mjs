import { defineConfig, globalIgnores } from "eslint/config";
import nextVitals from "eslint-config-next/core-web-vitals";
import nextTs from "eslint-config-next/typescript";

const eslintConfig = defineConfig([
  ...nextVitals,
  ...nextTs,
  // Override default ignores of eslint-config-next.
  globalIgnores([
    // Default ignores of eslint-config-next:
    ".next/**",
    "out/**",
    "build/**",
    "next-env.d.ts",
  ]),
  // Generated API client — do not edit by hand or lint.
  { ignores: ["src/lib/api/generated/**"] },
  // MapLibre's own worker, copied unchanged from the package. Not ours to lint.
  { ignores: ["public/maplibre/**"] },
]);

export default eslintConfig;
