/**
 * Which state of a plan this is, from what the server wrote in it: how many changes were made and
 * whether the wording was refreshed since. New dates or a new search start no new count, so the trip
 * itself and its total are part of it. Two reports of one planning run match when these do.
 */
export function planState(report: unknown): string {
  const plan = (report ?? {}) as { trace_id?: string; freshness?: { edit_count?: number; prose?: string } | null;
    trip_spec?: { destination_city?: string; start_date?: string; end_date?: string; travelers?: number } | null; budget_totals?: { gross_minor?: number } | null };
  const trip = plan.trip_spec;
  return `${plan.trace_id ?? ""}:${plan.freshness?.edit_count ?? 0}:${plan.freshness?.prose ?? "fresh"}:${[trip?.destination_city, trip?.start_date, trip?.end_date, trip?.travelers, plan.budget_totals?.gross_minor].join("/")}`;
}
