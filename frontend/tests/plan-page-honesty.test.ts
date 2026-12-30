import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { linkedAnswers, quickAddress } from "../src/lib/plan/linked-answers";
import { EMPTY_WIZARD } from "../src/lib/wizard/types";

const source = (path: string) => readFileSync(resolve(__dirname, "../src", path), "utf8");

describe("plan header length wording", () => {
  it("computes night-based wording from trip dates instead of day count", async () => {
    const mod = await import("../src/components/product/verdict-header");
    const label = mod.planLengthLabel(6, "2027-02-10", "2027-02-15");
    expect(label).toBe("5-night");
    expect(mod.planLengthLabel(2, "2027-02-10", "2027-02-11")).toBe("1-night");
    expect(mod.planLengthLabel(1, "2027-02-10", "2027-02-10")).toBe("same-day");
    expect(mod.planLengthLabel(5, undefined, undefined)).toBe("5-day");
    expect(mod.planLengthLabel(0, undefined, undefined)).toBeNull();
  });

  it("passes trip dates into VerdictHeader on both plan result views", () => {
    const planResults = source("components/product/plan/plan-results.tsx");
    expect(planResults).toContain("startDate={trip?.start_date}");
    expect(planResults).toContain("endDate={trip?.end_date}");
    const legacyResults = source("components/product/results-view.tsx");
    expect(legacyResults).toContain("startDate={report.trip_spec?.start_date}");
    expect(legacyResults).toContain("endDate={report.trip_spec?.end_date}");
  });
});

describe("small UI honesty and theme fixes", () => {
  it("removes leftover dark: classes from single-theme tabs and badge primitives", () => {
    expect(source("components/ui/badge.tsx")).not.toMatch(/\bdark:/);
    expect(source("components/ui/tabs.tsx")).not.toMatch(/\bdark:/);
  });

  it("shows starting numbers on the first conversation question steppers", () => {
    const control = source("components/product/conversational/trip-essentials-control.tsx");
    expect(control).toContain("value={trip.travelers ?? 1}");
    expect(control).toContain(
      "value={typeof value.date_flexibility_days === \"number\" ? value.date_flexibility_days : 0}",
    );
  });

  it("round-trips origin through URL query params without browser storage", () => {
    const params = new URLSearchParams("quick=1&from=DEL&to=SIN");
    expect(linkedAnswers(params)).toMatchObject({ origin: "DEL" });
    expect(quickAddress({ ...EMPTY_WIZARD, origin: "DEL", destination: "SIN" })).toContain("from=DEL");
    const quickForm = source("components/product/plan/quick-form.tsx");
    expect(quickForm).not.toMatch(/localStorage|sessionStorage/);
  });
});
