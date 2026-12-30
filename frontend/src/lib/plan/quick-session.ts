import {
  answerSessionPlanningSessionsSessionIdAnswersPost,
  confirmSessionPlanningSessionsSessionIdConfirmPost,
  createSessionPlanningSessionsPost,
  readSessionPlanningSessionsSessionIdGet,
  type AnswerRequest,
  type QuestionId,
  type SessionOut,
} from "@/lib/api";
import { apiClient, csrfHeaders } from "@/lib/api/client-config";
import { failureFrom, unwrap } from "@/lib/api/failure";
import { CABINS } from "@/lib/plan/linked-answers";
import type { WizardData } from "@/lib/wizard/types";

/** Whether the visitor named something the plan must work around. The server never assumes this answer. */
export type MustPlanAround = "nothing" | "something";

/** Where the visitor goes next: to the plan, or to the guided questions when those need them. */
export type QuickStart = { sessionId: string; next: "plan" | "questions" };

export const rentalChoiceVisible = (signedIn: boolean, flag: string | undefined) => signedIn && flag === "1";

/** What the quick form knows about one guided question; `null` leaves it to the planner. */
export function quickAnswer(question: QuestionId, wizard: WizardData): AnswerRequest["payload"] {
  switch (question) {
    case "trip_essentials":
      return { origin: wizard.origin, destination: wizard.destination, start_date: wizard.startDate, end_date: wizard.endDate, travelers: wizard.travelers ?? 1 };
    case "budget_and_objective":
      return { budget_minor: null, currency: "INR", travel_style: wizard.budgetStyle, objective: "balanced", points_priority: "best_value" };
    case "flight_preferences":
      return wizard.cabin ? { cabin: CABINS[wizard.cabin].asked, schedule: "no_preference", seat: "window" } : null;
    case "stay_preferences":
      return wizard.stay === "rental" ? { lodging_styles: ["vacation_rental"], neighborhood_priorities: [], room_count: 1, room_needs: [], location_price_tradeoff: "no_preference" } : null;
    case "daily_rhythm":
      return { pace: wizard.pace, day_start: "no_preference", evening_style: "no_preference", day_trip_appetite: "no_preference" };
    case "experiences_and_food":
      return { interests: wizard.interests, iconic_local_balance: "no_preference" };
    case "hard_constraints":
      return { has_constraints: false };
    default:
      return null;
  }
}

// Eight fixed questions and at most four more, with room to spare.
const MOST_ANSWERS = 20;

/**
 * Starts a signed-in visitor's quick plan as a trip of their own, by giving the guided questions
 * the form's answers. That is what lets the plan be changed, saved and planned again later.
 * `resume` carries on with an earlier attempt that stopped halfway.
 */
export async function startQuickSession(wizard: WizardData, around: MustPlanAround, resume: string | null, onSession: (id: string) => void): Promise<QuickStart> {
  const headers = csrfHeaders();
  let session: SessionOut;
  try {
    session = unwrap(resume
      ? await readSessionPlanningSessionsSessionIdGet({ client: apiClient, path: { session_id: resume } })
      : await createSessionPlanningSessionsPost({ client: apiClient, headers }));
  } catch (error) {
    const { status } = failureFrom(error);
    if (resume && (status === 404 || status === 410)) return startQuickSession(wizard, around, null, onSession);
    throw error;
  }
  onSession(session.id);
  const path = { session_id: session.id };
  if (session.planning_job_id) return { sessionId: session.id, next: "plan" };

  for (let count = 0; session.current_question && count < MOST_ANSWERS; count += 1) {
    const id = session.current_question.id as QuestionId;
    if (id === "hard_constraints" && around === "something") return { sessionId: session.id, next: "questions" };
    const payload = quickAnswer(id, wizard);
    session = unwrap(await answerSessionPlanningSessionsSessionIdAnswersPost({
      client: apiClient, path, headers,
      body: { question_id: id, expected_version: session.version, delegated: payload === null, payload, client_event_id: crypto.randomUUID() },
    }));
  }
  // Anything still open, such as answers that disagree, is for the visitor to settle.
  if (!session.brief || (session.contradictions ?? []).length > 0) return { sessionId: session.id, next: "questions" };
  unwrap(await confirmSessionPlanningSessionsSessionIdConfirmPost({
    client: apiClient, path, headers,
    body: { expected_version: session.version, brief: session.brief, client_event_id: crypto.randomUUID() },
  }));
  return { sessionId: session.id, next: "plan" };
}
