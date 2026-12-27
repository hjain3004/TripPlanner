import { http, HttpResponse, type HttpHandler } from "msw";
import type { ActionIn, AnswerRequest, ConfirmedEditRequest, DecisionIn, FinalReport, PlanJobStatus, SessionOut, TripBrief } from "@/lib/api";
import { mswTripIdFor } from "../handlers";
import { withPriceOptions } from "./price-choice";

/**
 * Planning sessions that remember, so a plan can be made, changed and saved under mocks. Two of the
 * API's questions stand in for all of them. The plan itself comes from the `/plan` mocks, as the
 * API runs both kinds of plan the same way. Ids not made here fall through to handlers.ts.
 */
type MockProposal = { proposal_id: string; operation_id: string; status: string; action: Record<string, unknown>; impact: Record<string, unknown>; decision: string | null; base: number };
type MockWorkspace = { version: number; result: number; proposals: Map<string, MockProposal>; decided: Map<string, Record<string, unknown>> };
type MockSession = { session: SessionOut; report: FinalReport | null; workspace?: MockWorkspace };
const sessions = new Map<string, MockSession>();
const PREFIX = "msw-plan-";

const QUESTIONS = [
  { id: "trip_essentials", prompt: "Where are you headed, and what are your travel dates?", phase: "core", answer_kind: "trip_essentials", required: true, allow_delegate: false, control: { type: "trip_essentials", fields: ["origin", "destination", "start_date", "end_date", "travelers"], allow_skip: false, options: [] } },
  { id: "hard_constraints", prompt: "Are there any hard constraints we must plan around: dietary needs, accessibility requirements, or fixed events?", phase: "core", answer_kind: "hard_constraints", required: true, allow_delegate: false, control: { type: "hard_constraints", fields: ["has_constraints", "dietary", "accessibility", "exclusions", "immovable_events"], allow_skip: false, options: [] } },
] as unknown as NonNullable<SessionOut["question_catalog"]>;

/** The plan a session holds now, with every change made to it; what saving takes. */
export function mswSessionReport(sessionId: string): Record<string, unknown> | null {
  return (sessions.get(sessionId)?.report as unknown as Record<string, unknown> | undefined) ?? null;
}

const problem = (status: number, code: string, message: string) => HttpResponse.json({ detail: { code, message } }, { status });
const gone = () => problem(404, "SESSION_NOT_FOUND", "Planning session not found");
/** Another mock on the same API address, reached the way the page would reach it. */
const beside = (request: Request, path: string) => request.url.replace(/\/planning\/sessions.*$/, path);
const current = ({ session }: MockSession): SessionOut => ({ ...session, saved_trip_id: mswTripIdFor(session.id) });

/** Runs `answer` on a session made here; other ids are left to the fixed mocks. */
function withSession(id: unknown, answer: (found: MockSession) => Response | Promise<Response>) {
  if (typeof id !== "string" || !id.startsWith(PREFIX)) return undefined;
  const found = sessions.get(id);
  return found ? answer(found) : gone();
}

const workspaceOut = (found: MockSession, held: MockWorkspace) => HttpResponse.json({
  session_id: found.session.id, version: held.version, current_result_id: `${found.session.id}-result-${held.result}`,
  workspace: { session_id: found.session.id }, report: found.report, operations: [],
});
const controlled = () => problem(409, "WORKSPACE_REVIEW_REQUIRED", "This session is controlled by its post-plan workspace; use its versioned actions.");

/** Stands in for the API's rules: it removes one named stop, asks which one, or does not understand. */
function route(found: MockSession, text: string): Record<string, unknown> | null {
  if (!/\bremove\b/i.test(text)) return null;
  const stops = (found.report?.itinerary.days ?? []).flatMap((day, index) => (day.items ?? []).map((item) => ({ item, index, date: day.date })));
  const named = stops.filter(({ item }) => item.name && text.toLowerCase().includes(item.name.toLowerCase()));
  if (named.length === 1) return { kind: "deterministic_edit", edit: { op: "remove_item", poi_id: named[0]!.item.poi_id, day_index: named[0]!.index } };
  return {
    kind: "clarification_required", reason: "not_found", question: "I couldn't find that in your plan. Which stop did you mean?",
    choices: stops.slice(0, 5).map(({ item, index, date }) => ({ id: `remove:${item.poi_id}:${index}`, label: `${item.name} on day ${index + 1} (${date})` })),
  };
}

function stale(found: MockSession, held: MockWorkspace, body: { expected_session_version: number; expected_workspace_version: number }) {
  return body.expected_workspace_version !== held.version || body.expected_session_version !== found.session.version
    ? problem(409, "STALE_WORKSPACE", "The plan changed; reload and retry.") : null;
}

