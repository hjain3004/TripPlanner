import { describe, expect, it } from "vitest";
import type { PlaceOption } from "@/lib/api";
import { formatDay, nightsBetween } from "@/lib/plan/dates";
import { formatMoney } from "@/lib/plan/money";
import { roomsOf } from "@/components/journey/inside/rooms";
import { linkedAnswers, quickAddress, roomsFor, withRooms, withSeat } from "@/lib/plan/linked-answers";
import { exactPlace, linkedDestination, matchingPlaces } from "@/lib/plan/places";
import { quickAnswer, rentalChoiceVisible } from "@/lib/plan/quick-session";
import { EMPTY_WIZARD } from "@/lib/wizard/types";
import { basicsErrors } from "@/lib/wizard/validate";

const place = (code: string, name: string, airports: string[] = [], available = true): PlaceOption =>
  ({ code, name, airports, available, country_code: null, prices_available: true });
const limits = {
  origins: [place("DEL", "Delhi"), place("BOM", "Mumbai")],
  destinations: [place("SIN", "Singapore"), place("LON", "London", ["LGW", "LHR"]), place("PAR", "Paris", [], false)],
  min_nights: 3, max_nights: 7, max_travelers: 20,
};
const trip = { origin: "DEL", destination: "SIN", startDate: "2027-02-10", endDate: "2027-02-14", travelers: 2 };

describe("choosing a place", () => {
  it("understands a name, a code and an airport", () => {
    expect(exactPlace(limits.destinations, " singapore ")?.code).toBe("SIN");
    expect(exactPlace(limits.destinations, "lhr")?.code).toBe("LON");
    expect(exactPlace(limits.destinations, "sing")).toBeNull();
    expect(matchingPlaces(limits.destinations, "sing").map((p) => p.code)).toEqual(["SIN"]);
  });
});

describe("a destination in the link", () => {
  it("fills in a place planning can use", () => {
    expect(linkedDestination(limits.destinations, "SIN")).toBe("SIN");
    expect(linkedDestination(limits.destinations, "london")).toBe("LON");
  });
  it.each([null, "", "  ", "PAR", "SFO", "sing", "DEL", "<script>", "SIN&job=1"])("ignores %j", (asked) => {
    expect(linkedDestination(limits.destinations, asked)).toBe("");
  });
});

describe("what else a link has answered", () => {
  const read = (link: string) => linkedAnswers(new URLSearchParams(link));
  it("takes the seat from the plane and the likes from the train", () => {
    expect(read("quick=1&to=SIN&seat=premium")).toEqual({ cabin: "premium" });
    expect(read("likes=nature,food&spend=luxury")).toEqual({ interests: ["food", "nature"], budgetStyle: "luxury" });
  });
  it.each(["", "seat=", "seat=first", "seat=toString", "seat=__proto__", "likes=", "likes=golf,%3Cscript%3E", "spend=free", "rooms=", "rooms=attic,__proto__"])("ignores %j", (link) => expect(read(link)).toEqual({}));
  it("survives signing in on the way", () => {
    const wizard = { ...EMPTY_WIZARD, destination: "LON", cabin: "business", interests: ["nature", "food"], budgetStyle: "luxury" } as const;
    const address = quickAddress({ ...wizard, interests: [...wizard.interests] });
    expect(address).toBe("/plan?quick=1&to=LON&seat=business&likes=food,nature&spend=luxury");
    expect(read(address.split("?")[1] ?? "")).toEqual({ cabin: "business", interests: ["food", "nature"], budgetStyle: "luxury" });
    expect(quickAddress(EMPTY_WIZARD)).toBe("/plan?quick=1");
  });
  it("puts the seat on planner links only", () => {
    expect(withSeat("/plan?quick=1&to=SIN&from=window", "economy")).toBe("/plan?quick=1&to=SIN&from=window&seat=economy");
    expect(withSeat("/how-it-works", "economy")).toBe("/how-it-works");
    expect(withSeat("/plan?quick=1", "")).toBe("/plan?quick=1");
  });
});

describe("rooms chosen inside the hotels", () => {
  const chosen = roomsOf(["dinner", "club"]);
  it("come along to the planner with what they say about the visitor", () => {
    const href = withRooms("/plan?quick=1&to=SIN&seat=economy", chosen);
    expect(href).toBe("/plan?quick=1&to=SIN&seat=economy&likes=food&rooms=club,dinner");
    expect(linkedAnswers(new URLSearchParams(href.split("?")[1]))).toEqual({ cabin: "economy", interests: ["food"], rooms: ["club", "dinner"] });
    expect(withRooms("/journey/plan", chosen)).toBe("/journey/plan");
    expect(withRooms("/plan?quick=1", [])).toBe("/plan?quick=1");
  });
  it("show only with their own city, and survive signing in", () => {
    expect(roomsFor(["club", "eye"], "SIN").map(({ id }) => id)).toEqual(["club"]);
    expect(roomsFor(["club", "eye"], "LON").map(({ id }) => id)).toEqual(["eye"]);
    expect(quickAddress({ ...EMPTY_WIZARD, destination: "SIN", rooms: ["club"] })).toBe("/plan?quick=1&to=SIN&rooms=club");
  });
});

describe("checking a trip", () => {
  it("accepts a trip planning can make", () => expect(basicsErrors(trip, limits, "2026-12-22")).toEqual({}));
  it("names the destinations that work when one does not", () => {
    expect(basicsErrors({ ...trip, destination: "PAR" }, limits, "2026-12-22").destination)
      .toBe("We don't have places for Paris yet. You can plan Singapore or London.");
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
  it("writes them one way", () => {
    expect(formatDay("2027-02-10")).toBe("Wed 10 Feb");
    expect(nightsBetween("2027-02-27", "2027-03-03")).toBe(4);
    expect(formatMoney(21021100)).toBe("₹2,10,211");
    expect(formatMoney(1050)).toBe("₹10.50");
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
