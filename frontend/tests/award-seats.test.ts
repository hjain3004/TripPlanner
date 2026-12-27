import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { TravelInventory } from "../src/components/product/travel-inventory";
import { AWARD_SEAT_SIGHTING_FIXTURE as seen } from "../src/mocks/handlers";

const words = (rows?: (typeof seen)[]) =>
  renderToStaticMarkup(createElement(TravelInventory, { inventory: { award_sightings: rows } }))
    .replace(/<[^>]+>/g, " ").replace(/\s+/g, " ");

describe("award seats seen earlier", () => {
  it("shows program, points, cabin, seats and when, marked as not confirmed", () => {
    const text = words([seen]);
    for (const part of ["Sample Airline Program", "66,000 points", "for 2 travelers", "Economy · 1 stop · 3 seats seen", "Last seen", "Seen earlier · not confirmed", "not in your budget"]) {
      expect(text).toContain(part);
    }
  });

  it("never shows unknown taxes or seats as zero", () => {
    const text = words([{ ...seen, fees_minor: null, fees_currency: null, seats_seen: null }]);
    expect(text).toContain("taxes not given");
    expect(text).toContain("Seat count not given");
  });

  it("shows nothing when no seats were seen", () => {
    expect(words()).not.toContain("points");
    expect(words([])).not.toContain("points");
  });
});