const decide = (approve: boolean) => async ({ params, request }: { params: Record<string, unknown>; request: Request }) => withSession(params.sessionId, async (found) => {
  const body = (await request.json()) as DecisionIn;
  const held = found.workspace;
  if (!held) return problem(409, "WORKSPACE_NOT_INITIALIZED", "Initialize the post-plan workspace first.");
  const replay = held.decided.get(body.client_event_id);
  if (replay) return HttpResponse.json(replay);
  const proposal = [...held.proposals.values()].find((item) => item.proposal_id === params.proposalId);
  if (!proposal) return problem(404, "PROPOSAL_NOT_FOUND", "No such proposal.");
  const refused = stale(found, held, body);
  if (refused) return refused;
  if (proposal.decision) return problem(409, "PROPOSAL_NOT_PENDING", "This proposal is no longer pending.");
  if (approve && proposal.base !== held.result) return problem(409, "STALE_WORKSPACE", "The plan changed; reload and retry.");
  const before = found.report;
  if (approve && proposal.action.kind === "deterministic_edit" && before) {
    const answer = await fetch(beside(request, "/plan/recompute"), {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ trip_spec: before.trip_spec, itinerary: before.itinerary, edit: proposal.action.edit, previous_freshness: before.freshness }),
    });
    if (!answer.ok) return answer;
    found.report = { ...((await answer.json()) as FinalReport), trace_id: before.trace_id, travel_inventory: before.travel_inventory };
    held.result += 1;
  }
  proposal.decision = approve ? "approved" : "rejected";
  held.version += 1;
  found.session = { ...found.session, version: found.session.version + 1 };
  const outcome = { operation_id: `${proposal.proposal_id}-decision`, proposal_id: proposal.proposal_id, status: "complete", decision: proposal.decision, result_id: `${found.session.id}-result-${held.result}` };
  held.decided.set(body.client_event_id, outcome);
  return HttpResponse.json(outcome);
});

async function changed(found: MockSession, expected: number, answer: Response) {
  const held = found.report?.travel_inventory?.inventory_revision ?? 1;
  if (expected !== held) return problem(409, "INVENTORY_REVIEW_REQUIRED", "Inventory evidence changed; review the current report");
  return answer.ok ? (await answer.json()) as FinalReport : answer;
}

