/**
 * Which state of a plan this is, from what the server wrote in it: how many changes were made and
 * whether the wording was refreshed since. Two reports of one planning run match when these do.
 */
export function planState(report: unknown): string {
  const plan = (report ?? {}) as { trace_id?: string; freshness?: { edit_count?: number; prose?: string } | null };
  return `${plan.trace_id ?? ""}:${plan.freshness?.edit_count ?? 0}:${plan.freshness?.prose ?? "fresh"}`;
}
