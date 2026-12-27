import type { ApiFailure } from "@/lib/api/failure";

export type SaveProblem = {
  message: string;
  /** The way on: do the same thing again, sign in, or open another page. */
  way: { kind: "again" } | { kind: "sign-in" } | { kind: "link"; label: string; href: string } | null;
};

/** What a refused or lost save means for the visitor, and what they can do about it. */
export function saveProblem({ code, message, status }: ApiFailure, sessionId: string): SaveProblem {
  const questions = { kind: "link", label: "Check your answers", href: `/plan/conversation?session=${encodeURIComponent(sessionId)}` } as const;
  if (status === 401) return { message: "Your sign-in has expired, so nothing was saved. Sign in again and come back to this plan.", way: { kind: "sign-in" } };
  if (status === 403) return { message: "We couldn’t confirm this came from you, so nothing was saved. Reload the page and try again.", way: null };
  if (status === null) return { message: "We lost the connection and don’t know if the plan was saved. Try again: it won’t be saved twice.", way: { kind: "again" } };
  switch (code) {
    case "SESSION_NOT_FOUND":
    case "SESSION_EXPIRED":
      return { message: "This plan is no longer here, so it can’t be saved. Make it again to get a fresh one.", way: { kind: "link", label: "Plan it again", href: "/plan" } };
    case "PLAN_RESULT_UNAVAILABLE":
    case "SESSION_NOT_CONFIRMED":
      return { message: "The finished plan is no longer here, so it can’t be saved. Your answers are still here to plan from again.", way: questions };
    case "TRIP_NOT_FOUND":
      return { message: "The saved trip was deleted, so there is nothing to add these changes to.", way: { kind: "link", label: "See your trips", href: "/trips" } };
    case "TRIP_LIMIT_REACHED":
      return { message: "You have as many saved trips as an account can hold. Delete one, then come back and save this plan.", way: { kind: "link", label: "See your trips", href: "/trips" } };
    case "REVISION_LIMIT_REACHED":
      return { message: "This trip has as many saved versions as it can hold, so these changes were not saved.", way: null };
    case "REPORT_TOO_LARGE":
      return { message: "This plan is too large to save.", way: null };
    case "RATE_LIMITED":
      return { message: "Too many requests just now, so nothing was saved. Wait a minute and try again.", way: { kind: "again" } };
    case "STALE_SESSION":
    case "TRIP_REVISION_CONFLICT":
      return { message: "The plan changed somewhere else at the same moment, so nothing was saved. Try again.", way: { kind: "again" } };
    case "WORKSPACE_REVIEW_REQUIRED":
    case "STALE_WORKSPACE":
    case "WORKSPACE_REBUILD_REQUIRED":
      return { message: "This plan has other changes waiting, and what you see here may not be the latest. Nothing was saved.", way: null };
    default:
      return status >= 500
        ? { message: "Saving isn’t working right now. Try again in a moment: it won’t be saved twice.", way: { kind: "again" } }
        : { message: `Nothing was saved. ${message}`, way: { kind: "again" } };
  }
}
