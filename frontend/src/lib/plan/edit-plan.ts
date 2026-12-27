import {
  recomputeConfirmedSessionPlanningSessionsSessionIdRecomputePost,
  recomputePlanPlanRecomputePost,
  refreshConfirmedSessionProsePlanningSessionsSessionIdRefreshProsePost,
  refreshProsePlanPlanRefreshProsePost,
  type ConfirmedEditRequest,
  type FinalReport,
} from "@/lib/api";
import { apiClient, csrfHeaders } from "@/lib/api/client-config";
import { failureFrom, unwrap } from "@/lib/api/failure";
import { editInWorkspace } from "@/lib/plan/plan-chat-workspace";
import type { PlanSource } from "@/lib/plan/use-plan-job";

export type PlanEdit = ConfirmedEditRequest["edit"];

/** Which state of the plan a change was made on; the server refuses it when that is no longer the latest. */
const revisionOf = (report: FinalReport) => report.travel_inventory?.inventory_revision ?? 1;

/**
 * Changes a plan and returns the server's new version of it. A guided plan is changed where the
 * server keeps it, so what is on screen is what gets saved. A quick plan made without an account
 * is kept nowhere, so the page sends the parts and gets them back.
 */
export async function editPlan(source: PlanSource, report: FinalReport, edit: PlanEdit): Promise<FinalReport> {
  try {
    return await editDirectly(source, report, edit);
  } catch (error) {
    // Once a change was asked for in words, or hotels and flights were compared, the server takes changes through its versioned copy only.
    if (source.kind === "session" && failureFrom(error).code === "WORKSPACE_REVIEW_REQUIRED") return editInWorkspace(source.id, report, edit);
    throw error;
  }
}

async function editDirectly(source: PlanSource, report: FinalReport, edit: PlanEdit): Promise<FinalReport> {
  return unwrap(source.kind === "session"
    ? await recomputeConfirmedSessionPlanningSessionsSessionIdRecomputePost({
        client: apiClient, headers: csrfHeaders(), path: { session_id: source.id },
        body: { edit, expected_inventory_revision: revisionOf(report) },
      })
    : await recomputePlanPlanRecomputePost({
        client: apiClient, headers: csrfHeaders(),
        body: { job_id: source.id, trip_spec: report.trip_spec, itinerary: report.itinerary, edit, previous_freshness: report.freshness },
      }));
}

/** Rewrites the plan's explanation after changes. Figures and days stay as they are. */
export async function refreshPlanWords(source: PlanSource, report: FinalReport): Promise<FinalReport> {
  return unwrap(source.kind === "session"
    ? await refreshConfirmedSessionProsePlanningSessionsSessionIdRefreshProsePost({
        client: apiClient, headers: csrfHeaders(), path: { session_id: source.id },
        body: { expected_inventory_revision: revisionOf(report) },
      })
    : await refreshProsePlanPlanRefreshProsePost({
        client: apiClient, headers: csrfHeaders(),
        body: {
          job_id: source.id,
          trip_spec: report.trip_spec,
          itinerary: report.itinerary,
          kernel_result: { optimizer_result: report.optimizer_result, transfer_advice: report.transfer_advice },
          previous_freshness: report.freshness,
        },
      }));
}

export type EditProblem = { message: string; way: "again" | "sign-in" | "reload-plan" | null };

/** What a refused change means for the visitor, and what helps. */
export function editProblem(error: unknown): EditProblem {
  const { code, message, status } = failureFrom(error);
  if (code === "CHANGED_NOT_SHOWN") return { message: "Your change was made, but we couldn’t load the new plan. Load it to see the change.", way: "reload-plan" };
  if (status === 401) return { message: "Your sign-in has expired, so the plan was not changed. Sign in again and come back to it.", way: "sign-in" };
  if (code === "WORKSPACE_REVIEW_REQUIRED") return { message: "The explanation can’t be rewritten after this kind of change. The days and prices shown are up to date.", way: null };
  if (code === "INVALID_ACTION") return { message: "That change does not fit your current plan, so nothing was changed.", way: null };
  if (code === "INVENTORY_REVIEW_REQUIRED" || code === "STALE_WORKSPACE" || code === "OPERATION_IN_PROGRESS") return { message: "This plan was changed somewhere else, such as another tab. Load the latest version before changing it.", way: "reload-plan" };
  if (status === 404 || status === 410) return { message: "This plan is no longer here, so it can’t be changed. Make it again to get a fresh one.", way: null };
  if (code === "RETAINED_PRICES_UNAVAILABLE") return { message: "The saved prices for this plan are no longer here, so it was not changed. Make the plan again to get a fresh one.", way: null };
  if (code === "INVALID_EDIT") return { message, way: null };
  if (code === "RATE_LIMITED" || status === 429) return { message: "Too many changes just now. Wait a minute and try again.", way: "again" };
  return { message: `The plan was not changed. ${message}`, way: "again" };
}
