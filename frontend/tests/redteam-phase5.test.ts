import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { setupServer } from "msw/node";
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from "vitest";
import { BookingChecklist, toggled } from "../src/components/product/booking-checklist";
import { BudgetRows } from "../src/components/product/budget-rows";
import { TravelInventory } from "../src/components/product/travel-inventory";
import { pointsOnlyOn, statementDayFrom } from "../src/components/product/wallet/wallet-policy";
import { parsePlanJobStatus } from "../src/lib/api/schemas";
import type { ChecklistOut, InventoryQuoteSummary, SavedTripCreatedOut } from "../src/lib/api";
import { AWARD_SEAT_SIGHTING_FIXTURE, HOTEL_LOYALTY_NOTE_FIXTURE, RENTAL_DISCOVERY_FIXTURE, createHappyReport, handlers, resetMswTrips } from "../src/mocks/handlers";

const wordsOf = (node: Parameters<typeof renderToStaticMarkup>[0]) =>
  renderToStaticMarkup(node).replace(/<[^>]+>/g, " ").replace(/&#x27;/g, "'").replace(/\s+/g, " ");

describe("removing the only card that holds points", () => {
  const card = (id: string, points: Record<string, number>) => ({ id, points_balances: points });
  it("names the points no other saved card holds", () => {
    const atlas = card("a", { "axis-atlas": 35000, krisflyer: 0 });
    expect(pointsOnlyOn(atlas, [atlas, card("b", { "hdfc-infinia": 50000 })])).toEqual(["axis-atlas"]);
  });
  it("says nothing when another card holds the same points, or there are none", () => {
    const atlas = card("a", { "axis-atlas": 35000 });
    expect(pointsOnlyOn(atlas, [atlas, card("b", { "axis-atlas": 10 })])).toEqual([]);
    expect(pointsOnlyOn(atlas, [atlas, card("b", { "axis-atlas": 0 })])).toEqual(["axis-atlas"]);
    expect(pointsOnlyOn(card("c", {}), [card("c", {})])).toEqual([]);
  });
});

describe("the statement day", () => {
  it("is a day of the month, or left out", () => {
    expect(statementDayFrom("")).toBeNull();
    expect(statementDayFrom("1")).toBe(1);
    expect(statementDayFrom("31")).toBe(31);
    for (const wrong of ["0", "32", "99"]) expect(statementDayFrom(wrong)).toBeUndefined();
  });
});

describe("the hotel's own points program", () => {
  const quote = {
    ...createHappyReport().travel_inventory?.flight,
    domain: "hotel", property_name: "Sample Grand Hotel", hotel_loyalty: HOTEL_LOYALTY_NOTE_FIXTURE,
  } as InventoryQuoteSummary;
  it("is named beside the hotel, with what booking elsewhere costs, marked as unchecked", () => {
    const text = wordsOf(createElement(TravelInventory, { currency: "INR", inventory: { hotel: quote } }));
    expect(text).toContain(HOTEL_LOYALTY_NOTE_FIXTURE.program_name);
    expect(text).toContain(HOTEL_LOYALTY_NOTE_FIXTURE.message);
    expect(text).toContain("Not checked yet");
  });
  it("is left out for a hotel with none", () => {
    const text = wordsOf(createElement(TravelInventory, { currency: "INR", inventory: { hotel: { ...quote, hotel_loyalty: null } } }));
    expect(text).not.toContain("Not checked yet");
  });
});

describe("an award with a long wait between flights", () => {
  const seat = (over: object) => wordsOf(createElement(TravelInventory, { currency: "INR", inventory: { award_sightings: [{ ...AWARD_SEAT_SIGHTING_FIXTURE, ...over }] } }));
  it("says where and how long", () => {
    expect(seat({ long_layover_airport: "BOM", long_layover_minutes: 320 })).toContain("Long wait in BOM: 5 h 20 min");
    expect(seat({ long_layover_airport: "BOM", long_layover_minutes: 240 })).toContain("Long wait in BOM: 4 h.");
    expect(seat({})).not.toContain("Long wait");
  });
});

describe("an award seat", () => {
  const seat = (over: object) => wordsOf(createElement(TravelInventory, { currency: "INR", inventory: { award_sightings: [{ ...AWARD_SEAT_SIGHTING_FIXTURE, ...over }] } }));
  it("names its flights, their local times and the whole journey", () => {
    const text = seat({ flight_numbers: "XX324, XX401", departs_local: "2027-01-20T11:00", arrives_local: "2027-01-21T01:20", total_minutes: 710 });
    expect(text).toContain("XX324, XX401");
    expect(text).toContain("Wed 20 Jan, 11:00 to Thu 21 Jan, 01:20 (airport local times)");
    expect(text).toContain("11 h 50 min in all");
  });
  const route = { ...AWARD_SEAT_SIGHTING_FIXTURE.point_routes![0]!, source_name: "Card Points", points_needed: 18000 };
  it("says whether the traveler's points are enough, and that the rate is unchecked", () => {
    const enough = seat({ point_routes: [{ ...route, balance: 20000, enough: true }] });
    expect(enough).toContain("You have enough: it would take 18,000 Card Points, and you have 20,000.");
    expect(enough).toContain("Transfer rate not checked");
    expect(seat({ point_routes: [{ ...route, balance: 10000, enough: false }] })).toContain("Not enough yet: it would take 18,000 Card Points, and you have 10,000.");
    const more = seat({ point_routes: [{ ...route, balance: null, enough: null, already_there: 4000, via_name: "Hub Miles", rate_last_day: "2026-12-31" }] });
    expect(more).toContain("Add your balance to see if you have enough.");
    expect(more).toContain("That counts the 4,000 you already have in Sample Airline Program.");
    expect(more).toContain("go through Hub Miles first");
    expect(more).toContain("This rate ends after Thu 31 Dec 2026.");
    expect(seat({ point_routes: [{ ...route, provenance: [], balance: 30000, enough: true }] })).toContain("You have enough Sample Airline Program points: 18,000 of your 30,000.");
  });
  it("admits an unknown rate, and stays quiet without a wallet", () => {
    const unknown = seat({ point_routes: [] });
    expect(unknown).toContain("have a transfer rate from your points to Sample Airline Program.");
    expect(unknown).not.toContain("Transfer rate not checked");
    expect(seat({ point_routes: undefined })).not.toContain("Your points");
  });
  it("says nothing about flights it was not told", () => {
    const text = seat({ flight_numbers: null, departs_local: null, arrives_local: null, total_minutes: null });
    expect(text).not.toContain("airport local times");
    expect(text).not.toContain("in all");
  });
});

describe("the prices section of a finished plan", () => {
  it("reaches the page with nothing taken out", () => {
    const report = createHappyReport();
    const inventory = {
      ...report.travel_inventory,
      hotel: { ...report.travel_inventory?.flight, domain: "hotel", property_name: "Sample Grand Hotel", hotel_loyalty: HOTEL_LOYALTY_NOTE_FIXTURE },
      award_sightings: [{ ...AWARD_SEAT_SIGHTING_FIXTURE, long_layover_airport: "BOM", long_layover_minutes: 320 }],
    };
    const parsed = parsePlanJobStatus({ job_id: "j", status: "complete", report: { ...report, travel_inventory: inventory } });
    expect(parsed.report?.travel_inventory).toEqual(inventory);
  });
});

describe("booking fees", () => {
  const totals = createHappyReport().budget_totals;
  it("have their own row only when there are some", () => {
    expect(wordsOf(createElement(BudgetRows, { currency: "INR", totals }))).not.toContain("Booking fees");
    expect(wordsOf(createElement(BudgetRows, { currency: "INR", totals: { ...totals, surcharges_minor: 45000 } }))).toMatch(/Booking fees ₹\s?450/);
  });
});

describe("the booking checklist", () => {
  const steps = ["VERIFY (blocking): check seats", "Book the hotel"];
  it("shows the ticks kept with a saved trip", () => {
    const html = renderToStaticMarkup(createElement(BookingChecklist, { steps, saved: { done: [1], onToggle: () => undefined } }));
    expect(html).toContain('aria-label="Uncheck: Book the hotel"');
    expect(html).toContain('aria-label="Check: VERIFY (blocking): check seats"');
    expect(html).toContain("50%");
  });
  it("ticks and unticks one step at a time, in order", () => {
    expect(toggled([], 2)).toEqual([2]);
    expect(toggled([2], 0)).toEqual([0, 2]);
    expect(toggled([0, 2], 2)).toEqual([0]);
  });
  it("waits for the kept ticks before it can be changed", () => {
    const html = renderToStaticMarkup(createElement(BookingChecklist, { steps, saved: { done: undefined, onToggle: () => undefined } }));
    expect(html.match(/disabled=""/g)).toHaveLength(2);
  });
});

const server = setupServer(...handlers);
const BASE = "http://localhost";
beforeAll(() => server.listen({ onUnhandledRequest: "error" }));
afterEach(() => server.resetHandlers());
afterAll(() => server.close());
beforeEach(() => resetMswTrips());

describe("the mock server keeps ticks as the real one does", () => {
  const send = (path: string, method: string, body: unknown) =>
    fetch(`${BASE}${path}`, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  it("per version, without touching the plan, and refuses a step that is not there", async () => {
    const saved = (await (await send("/account/trips", "POST", { session_id: "s1", client_event_id: "e1" })).json()) as SavedTripCreatedOut;
    const path = `/account/trips/${saved.trip.id}/revisions/1/checklist`;
    expect(((await (await fetch(`${BASE}${path}`)).json()) as ChecklistOut)).toEqual({ revision: 1, done: [] });
    expect(((await (await send(path, "PUT", { done: [1, 0, 1] })).json()) as ChecklistOut).done).toEqual([0, 1]);
    expect(((await (await fetch(`${BASE}${path}`)).json()) as ChecklistOut).done).toEqual([0, 1]);
    expect((await send(path, "PUT", { done: [99] })).status).toBe(422);
    expect((await fetch(`${BASE}/account/trips/${saved.trip.id}/revisions/9/checklist`)).status).toBe(404);
    expect((await fetch(`${BASE}/account/trips/none/revisions/1/checklist`)).status).toBe(404);
  });
});


it("validates hosted-origin rental discoveries without treating synthetic fixtures as live", () => {
  const report = createHappyReport();
  const discovery = { ...RENTAL_DISCOVERY_FIXTURE, origin: "openbnb_hosted_live" as const };
  const inventory = { ...report.travel_inventory, rental_discoveries: [discovery] };
  const parsed = parsePlanJobStatus({ job_id: "synthetic-test", status: "complete", report: { ...report, travel_inventory: inventory } });
  expect(parsed.report?.travel_inventory?.rental_discoveries?.[0]?.origin).toBe("openbnb_hosted_live");
  expect(RENTAL_DISCOVERY_FIXTURE.origin).toBe("synthetic_fixture");
});
