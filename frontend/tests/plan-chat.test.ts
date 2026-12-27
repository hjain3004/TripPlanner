import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from "vitest";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { handlers, resetMswTrips } from "../src/mocks/handlers";
import { apiClient } from "../src/lib/api/client-config";
import { ApiError } from "../src/lib/api/failure";
import { editPlan, editProblem, refreshPlanWords } from "../src/lib/plan/edit-plan";
import { chatExamples, chatProblem, readProposal } from "../src/lib/plan/plan-chat";
import { decideChange, openWorkspace, proposeChange, readWorkspace, versionToSave } from "../src/lib/plan/plan-chat-workspace";
import { startQuickSession } from "../src/lib/plan/quick-session";
import { planState } from "../src/lib/trips/plan-state";
import { EMPTY_WIZARD, type WizardData } from "../src/lib/wizard/types";
import type { ActionProposalOut, FinalReport, PlanJobStatus, SavedTripCreatedOut } from "../src/lib/api";

const server = setupServer(...handlers);
const BASE = String(apiClient.getConfig().baseUrl);
beforeAll(() => server.listen({ onUnhandledRequest: "error" }));
beforeEach(() => resetMswTrips());
afterEach(() => server.resetHandlers());
afterAll(() => server.close());

const TRIP: WizardData = { ...EMPTY_WIZARD, origin: "DEL", destination: "SIN", startDate: "2027-02-10", endDate: "2027-02-14", travelers: 2, budgetStyle: "luxury", interests: ["food"] };
async function finishedPlan() {
  const { sessionId } = await startQuickSession(TRIP, "nothing", null, () => {});
  for (;;) {
    const job = (await (await fetch(`${BASE}/planning/sessions/${sessionId}/job`)).json()) as PlanJobStatus;
    if (job.status === "complete") return { id: sessionId, report: job.report as FinalReport };
    await new Promise((resolve) => setTimeout(resolve, 100));
  }
}
const stops = (report: FinalReport) => report.itinerary.days.flatMap((day) => (day.items ?? []).map((item) => item.name));
const failure = (work: Promise<unknown>) => work.then(() => null, (error: unknown) => error);

describe("asking for a change in words", () => {
  it("changes nothing until it is approved, and then keeps every way of editing and saving in step", async () => {
    const { id, report } = await finishedPlan();
    const ask = chatExamples(report)[0]!;
    const proposal = await proposeChange(id, report, { text: ask }, "ask-1");
    const reply = readProposal(report, ask, proposal);
    expect(reply).toMatchObject({ kind: "change", apply: "Apply" });
    expect(reply.kind === "change" && reply.title).toContain(ask);
    expect((await readWorkspace(id))!.report).toEqual(report);

    await decideChange(id, proposal.proposal_id, true, "apply-1");
    await decideChange(id, proposal.proposal_id, true, "apply-1"); // a lost answer, sent again
    const applied = (await openWorkspace(id)).report;
    expect(stops(applied)).toHaveLength(stops(report).length - 1);

    // The day-by-day controls carry on from the applied plan, and the wording honestly cannot be redone.
    const source = { kind: "session", id } as const;
    const day = applied.itinerary.days.findIndex((item) => (item.items ?? []).length > 0);
    const edited = await editPlan(source, applied, { op: "remove_item", day_index: day, poi_id: applied.itinerary.days[day]!.items![0]!.poi_id });
    expect(stops(edited)).toHaveLength(stops(applied).length - 1);
    expect(editProblem(await failure(refreshPlanWords(source, edited)))).toMatchObject({ way: null });

    const saved = (await (await fetch(`${BASE}/account/trips`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ session_id: id, client_event_id: "save-1", ...await versionToSave(id, edited) }) })).json()) as SavedTripCreatedOut;
    expect(saved.revision.report).toEqual(edited);
  });

  it("keeps the plan when told to, and refuses a request made on an older plan", async () => {
    const { id, report } = await finishedPlan();
    const proposal = await proposeChange(id, report, { text: chatExamples(report)[0]! }, "ask");
    await decideChange(id, proposal.proposal_id, false, "keep");
    expect((await openWorkspace(id)).report).toEqual(report);

    const again = await proposeChange(id, report, { text: chatExamples(report)[0]! }, "ask-2");
    await decideChange(id, again.proposal_id, true, "apply");
    expect(chatProblem(await failure(proposeChange(id, report, { text: "remove it" }, "ask-3"))).way).toBe("reload");
    expect(await failure(versionToSave(id, report))).toBeInstanceOf(ApiError);
  });

  it("says a lighter day only drops stops, and that any other new day brings new ones", async () => {
    const { report } = await finishedPlan();
    const date = report.itinerary.days[0]!.date;
    const details = (pace: string) => {
      const action = { kind: "scoped_itinerary_replan", scope: "dates", affected_dates: [date], patch: { entries: [{ question_id: "daily_rhythm", payload: { pace } }] } };
      const reply = readProposal(report, "", { proposal_id: "p", action, impact: { changes_trip: true, affected_dates: [date] } } as unknown as ActionProposalOut);
      return reply.kind === "change" ? reply.details.join(" ") : "";
    };
    expect(details("relaxed")).toContain("No new stops are added");
    expect(details("relaxed")).not.toMatch(/swapped|new stops when/);
    expect(details("packed")).toMatch(/swapped or dropped.*new stops when you apply/);
  });

  it("offers exact choices when a stop is not found, and examples when it does not understand", async () => {
    const { id, report } = await finishedPlan();
    const reply = readProposal(report, "remove the zoo", await proposeChange(id, report, { text: "remove the zoo" }, "zoo"));
    if (reply.kind !== "question") throw new Error("expected a question");
    const chosen = readProposal(report, reply.choices[0]!.label, await proposeChange(id, report, reply.choices[0]!.ask!, "chosen"));
    expect(chosen.kind).toBe("change");
    expect(chatProblem(await failure(proposeChange(id, report, { text: "surprise me" }, "huh"))).way).toBe("examples");
  });

  it("starts no versioned copy just by looking, and never guesses which version to save", async () => {
    const { id, report } = await finishedPlan();
    expect(await readWorkspace(id)).toBeNull();
    expect(await versionToSave(id, report)).toEqual({});
    server.use(http.get("*/planning/sessions/:id/workspace", () => HttpResponse.json({ detail: { code: "POST_PLAN_UNAVAILABLE", message: "x" } }, { status: 503 })));
    expect(await failure(versionToSave(id, report))).toBeInstanceOf(ApiError);
  });
});

it("tells new dates apart even when no edit was counted", async () => {
  const { report } = await finishedPlan();
  expect(planState({ ...report, trip_spec: { ...report.trip_spec, start_date: "2027-02-11" } })).not.toBe(planState(report));
});

it("answers a price question with the plan's own figure", async () => {
  const { report } = await finishedPlan();
  const line = report.costed_trip.lines[0]!;
  const proposal = { proposal_id: "p", action: { kind: "explanation_request", target_kind: "cost_line", target_id: line.id }, impact: { changes_trip: false } } as unknown as ActionProposalOut;
  expect(readProposal(report, "how much", proposal)).toMatchObject({ kind: "answer", price: { minor: line.amount_minor, currency: line.currency } });
});
