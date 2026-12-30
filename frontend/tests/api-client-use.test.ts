import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const src = path.resolve(__dirname, "../src");
const screens = readdirSync(src, { recursive: true, encoding: "utf8" }).filter((file) => /^(app|components)\/.*\.tsx?$/.test(file));

describe("requests from the screens", () => {
  it("go through the shared client, which sends the sign-in and its CSRF token", () => {
    const direct = screens.filter((file) => /NEXT_PUBLIC_API_BASE_URL/.test(readFileSync(path.join(src, file), "utf8")));
    expect(direct).toEqual([]);
  });
});
