import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { startingAnswer } from "../src/components/product/conversational/kept-answers";
import { basicsFromAnswer } from "../src/components/product/conversational/trip-essentials-control";
import type { StructuredAnswerValue } from "../src/components/product/conversational/conversational-types";
import { answersFromLink, linkIdentity, quickAddress, withLeaving } from "../src/lib/plan/linked-answers";
import { EMPTY_WIZARD, type WizardData } from "../src/lib/wizard/types";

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

  it("starts the first question with one traveler as a real answer, not only a number on screen", () => {
    expect(startingAnswer("trip_essentials")).toEqual({ travelers: 1 });
    expect(basicsFromAnswer(startingAnswer("trip_essentials") as StructuredAnswerValue).travelers).toBe(1);
    expect(startingAnswer("purpose_and_party")).toBeNull();
  });
});

describe("a link into the quick form", () => {
  const place = (code: string, name: string) => ({ code, name, country_code: null, airports: [], available: true, prices_available: true });
  const options = { origins: [place("DEL", "Delhi"), place("BOM", "Mumbai")], destinations: [place("SIN", "Singapore"), place("PAR", "Paris")] };
  const fill = (wizard: WizardData, link: string, first = true) => answersFromLink(wizard, new URLSearchParams(link), options, first);

  it("brings the departure city back after a refresh", () => {
    expect(quickAddress({ ...EMPTY_WIZARD, origin: "DEL", destination: "SIN" })).toBe("/plan?quick=1&leaving=DEL&to=SIN");
    expect(fill(EMPTY_WIZARD, "quick=1&leaving=DEL")).toMatchObject({ origin: "DEL" });
    expect(fill(EMPTY_WIZARD, "quick=1&leaving=nowhere&to=SIN")).toMatchObject({ origin: "", destination: "SIN" });
  });

  it("leaves from= to the film whose last picture stays behind the form", () => {
    expect(withLeaving("quick=1&to=SIN&from=singapore-sunrise", "DEL")).toBe("quick=1&to=SIN&from=singapore-sunrise&leaving=DEL");
    expect(withLeaving("quick=1&leaving=DEL", "")).toBe("quick=1");
    expect(fill(EMPTY_WIZARD, "quick=1&from=DEL")).toBeNull();
  });

  it("is the same link after the visitor picks a departure city", () => {
    const link = "quick=1&to=SIN&spend=luxury";
    expect(linkIdentity(withLeaving(link, "DEL"))).toBe(linkIdentity(link));
    expect(linkIdentity("quick=1&to=PAR")).not.toBe(linkIdentity("quick=1&to=SIN"));
  });

  it("follows a new link, and leaves a form filled in before alone", () => {
    const filled = { ...EMPTY_WIZARD, origin: "BOM", destination: "SIN" };
    expect(fill(filled, "quick=1&to=PAR", false)).toMatchObject({ origin: "BOM", destination: "PAR" });
    expect(fill({ ...EMPTY_WIZARD, destination: "SIN", budgetStyle: "budget" }, "quick=1&to=SIN&spend=luxury")).toBeNull();
  });
});
