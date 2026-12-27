"use client";

import { ChoiceDialog, type ChoiceProps } from "@/components/product/plan/stay-choice-dialog";
import { formatAirportTime } from "@/lib/plan/dates";

/** The other flights kept for this plan, and prices that were only seen for the route. */
export function FlightChoice(props: ChoiceProps) {
  return (
    <ChoiceDialog
      {...props}
      domain="flight"
      title={(quote) => [...new Set((quote.flight_segments ?? []).map((leg) => leg.marketing_airline))].join(" and ") || "Flight"}
      detail={(quote) => (quote.flight_segments ?? []).map((leg) => `${leg.flight_number}: ${leg.origin} to ${leg.destination}, ${formatAirportTime(leg.departure_at)} to ${formatAirportTime(leg.arrival_at)} (local times)`)}
    />
  );
}
