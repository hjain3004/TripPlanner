import { describe, expect, it } from "vitest";
import { cardLabel, payWith } from "@/lib/plan/card-names";

describe("how to pay for one thing in a plan", () => {
  it("names the card that was picked", () => {
    expect(payWith("hdfc-infinia")).toBe("Use HDFC Infinia here");
  });

  it("says any way of paying is fine when no card was picked", () => {
    expect(payWith("cash_only")).toBe("Pay with cash or any card");
    expect(cardLabel("cash_only")).toBe("Cash or any card");
  });

  it.each([
    ["enbd-visa-infinite", "Emirates NBD Visa Infinite"],
    ["fab-elite", "FAB Elite"],
    ["fab-gems-world", "FAB GEMS World"],
    ["hsbc-ae-live-plus", "HSBC Live Plus"],
    ["au-zenith", "AU Zenith"],
    ["icici-hpcl-coral", "ICICI HPCL Coral"],
    ["kotak-indigo-xl", "Kotak Indigo XL"],
    ["sc-ultimate", "Standard Chartered Ultimate"],
  ])("writes the bank's name properly for %s", (id, name) => {
    expect(cardLabel(id)).toBe(name);
  });
});
