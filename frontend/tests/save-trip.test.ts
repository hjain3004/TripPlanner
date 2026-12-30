import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from "vitest";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { handlers, resetMswTrips } from "../src/mocks/handlers";
import { apiClient } from "../src/lib/api/client-config";
import { quickAnswer, startQuickSession } from "../src/lib/plan/quick-session";
import { editPlan, editProblem, refreshPlanWords } from "../src/lib/plan/edit-plan";
import { ApiError } from "../src/lib/api/failure";
import { planState } from "../src/lib/trips/plan-state";
import { saveProblem } from "../src/lib/trips/save-problem";
import { EMPTY_WIZARD, type WizardData } from "../src/lib/wizard/types";
import type { AnswerRequest, FinalReport, PlanJobStatus, SavedTripCreatedOut, SessionOut } from "../src/lib/api";

const server = setupServer(...handlers);
const BASE = String(apiClient.getConfig().baseUrl);
beforeAll(() => server.listen({ onUnhandledRequest: "error" }));
beforeEach(() => resetMswTrips());
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

const TRIP: WizardData = { ...EMPTY_WIZARD, origin: "DEL", destination: "SIN", startDate: "2027-02-10", endDate: "2027-02-14", travelers: 2, budgetStyle: "luxury", interests: ["food"] };
const read = async <T>(path: string, init?: RequestInit): Promise<T> => (await fetch(`${BASE}${path}`, init)).json() as Promise<T>;
const post = (path: string, body: unknown) => fetch(`${BASE}${path}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

async function finishedPlan() {
  const started = await startQuickSession(TRIP, "nothing", null, () => {});
  let job = await read<PlanJobStatus>(`/planning/sessions/${started.sessionId}/job`);
  while (job.status !== "complete") {
    await new Promise((resolve) => setTimeout(resolve, 100));
    job = await read<PlanJobStatus>(`/planning/sessions/${started.sessionId}/job`);
  }
  return { source: { kind: "session", id: started.sessionId } as const, report: job.report as FinalReport };
}

describe("a quick plan made while signed in", () => {
  it("answers only what the form asked and leaves the rest to the planner", () => {
    expect(quickAnswer("trip_essentials", TRIP)).toEqual({ origin: "DEL", destination: "SIN", start_date: "2027-02-10", end_date: "2027-02-14", travelers: 2 });
    expect(quickAnswer("budget_and_objective", TRIP)).toMatchObject({ budget_minor: null, travel_style: "luxury" });
    for (const id of ["purpose_and_party", "flight_preferences", "stay_preferences"] as const) expect(quickAnswer(id, TRIP)).toBeNull();
  });

  it("asks for the cabin of the seat somebody sat down in, by the window", () => {
    const cabins = (["economy", "premium", "business"] as const).map((cabin) => quickAnswer("flight_preferences", { ...TRIP, cabin }));
    expect(cabins).toEqual(["economy", "premium_economy", "business"].map((cabin) => ({ cabin, schedule: "no_preference", seat: "window" })));
  });

  it("goes to the plan when nothing has to be planned around", async () => {
    const ids: string[] = [];
    const started = await startQuickSession(TRIP, "nothing", null, (id) => ids.push(id));
    expect(started).toEqual({ sessionId: ids[0], next: "plan" });
    expect((await read<SessionOut>(`/planning/sessions/${started.sessionId}`)).planning_job_id).toBeTruthy();
  });

  it("never answers the hard-constraints question for someone who has one", async () => {
    const asked: string[] = [];
    server.events.on("request:start", async ({ request }) => {
      if (request.url.endsWith("/answers")) asked.push(((await request.clone().json()) as AnswerRequest).question_id);
    });
    const started = await startQuickSession(TRIP, "something", null, () => {});
    server.events.removeAllListeners();
    expect(started.next).toBe("questions");
    expect(asked).toEqual(["trip_essentials"]);
    expect((await read<SessionOut>(`/planning/sessions/${started.sessionId}`)).current_question?.id).toBe("hard_constraints");
  });

  it("carries on with a session that stopped halfway, and starts over when it is gone", async () => {
    let id = "";
    server.use(http.post("*/planning/sessions/:id/confirm", () => HttpResponse.json({ detail: "busy" }, { status: 503 }), { once: true }));
    await expect(startQuickSession(TRIP, "nothing", null, (made) => { id = made; })).rejects.toBeInstanceOf(ApiError);
    expect(await startQuickSession(TRIP, "nothing", id, () => {})).toEqual({ sessionId: id, next: "plan" });
    const fresh = await startQuickSession(TRIP, "nothing", "msw-plan-gone", () => {});
    expect(fresh.sessionId).not.toBe("msw-plan-gone");
  });
});

describe("changing and saving a plan", () => {
  it("saves the plan as changed, and knows when the page has moved on from it", async () => {
    const { source, report } = await finishedPlan();
    const day = report.itinerary.days.findIndex((item) => (item.items ?? []).length > 0);
    const poi = report.itinerary.days[day]!.items![0]!.poi_id;
    const edited = await editPlan(source, report, { op: "remove_item", day_index: day, poi_id: poi });
    expect(planState(edited)).not.toBe(planState(report));

    const saved = (await (await post("/account/trips", { session_id: source.id, client_event_id: "one" })).json()) as SavedTripCreatedOut;
    expect(saved.revision.report).toEqual(edited);
    expect(planState(saved.revision.report)).toBe(planState(edited));
    expect((await read<SessionOut>(`/planning/sessions/${source.id}`)).saved_trip_id).toBe(saved.trip.id);

    const reworded = await refreshPlanWords(source, edited);
    expect(planState(reworded)).not.toBe(planState(edited));
  });

  it("refuses a change made on an older version of the plan", async () => {
    const { source, report } = await finishedPlan();
    const edit = { op: "remove_item", day_index: 0, poi_id: "any" } as const;
    await editPlan(source, report, edit);
    const refused = await editPlan(source, report, edit).catch((error: unknown) => error);
    expect(editProblem(refused).way).toBe("reload-plan");
  });
});

describe("what a failed save says", () => {
  const say = (status: number | null, code = "unknown") => saveProblem({ status, code, message: "Server text." }, "s 1");
  it("offers a way on that fits the reason", () => {
    expect(say(401).way).toEqual({ kind: "sign-in" });
    expect(say(410, "SESSION_EXPIRED").way).toMatchObject({ href: "/plan" });
    expect(say(409, "PLAN_RESULT_UNAVAILABLE").way).toMatchObject({ href: "/plan/conversation?session=s%201" });
    expect(say(409, "TRIP_LIMIT_REACHED").way).toMatchObject({ href: "/trips" });
    expect(say(429, "RATE_LIMITED").way).toEqual({ kind: "again" });
  });
  it("only claims nothing was saved when the server said so", () => {
    expect(say(null, "network").message).toContain("don’t know if");
    expect(say(503, "SAVED_TRIPS_UNAVAILABLE").message).not.toContain("Nothing was saved");
    expect(say(400).message).toBe("Nothing was saved. Server text.");
  });
});
