import { describe, expect, it } from "vitest";
import type { PlaceOption } from "@/lib/api";
import { formatDay, nightsBetween } from "@/lib/plan/dates";
import { formatMoney, planCurrency } from "@/lib/plan/money";
import { linkedAnswers, quickAddress, withSeat } from "@/lib/plan/linked-answers";
import { exactPlace, linkedDestination, matchingPlaces, placeLabel, placeName, placeWhere } from "@/lib/plan/places";
import { quickAnswer, rentalChoiceVisible } from "@/lib/plan/quick-session";
import { EMPTY_WIZARD } from "@/lib/wizard/types";
import { basicsErrors } from "@/lib/wizard/validate";

const place = (code: string, name: string, airports: string[] = [], available = true): PlaceOption =>
  ({ code, name, airports, available, country_code: null, country_name: null, state_name: null, prices_available: true, can_start: false });
const limits = {
  origins: [place("DEL", "Delhi"), place("BLR", "Bengaluru")],
  destinations: [place("G1857910", "Kyoto"), place("G1850147", "Tokyo", ["HND", "NRT"]), place("G2449067", "Timbuktu", [], false)],
  min_nights: 3, max_nights: 7, max_travelers: 20,
};
const trip = { origin: "DEL", destination: "G1857910", startDate: "2027-02-10", endDate: "2027-02-14", travelers: 2 };

describe("choosing a place", () => {
  it("understands a name, a code and an airport", () => {
    expect(exactPlace(limits.destinations, " kyoto ")?.code).toBe("G1857910");
    expect(exactPlace(limits.destinations, "hnd")?.code).toBe("G1850147");
    expect(exactPlace(limits.destinations, "kyo")).toBeNull();
    expect(matchingPlaces(limits.destinations, "kyot").map((p) => p.code)).toEqual(["G1857910"]);
  });
});

describe("naming a place", () => {
  const timbuktu: PlaceOption = { ...place("G2449067", "Timbuktu"), country_code: "ML", country_name: "Mali", state_name: "Tombouctou" };
  it("says the country, and shows a code only when it is an airport's", () => {
    expect(placeLabel(timbuktu)).toBe("Timbuktu, Mali");
    expect(placeLabel(place("DEL", "Delhi"))).toBe("Delhi (DEL)");
    expect(placeWhere(timbuktu)).toBe("Tombouctou, Mali");
  });
  it("never shows a map id to a visitor", () => {
    expect(placeName([timbuktu], "G2449067")).toBe("Timbuktu");
    expect(placeName([], "KIX")).toBe("KIX");
    expect(placeName([], "G2449067")).toBe("a place we could not look up");
  });
});

describe("a destination in the link", () => {
  it("fills in a place planning can use", () => {
    expect(linkedDestination(limits.destinations, "G1857910")).toBe("G1857910");
    expect(linkedDestination(limits.destinations, "tokyo")).toBe("G1850147");
  });
  it.each([null, "", "  ", "G2449067", "SFO", "kyo", "DEL", "<script>", "G1857910&job=1"])("ignores %j", (asked) => {
    expect(linkedDestination(limits.destinations, asked)).toBe("");
  });
});

describe("what else a link has answered", () => {
  const read = (link: string) => linkedAnswers(new URLSearchParams(link));
  it("takes the seat from the plane and the likes from the train", () => {
    expect(read("quick=1&to=G1857910&seat=premium")).toEqual({ cabin: "premium" });
    expect(read("likes=nature,food&spend=luxury")).toEqual({ interests: ["food", "nature"], budgetStyle: "luxury" });
  });
  it.each(["", "seat=", "seat=first", "seat=toString", "seat=__proto__", "likes=", "likes=golf,%3Cscript%3E", "spend=free"])("ignores %j", (link) => expect(read(link)).toEqual({}));
  it("survives signing in on the way", () => {
    const wizard = { ...EMPTY_WIZARD, destination: "G1850147", cabin: "business", interests: ["nature", "food"], budgetStyle: "luxury" } as const;
    const address = quickAddress({ ...wizard, interests: [...wizard.interests] });
    expect(address).toBe("/plan?quick=1&to=G1850147&seat=business&likes=food,nature&spend=luxury");
    expect(read(address.split("?")[1] ?? "")).toEqual({ cabin: "business", interests: ["food", "nature"], budgetStyle: "luxury" });
    expect(quickAddress(EMPTY_WIZARD)).toBe("/plan?quick=1");
  });
  it("puts the seat on planner links only", () => {
    expect(withSeat("/plan?quick=1&to=G1857910&from=window", "economy")).toBe("/plan?quick=1&to=G1857910&from=window&seat=economy");
    expect(withSeat("/how-it-works", "economy")).toBe("/how-it-works");
    expect(withSeat("/plan?quick=1", "")).toBe("/plan?quick=1");
  });
});

describe("checking a trip", () => {
  it("accepts a trip planning can make", () => expect(basicsErrors(trip, limits, "2026-12-22")).toEqual({}));
  it("asks for another place when one cannot be planned right now", () => {
    expect(basicsErrors({ ...trip, destination: "G2449067" }, limits, "2026-12-22").destination)
      .toBe("We can't plan a trip to Timbuktu right now. Try another place.");
  });
  it("explains dates and travelers", () => {
    const errors = basicsErrors({ ...trip, startDate: "2026-12-01", endDate: "2026-12-20", travelers: null }, limits, "2026-12-22");
    expect(errors).toEqual({
      startDate: "That day has passed. Choose a later one.",
      endDate: "We plan trips of 3 to 7 nights. This one is 19.",
      travelers: "Enter at least 1 traveler.",
    });
  });
});

describe("writing days and money", () => {
  it("writes dirhams with thousands grouping, in the money the plan is counted in", () => {
    const text = (minor: number) => formatMoney(minor, "AED").replace(/\s/g, " ");
    expect(text(123456700)).toBe("AED 1,234,567");
    expect(text(1050)).toBe("AED 10.50");
    const plan = (home_currency?: string) => ({ costed_trip: { home_currency } }) as Parameters<typeof planCurrency>[0];
    expect([planCurrency(plan("AED")), planCurrency(plan()), planCurrency({} as never)]).toEqual(["AED", "INR", "INR"]);
  });

  it("writes them one way", () => {
    expect(formatDay("2027-02-10")).toBe("Wed 10 Feb");
    expect(nightsBetween("2027-02-27", "2027-03-03")).toBe(4);
    expect(formatMoney(21021100, "INR")).toBe("₹2,10,211");
    expect(formatMoney(1050, "INR")).toBe("₹10.50");
  });
});


describe("rental choice", () => {
  it("sends a vacation rental only when selected", () => {
    expect(quickAnswer("stay_preferences", { ...EMPTY_WIZARD, stay: "hotel" })).toBeNull();
    expect(quickAnswer("stay_preferences", { ...EMPTY_WIZARD, stay: "rental" })).toEqual({
      lodging_styles: ["vacation_rental"], neighborhood_priorities: [], room_count: 1,
      room_needs: [], location_price_tradeoff: "no_preference",
    });
  });
  it("is shown only to a signed-in visitor with the feature flag", () => {
    expect(rentalChoiceVisible(true, "1")).toBe(true);
    expect(rentalChoiceVisible(false, "1")).toBe(false);
    expect(rentalChoiceVisible(true, undefined)).toBe(false);
  });
});
