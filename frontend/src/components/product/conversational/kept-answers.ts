import { failureFrom } from "@/lib/api/failure";
import type { AnswerValue } from "./conversational-types";

/** Going back makes the server let go of an answer. The page still knows it, so the question comes back filled in. */
export function keepAnswers<T extends object>(before: T, now: T): T {
  return { ...before, ...now };
}

/** The server's own sentence when it was written for the traveler, otherwise the page's. */
export function answerProblem(error: unknown, otherwise: string): string {
  const failure = failureFrom(error);
  return failure.code === "PARTY_MISMATCH" ? failure.message : otherwise;
}

/** Who is going starts from the number of travelers already given, so the two answers agree from the first. */
export function travelersGiven(trip: unknown): number | undefined {
  const travelers = (trip as { travelers?: unknown } | null | undefined)?.travelers;
  return typeof travelers === "number" ? travelers : undefined;
}

/** What a question starts from before anything is answered. One traveler is shown, so one traveler is what is sent. */
export function startingAnswer(questionId: string): AnswerValue {
  return questionId === "trip_essentials" ? { travelers: 1 } : null;
}
