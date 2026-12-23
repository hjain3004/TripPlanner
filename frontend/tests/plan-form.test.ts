import { describe, expect, it } from "vitest";
import type { PlaceOption } from "@/lib/api";
import { formatDay, nightsBetween } from "@/lib/plan/dates";
import { formatMoney } from "@/lib/plan/money";
import { exactPlace, linkedDestination, matchingPlaces } from "@/lib/plan/places";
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
