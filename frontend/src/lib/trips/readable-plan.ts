function record(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** Does a stored report still have the parts the plan screen cannot do without? */
export function readablePlan(report: unknown): boolean {
  if (!record(report)) return false;
  const { budget_totals: totals, itinerary, trip_spec: spec } = report;
  return record(totals) && typeof totals.gross_minor === "number" && typeof totals.effective_cost_minor === "number"
    && record(itinerary) && Array.isArray(itinerary.days)
    && record(spec);
}
