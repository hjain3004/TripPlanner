import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from "vitest";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { handlers, resetMswTrips } from "../src/mocks/handlers";
import { apiClient } from "../src/lib/api/client-config";
import { startQuickSession } from "../src/lib/plan/quick-session";
import { editPlan, editProblem, refreshPlanWords } from "../src/lib/plan/edit-plan";
import { readWorkspace, versionToSave } from "../src/lib/plan/plan-chat-workspace";
import { applyChoice, choiceProblem, keepCurrent, previewChoice, landsLate, priceCovers, readOptions, whyNot } from "../src/lib/plan/price-choice";
import { planState } from "../src/lib/trips/plan-state";
import { EMPTY_WIZARD } from "../src/lib/wizard/types";
import type { FinalReport, InventoryQuoteSummary, PlanJobStatus, SavedTripCreatedOut } from "../src/lib/api";

const server = setupServer(...handlers);
const BASE = String(apiClient.getConfig().baseUrl);
beforeAll(() => server.listen({ onUnhandledRequest: "error" }));
beforeEach(() => resetMswTrips());
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

const OTHER = "sample-hotel-002";
const post = (path: string, body: unknown) => fetch(`${BASE}${path}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

async function finishedPlan() {
  const { sessionId } = await startQuickSession({ ...EMPTY_WIZARD, origin: "DEL", destination: "SIN", startDate: "2027-02-10", endDate: "2027-02-14", travelers: 2 }, "nothing", null, () => {});
  let job: PlanJobStatus;
  do {
    await new Promise((resolve) => setTimeout(resolve, 100));
    job = (await (await fetch(`${BASE}/planning/sessions/${sessionId}/job`)).json()) as PlanJobStatus;
  } while (job.status !== "complete");
  return { id: sessionId, source: { kind: "session", id: sessionId } as const, report: job.report as FinalReport };
}

function removal(report: FinalReport) {
  for (const [day_index, day] of report.itinerary.days.entries())
    for (const item of day.items ?? []) if (item.poi_id) return { op: "remove_item", poi_id: item.poi_id, day_index } as const;
  throw new Error("the mock plan has no places");
}

describe("choosing another price for a finished plan", () => {
  it("lists the kept prices without taking the plan over", async () => {
    const { id, source, report } = await finishedPlan();
    const { selected, others } = await readOptions(id, report, "hotel");
    expect(selected?.quote_id).toBe("sample-hotel-001");
    expect(others.map((quote) => quote.quote_id)).toContain(OTHER);
    expect(await readWorkspace(id)).toBeNull();
    // Its words can still be refreshed.
    await expect(refreshPlanWords(source, report)).resolves.toBeTruthy();
  });

  it("changes nothing on preview or keep, and swaps the price on apply", async () => {
    const { id, report } = await finishedPlan();
    const first = await previewChoice(id, report, "hotel", OTHER);
    expect(first.after.price).toBe(3600000);
    await keepCurrent(id, first);
    expect(planState((await readWorkspace(id))?.report)).toBe(planState(report));

    const next = await applyChoice(id, await previewChoice(id, report, "hotel", OTHER));
    expect(next.travel_inventory?.hotel?.quote_id).toBe(OTHER);
    expect((await readOptions(id, next, "hotel")).selected?.quote_id).toBe(OTHER);
  });

  it("keeps the choice through a later edit and into the saved trip", async () => {
    const { id, source, report } = await finishedPlan();
    const chosen = await applyChoice(id, await previewChoice(id, report, "hotel", OTHER));
    const edited = await editPlan(source, chosen, removal(chosen));
    expect(edited.travel_inventory?.hotel?.quote_id).toBe(OTHER);
    expect(planState(edited)).not.toBe(planState(chosen));

    const body = { session_id: id, client_event_id: "save-1" };
    expect((await post("/account/trips", body)).status).toBe(409);
    const saved = await post("/account/trips", { ...body, ...(await versionToSave(id, edited)) });
    expect(saved.status).toBe(201);
    expect(((await saved.json()) as SavedTripCreatedOut).revision.report).toMatchObject({ travel_inventory: { hotel: { quote_id: OTHER } } });
    // A page still showing the plan from before cannot change it unseen.
    expect(await editPlan(source, report, removal(report)).catch(editProblem)).toMatchObject({ way: "reload-plan" });
  });

  it("refuses to apply a preview once the plan changed in another tab", async () => {
    const { id, report } = await finishedPlan();
    const old = await previewChoice(id, report, "hotel", OTHER);
    await applyChoice(id, await previewChoice(id, report, "hotel", OTHER));
    expect(await applyChoice(id, old).catch((error: unknown) => choiceProblem(error, "hotel"))).toMatchObject({ way: "reload-plan" });
  });

  it("says the change was made when only reading it back failed", async () => {
    const { id, report } = await finishedPlan();
    const preview = await previewChoice(id, report, "hotel", OTHER);
    let decided = false;
    server.events.on("request:start", ({ request }) => { decided ||= request.url.endsWith("/approve"); });
    server.use(http.get("*/planning/sessions/:sessionId/workspace", () => (decided ? HttpResponse.json({ detail: "down" }, { status: 500 }) : undefined)));
    const problem = await applyChoice(id, preview).catch((error: unknown) => choiceProblem(error, "hotel"));
    server.events.removeAllListeners();
    expect(problem).toMatchObject({ way: "reload-plan", message: expect.stringContaining("was applied") });
  });
});

describe("which prices can be chosen", () => {
  const NOW = Date.parse("2027-01-01T12:00:00Z");
  const leg = (origin: string, destination: string) => ({ origin, destination });
  const quote = (over: object) => ({ domain: "hotel", status: "live", expires_at: null, price_scope: { basis: "party_total", scope_verified: true }, flight_segments: [], ...over }) as unknown as InventoryQuoteSummary;

  it("leaves out expired, unclear and one-way prices, each with its reason", () => {
    expect(whyNot(quote({}), true, NOW)).toBeNull();
    expect(whyNot(quote({ expires_at: "2027-01-01T12:00:00Z" }), true, NOW)).toContain("expired");
    expect(whyNot(quote({ status: "stale" }), true, NOW)).toContain("expired");
    expect(whyNot(quote({ price_scope: { basis: "party_total", scope_verified: false } }), true, NOW)).toContain("covers everyone");
    expect(whyNot(quote({ price_scope: { basis: "unknown", scope_verified: false } }), true, NOW)).toContain("what this price covers");
    expect(whyNot(quote({ domain: "flight", flight_segments: [leg("DEL", "SIN")] }), true, NOW)).toContain("one way");
    expect(whyNot(quote({ domain: "flight", flight_segments: [leg("DEL", "SIN"), leg("SIN", "DEL")] }), true, NOW)).toBeNull();
  });

  it("claims a price is for the whole group only when that is confirmed", () => {
    expect(priceCovers(quote({}), 2)).toBe("for your whole group");
    expect(priceCovers(quote({}), 1)).toBe("in total");
    expect(priceCovers(quote({ price_scope: { basis: "party_total", scope_verified: false } }), 2)).toBe("what it covers isn’t confirmed");
  });

  it("says how many travelers and rooms a confirmed hotel price is for", () => {
    const stay = (travelers: number, rooms: number, scope_verified = true) => quote({ price_scope: { basis: "party_total", scope_verified, travelers, rooms } });
    expect(priceCovers(stay(2, 1), 2)).toBe("for 2 travelers in 1 room");
    expect(priceCovers(stay(1, 1), 1)).toBe("for 1 traveler in 1 room");
    expect(priceCovers(stay(4, 2), 4)).toBe("for 4 travelers in 2 rooms");
    expect(priceCovers(stay(3, 1, false), 3)).toBe("what it covers isn’t confirmed");
  });

  it("points out a flight that lands after the plan’s first day", () => {
    const trip = { start_date: "2027-03-17" };
    const flight = (arrival: string) => quote({ domain: "flight", flight_segments: [{ ...leg("DEL", "HKG"), departure_at: "2027-03-17T04:00:00Z", arrival_at: "2027-03-17T10:00:00Z" }, { ...leg("HKG", "KIX"), departure_at: "2027-03-17T14:00:00Z", arrival_at: arrival }, { ...leg("KIX", "DEL"), departure_at: "2027-03-21T14:00:00Z", arrival_at: "2027-03-22T02:00:00Z" }] });
    expect(landsLate(flight("2027-03-17T23:10:00Z"), trip)).toBeNull();
    expect(landsLate(flight("2027-03-18T05:20:00Z"), trip)).toContain("lands on Thu 18 Mar");
    expect(landsLate(quote({}), trip)).toBeNull();
  });
});
