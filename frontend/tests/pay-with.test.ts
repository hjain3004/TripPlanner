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
    ["bofa-premium-rewards-elite", "Bank of America Premium Rewards Elite"],
    ["bofa-air-france-klm", "Bank of America Air France KLM"],
    ["citi-aadvantage-mileup", "Citi AAdvantage MileUp"],
    ["citi-att-points-plus", "Citi AT&T Points Plus"],
    ["capital-one-ventureone", "Capital One VentureOne"],
    ["capital-one-quicksilverone", "Capital One QuicksilverOne"],
    ["discover-it-miles", "Discover it Miles"],
    ["amex-us-delta-gold", "Amex Delta Gold"],
    ["amex-us-platinum", "Amex Platinum (US)"],
    ["amex-platinum-travel-in", "Amex Platinum Travel (India)"],
    ["adcb-365-cashback", "ADCB 365 Cashback"],
    ["indusind-avios-visa-infinite", "IndusInd Avios Visa Infinite"],
    ["kotak-air-plus", "Kotak Air+"],
  ])("writes the bank's name properly for %s", (id, name) => {
    expect(cardLabel(id)).toBe(name);
  });
});