/** Mock endpoints owned by the workspace screens. These win over src/mocks/handlers.ts. */
export const workspaceHandlers: HttpHandler[] = [
  http.post("*/planning/sessions", () => {
    const id = `${PREFIX}${crypto.randomUUID().slice(0, 8)}`;
    const now = new Date().toISOString();
    const session = {
      id, user_id: "msw-user-001", status: "interviewing", version: 0, created_at: now, updated_at: now, expires_at: "2099-01-01T00:00:00Z",
      current_question: QUESTIONS[0], question_catalog: QUESTIONS, suggested_question_ids: [],
      progress: { completed: 0, minimum_total: 2, maximum_total: 2, status: "interviewing" },
      answers: {}, events: [], assistance_status: "not_run", assistance_pending: false, assistance_diagnostics: [], interview_llm_calls: 0,
      pending_answer: null, contradictions: [], pending_profile_updates: [], brief: null, planning_job_id: null, saved_trip_id: null,
      wallet: { card_ids: ["hdfc-infinia"], points_balances: { "hdfc-reward-points": 100 } },
    } as unknown as SessionOut;
    sessions.set(id, { session, report: null });
    return HttpResponse.json(session, { status: 201 });
  }),
  http.get("*/planning/sessions/:sessionId", ({ params }) => withSession(params.sessionId, (found) => HttpResponse.json(current(found)))),
  http.post("*/planning/sessions/:sessionId/answers", ({ params, request }) => withSession(params.sessionId, async (found) => {
    const body = (await request.json()) as AnswerRequest;
    const { session } = found;
    if (body.expected_version !== session.version) return problem(409, "STALE_SESSION", "This conversation changed in another tab. Reload it to continue.");
    const answers = { ...session.answers, [body.question_id]: { question_id: body.question_id, payload: body.payload ?? null, delegated: body.delegated ?? false } } as SessionOut["answers"];
    const next = QUESTIONS.find((question) => !(question.id in answers)) ?? null;
    const given = (id: string) => (answers as Record<string, { payload: unknown }>)[id]?.payload;
    const brief = next ? null : {
      home: { home_country: "IN", home_currency: "INR", default_origin: null },
      trip_essentials: given("trip_essentials"), hard_constraints: given("hard_constraints"), wallet: session.wallet, assumptions: [], delegated_questions: [],
    } as unknown as TripBrief;
    found.session = {
      ...session, answers, brief, version: session.version + 1, current_question: next, status: next ? "interviewing" : "reviewing",
      progress: { ...session.progress, completed: Object.keys(answers).length },
    };
    return HttpResponse.json(current(found));
  })),
  http.post("*/planning/sessions/:sessionId/confirm", ({ params, request }) => withSession(params.sessionId, async (found) => {
    const started = await fetch(beside(request, "/plan"), {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ raw_request: "confirmed trip" }),
    });
    const { job_id } = (await started.json()) as { job_id: string };
    found.session = { ...found.session, status: "planning", planning_job_id: job_id, version: found.session.version + 1 };
    return HttpResponse.json({ ...current(found), job_id }, { status: 202 });
  })),
  http.get("*/planning/sessions/:sessionId/job", ({ params, request }) => withSession(params.sessionId, async (found) => {
    if (!found.session.planning_job_id) return problem(404, "JOB_NOT_STARTED", "Planning has not started");
    const answer = await fetch(beside(request, `/plan/${found.session.planning_job_id}`));
    if (!answer.ok) return answer;
    const job = (await answer.json()) as PlanJobStatus;
    if (job.report && !found.report) found.report = withPriceOptions(job.report);
    return HttpResponse.json({ ...job, report: found.report ?? job.report });
  })),
  http.post("*/planning/sessions/:sessionId/recompute", ({ params, request }) => withSession(params.sessionId, async (found) => {
    const body = (await request.json()) as ConfirmedEditRequest;
    if (found.workspace) return controlled();
    const before = found.report;
    if (!before) return problem(409, "PLAN_RESULT_UNAVAILABLE", "This plan's result is no longer available.");
    const next = await changed(found, body.expected_inventory_revision, await fetch(beside(request, "/plan/recompute"), {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ trip_spec: before.trip_spec, itinerary: before.itinerary, edit: body.edit, previous_freshness: before.freshness }),
    }));
    if (next instanceof Response) return next;
    const revision = body.expected_inventory_revision + 1;
    found.report = { ...next, trace_id: before.trace_id, travel_inventory: before.travel_inventory && { ...before.travel_inventory, inventory_revision: revision } };
    return HttpResponse.json(found.report);
  })),
  http.post("*/planning/sessions/:sessionId/refresh-prose", ({ params, request }) => withSession(params.sessionId, async (found) => {
    const body = (await request.json()) as { expected_inventory_revision: number };
    if (found.workspace) return controlled();
    const before = found.report;
    if (!before) return problem(409, "PLAN_RESULT_UNAVAILABLE", "This plan's result is no longer available.");
    const next = await changed(found, body.expected_inventory_revision, await fetch(beside(request, "/plan/refresh-prose"), {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ trip_spec: before.trip_spec, itinerary: before.itinerary, kernel_result: {}, previous_freshness: before.freshness }),
    }));
    if (next instanceof Response) return next;
    found.report = { ...next, trace_id: before.trace_id, travel_inventory: before.travel_inventory };
    return HttpResponse.json(found.report);
  })),
  http.get("*/planning/sessions/:sessionId/workspace", ({ params }) => withSession(params.sessionId, (found) => found.workspace
    ? workspaceOut(found, found.workspace) : problem(409, "WORKSPACE_NOT_INITIALIZED", "Initialize the post-plan workspace first."))),
  http.post("*/planning/sessions/:sessionId/workspace", ({ params }) => withSession(params.sessionId, (found) => {
    if (!found.report) return problem(409, "PLAN_RESULT_UNAVAILABLE", "the plan result is no longer available");
    found.workspace ??= { version: 1, result: 1, proposals: new Map(), decided: new Map() };
    return workspaceOut(found, found.workspace);
  })),
  http.post("*/planning/sessions/:sessionId/actions", ({ params, request }) => withSession(params.sessionId, async (found) => {
    const body = (await request.json()) as ActionIn;
    const held = found.workspace;
    if (!held) return problem(409, "WORKSPACE_NOT_INITIALIZED", "Initialize the post-plan workspace first.");
    const replay = held.proposals.get(body.client_event_id);
    if (replay) return HttpResponse.json(replay);
    const refused = stale(found, held, body);
    if (refused) return refused;
    held.version += 1;
    const action = body.action ?? route(found, body.text ?? "");
    if (!action) return problem(422, "INTERPRETATION_UNAVAILABLE", "interpretation is unavailable right now");
    const id = `${found.session.id}-proposal-${held.proposals.size + 1}`;
    const proposal: MockProposal = {
      proposal_id: id, operation_id: id, status: "complete", action, decision: null, base: held.result,
      impact: { invalidated_domains: [], affected_dates: [], refetch_domains: [], inventory_reuse: "full", requires_confirmation: false, changes_trip: action.kind === "deterministic_edit", explanation_only: false, limitations: [] },
    };
    held.proposals.set(body.client_event_id, proposal);
    found.session = { ...found.session, version: found.session.version + 1 };
    return HttpResponse.json(proposal);
  })),
  http.post("*/planning/sessions/:sessionId/actions/:proposalId/approve", decide(true)),
  http.post("*/planning/sessions/:sessionId/actions/:proposalId/reject", decide(false)),
];
