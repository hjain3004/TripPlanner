"use client";

import { ChoiceDialog, type ChoiceProps } from "@/components/product/plan/stay-choice-dialog";
import { FlightChoice } from "@/components/product/plan/flight-choice";

/** The other hotels kept for this plan. */
export function StayChoice(props: ChoiceProps) {
  return <ChoiceDialog {...props} domain="hotel" title={(quote) => quote.property_name ?? "Hotel"} detail={(quote) => quote.room_name ? [quote.room_name] : []} />;
}

/** Ways to swap the flight or hotel the planner picked. Nothing is offered when the plan has neither. */
export function PriceChoices(props: ChoiceProps) {
  const kept = props.report.travel_inventory;
  if (!kept?.hotel && !kept?.flight) return null;
  return (
    <div className="-mt-10 flex flex-wrap gap-4" data-testid="price-choices">
      {kept.flight ? <FlightChoice {...props} /> : null}
      {kept.hotel ? <StayChoice {...props} /> : null}
    </div>
  );
}
