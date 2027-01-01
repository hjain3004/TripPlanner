import { describe, expect, it } from "vitest";
import { frontendApiHost } from "@/lib/auth/clerk";

describe("frontendApiHost", () => {
  it("reads the host a live key names", () => {
    expect(frontendApiHost(`pk_live_${btoa("clerk.cardinerary.app$")}`)).toBe("clerk.cardinerary.app");
  });
  it("reads a development key", () => {
    expect(frontendApiHost(`pk_test_${btoa("fit-owl-12.clerk.accounts.dev$")}`)).toBe("fit-owl-12.clerk.accounts.dev");
  });
  it("refuses anything else", () => {
    expect(frontendApiHost("sk_live_abc")).toBeNull();
    expect(frontendApiHost(`pk_live_${btoa("evil.example/path$")}`)).toBeNull();
    expect(frontendApiHost(`pk_live_${btoa("no-dollar")}`)).toBeNull();
    expect(frontendApiHost("pk_live_%%%")).toBeNull();
  });
});
