import { describe, expect, it } from "vitest";
import { airportName, routeIn, withAirportCodes } from "@/lib/advisor/airports";
import { expiryMonths, readAnswer, unverified } from "@/lib/advisor/answers";
import { rupeesToMinor, wholeNumber } from "@/lib/advisor/form";
import { plainNote, programName, sourceName } from "@/lib/advisor/names";
import type { AdvisorAskResponse, PlanOptionsOut } from "@/lib/api";
import recorded from "@/mocks/areas/advisor-fixture.json";

const audit = recorded.audit as AdvisorAskResponse;
const roadmap = recorded.roadmap as AdvisorAskResponse;
const notes = [recorded.business, recorded.economy].flatMap((answer) => answer.deal_result.deals.flatMap((deal) => deal.gotchas));

describe("places in a question", () => {
  it("sends airport codes for the cities people write", () => {
    expect(withAirportCodes("Can I fly New Delhi to london in business?")).toBe("Can I fly DEL to LHR in business?");
    expect(withAirportCodes("Mumbai to New York JFK")).toBe("BOM to JFK");
  });

  it("finds the route and its direction", () => {
    expect(routeIn("Delhi to London on points")).toEqual({ origin: "DEL", destination: "LHR" });
    expect(routeIn("fly to Singapore from Delhi")).toEqual({ origin: "DEL", destination: "SIN" });
    expect(routeIn("del to sin")).toEqual({ origin: "DEL", destination: "SIN" });
  });

  it("finds nothing when a place is missing or unknown", () => {
    expect(routeIn("Which card for dining?")).toBeNull();
    expect(routeIn("Delhi to Delhi")).toBeNull();
    expect(routeIn("Can I fly to London?")).toBeNull();
  });
});

describe("reading an answer", () => {
  it("never shows the server's own route for a question without one", () => {
    expect(readAnswer("hello", roadmap, true)).toEqual({ kind: "unclear" });
  });

  it("takes the route from the question and the cabin from the server", () => {
    expect(readAnswer("Delhi to London in business", roadmap, true)).toMatchObject({ kind: "flight", route: { origin: "DEL", destination: "LHR" }, cabin: "business" });
  });

  it("asks for cards before it judges them", () => {
    expect(readAnswer("Which partners?", audit, false)).toEqual({ kind: "needs-cards" });
    expect(readAnswer("Which partners?", audit, true)).toMatchObject({ kind: "wallet" });
  });

  it("asks for real prices instead of showing placeholder hotel numbers", () => {
    expect(readAnswer("Is Hilton better in cash?", { ...roadmap, intent_kind: "hotel_arbitrage" }, true)).toEqual({ kind: "hotel", hotel: "hilton-honors" });
  });

  it("treats a result it does not recognise as unclear", () => {
    expect(readAnswer("x", { ...audit, computed_result: { evaluations: "none" } }, true)).toEqual({ kind: "unclear" });
    expect(readAnswer("x", { ...audit, intent_kind: "reverse_engineer" }, true)).toEqual({ kind: "unclear" });
  });

  it("reads the unverified flag and the expiry", () => {
    expect(unverified(audit.provenance_warnings)).toBe(true);
    expect(unverified(["card_bank:active"])).toBe(false);
    expect(expiryMonths("HARD_EXPIRY (36m): krisflyer points expire strictly.")).toBe("36");
    expect(expiryMonths(null)).toBeNull();
  });
});

describe("plain words", () => {
  it("leaves no code or trade word in any recorded note", () => {
    expect(notes.length).toBeGreaterThan(10);
    for (const note of notes) expect(plainNote(note)).not.toMatch(/[A-Z]{3,}_|\bYQ\b|\bAPD\b|\bminor\b|ba-avios|\d+h\b|\d+d\b|1:1|nominees|equipment/);
  });

  it("keeps the numbers", () => {
    expect(plainNote("Hard expiry: 18 months from earn/transfer.")).toBe("Miles expire 18 months after you earn or move them.");
    expect(plainNote("FEE_NOTE: Pay 150000 INR minor units.")).toBe("Pay ₹1,500.");
  });

  it("names cards and programs once", () => {
    const options = { cards: [{ card_id: "new-card", issuer: "Axis Bank", display_name: "Axis Reserve" }, { card_id: "other", issuer: "HDFC Bank", display_name: "Swiggy" }] } as unknown as PlanOptionsOut;
    expect(sourceName("new-card", options)).toBe("Axis Reserve");
    expect(sourceName("other", options)).toBe("HDFC Swiggy");
    expect(programName("krisflyer")).toBe("Singapore Airlines KrisFlyer");
    expect(programName("hdfc-new-card")).toBe("HDFC New Card");
    expect(airportName("LHR")).toBe("London Heathrow");
  });
});

describe("numbers people type", () => {
  it("reads whole numbers and rupees exactly", () => {
    expect(wholeNumber("1,20,000")).toBe(120000);
    expect(wholeNumber("0")).toBeNull();
    expect(wholeNumber("2.5")).toBeNull();
    expect(rupeesToMinor("₹18,000")).toBe(1800000);
    expect(rupeesToMinor("18000.5")).toBe(1800050);
    expect(rupeesToMinor("-5")).toBeNull();
    expect(rupeesToMinor("abc")).toBeNull();
  });
});
