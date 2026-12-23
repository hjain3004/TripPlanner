"use client";

import { formatDay, nightsBetween } from "@/lib/plan/dates";
import { placeName } from "@/lib/plan/places";
import { usePlanOptions } from "@/lib/plan/use-plan-options";
import { allPlaces } from "@/lib/trips/trip-text";

export interface TripSketch {
  origin: string;
  destination: string;
  startDate: string;
  endDate: string;
  travelers: number | null;
}

/** The trip as it stands, on the picture side of a form. It repeats answers and never adds to them. */
export function TripSoFar({ wizard }: { wizard: TripSketch }) {
  const { data: options } = usePlanOptions();
  const places = allPlaces(options);
  const to = placeName(places, wizard.destination);
  const from = placeName(places, wizard.origin);
  const nights = nightsBetween(wizard.startDate, wizard.endDate);
  const dates = wizard.startDate && wizard.endDate && nights && nights > 0
    ? `${formatDay(wizard.startDate)} to ${formatDay(wizard.endDate, true)}, ${nights} nights`
    : null;
  const party = wizard.travelers ? (wizard.travelers === 1 ? "1 traveler" : `${wizard.travelers} travelers`) : null;
  return (
    <div aria-hidden="true">
      <p className="text-[28px] font-semibold leading-[1.1] tracking-[-0.028em] lg:text-[44px]">{to || "Where to?"}</p>
      <div className="mt-2 space-y-0.5 text-[15px] text-on-deep lg:text-[17px]">
        {from ? <p>From {from}</p> : null}
        {dates ? <p className="tabular-nums">{dates}</p> : null}
        {party ? <p className="max-lg:hidden">{party}</p> : null}
      </div>
    </div>
  );
}
