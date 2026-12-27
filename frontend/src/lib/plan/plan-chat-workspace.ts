import {
  approveActionPlanningSessionsSessionIdActionsProposalIdApprovePost,
  getWorkspacePlanningSessionsSessionIdWorkspaceGet,
  initializeWorkspacePlanningSessionsSessionIdWorkspacePost,
  proposeActionPlanningSessionsSessionIdActionsPost,
  readSessionPlanningSessionsSessionIdGet,
  rejectActionPlanningSessionsSessionIdActionsProposalIdRejectPost,
  type ActionProposalOut,
  type ConfirmedEditRequest,
  type FinalReport,
  type PostPlanWorkspaceOut,
} from "@/lib/api";
import { apiClient, csrfHeaders } from "@/lib/api/client-config";
import { ApiError, failureFrom, unwrap } from "@/lib/api/failure";
import { planState } from "@/lib/trips/plan-state";
import { readablePlan } from "@/lib/trips/readable-plan";

/**
 * The server's versioned copy of a finished guided plan. It is made on the first typed request, from
 * the plan as it is then. From that moment the server changes and saves the plan only through this
 * copy, so every screen that shows, edits or saves a guided plan has to go through here.
 */
export type PlanWorkspace = { version: number; resultId: string; report: FinalReport };

/** A typed request, or an exact change picked from a list. */
export type PlanAsk = { text: string } | { action: Record<string, unknown> };

const changedElsewhere = () => new ApiError({ code: "STALE_WORKSPACE", status: 409, message: "This plan was changed somewhere else, such as another tab." });

function workspaceFrom(out: PostPlanWorkspaceOut): PlanWorkspace {
  if (!readablePlan(out.report)) throw new ApiError({ code: "WORKSPACE_REBUILD_REQUIRED", status: 409, message: "This plan can’t be read any more." });
  return { version: out.version, resultId: out.current_result_id, report: out.report as unknown as FinalReport };
}

/** The plan's versioned copy, or `null` while nobody has asked for one. */
export async function readWorkspace(sessionId: string): Promise<PlanWorkspace | null> {
  try {
    return workspaceFrom(unwrap(await getWorkspacePlanningSessionsSessionIdWorkspaceGet({ client: apiClient, path: { session_id: sessionId } })));
  } catch (error) {
    if (failureFrom(error).code === "WORKSPACE_NOT_INITIALIZED") return null;
    throw error;
  }
}

/** The versioned copy, made now if there is none. Making it twice gives the same one back. */
export async function openWorkspace(sessionId: string): Promise<PlanWorkspace> {
  return await readWorkspace(sessionId) ?? workspaceFrom(unwrap(await initializeWorkspacePlanningSessionsSessionIdWorkspacePost({
    client: apiClient, headers: csrfHeaders(), path: { session_id: sessionId }, body: { source: "job" },
  })));
}

async function versions(sessionId: string, held: PlanWorkspace) {
  const session = unwrap(await readSessionPlanningSessionsSessionIdGet({ client: apiClient, path: { session_id: sessionId } }));
  return { expected_session_version: session.version, expected_workspace_version: held.version };
}

/** Works out what a request would change. The plan stays as it is until the answer is approved. */
export async function proposeChange(sessionId: string, shown: FinalReport, ask: PlanAsk, eventId: string): Promise<ActionProposalOut> {
  const held = await openWorkspace(sessionId);
  if (planState(held.report) !== planState(shown)) throw changedElsewhere();
  return unwrap(await proposeActionPlanningSessionsSessionIdActionsPost({
    client: apiClient, headers: csrfHeaders(), path: { session_id: sessionId },
    body: { client_event_id: eventId, ...await versions(sessionId, held), ...ask },
  }));
}

/** Applies or drops a proposal. The same `eventId` sent again repeats the answer, not the change. */
export async function decideChange(sessionId: string, proposalId: string, approve: boolean, eventId: string): Promise<void> {
  const send = approve
    ? approveActionPlanningSessionsSessionIdActionsProposalIdApprovePost
    : rejectActionPlanningSessionsSessionIdActionsProposalIdRejectPost;
  unwrap(await send({
    client: apiClient, headers: csrfHeaders(), path: { session_id: sessionId, proposal_id: proposalId },
    body: { client_event_id: eventId, ...await versions(sessionId, await openWorkspace(sessionId)) },
  }));
}

/** A change made with the day-by-day controls, on a plan that already has a versioned copy. */
export async function editInWorkspace(sessionId: string, shown: FinalReport, edit: ConfirmedEditRequest["edit"]): Promise<FinalReport> {
  const proposal = await proposeChange(sessionId, shown, { action: { kind: "deterministic_edit", edit } }, crypto.randomUUID());
  await decideChange(sessionId, proposal.proposal_id, true, crypto.randomUUID());
  const changed = await openWorkspace(sessionId).catch(() => { throw new ApiError({ code: "CHANGED_NOT_SHOWN", status: null, message: "The change was made, but the new plan could not be loaded." }); });
  return changed.report;
}

/** Which version a save must take, so what is on screen is what is saved. Empty for a plan with no versioned copy. */
export async function versionToSave(sessionId: string, shown: FinalReport): Promise<{ source_result_id?: string; expected_workspace_version?: number }> {
  const held = await readWorkspace(sessionId);
  if (!held) return {};
  if (planState(held.report) !== planState(shown)) throw changedElsewhere();
  return { source_result_id: held.resultId, expected_workspace_version: held.version };
}
