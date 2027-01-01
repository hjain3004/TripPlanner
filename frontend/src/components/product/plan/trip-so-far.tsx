"use client";

import { formatDay, nightsBetween } from "@/lib/plan/dates";
import { CABINS } from "@/lib/plan/linked-answers";
import { placeName } from "@/lib/plan/places";
import { usePlanOptions } from "@/lib/plan/use-plan-options";
import { allPlaces } from "@/lib/trips/trip-text";
import type { WizardData } from "@/lib/wizard/types";

export interface TripSketch {
  origin: string;
  destination: string;
  startDate: string;
  endDate: string;
  travelers: number | null;
  cabin?: WizardData["cabin"];
}

/** The name rises letter by letter, and is never cut off on the way. Words stay whole. */
function Letters({ text }: { text: string }) {
  let nth = 0;
  return text.split(" ").map((word, index) => (
    <span key={index}>{index > 0 ? " " : null}<span className="letters inline-block whitespace-nowrap">{[...word].map((letter, at) => <span key={at} className="inline-block" style={{ animationDelay: `${nth++ * 28}ms` }}>{letter}</span>)}</span></span>
  ));
}

/** The trip as it stands, on the picture side of a form. It repeats answers and never adds to them. The name shrinks to fit a narrow side. */
export function TripSoFar({ wizard }: { wizard: TripSketch }) {
  const { data: options } = usePlanOptions([wizard.origin, wizard.destination]);
  const places = allPlaces(options);
  const to = placeName(places, wizard.destination);
  const from = placeName(places, wizard.origin);
  const nights = nightsBetween(wizard.startDate, wizard.endDate);
  const dates = wizard.startDate && wizard.endDate && nights && nights > 0
    ? `${formatDay(wizard.startDate)} to ${formatDay(wizard.endDate, true)}, ${nights} nights`
    : null;
  const party = wizard.travelers ? (wizard.travelers === 1 ? "1 traveler" : `${wizard.travelers} travelers`) : null;
  return (
    <div aria-hidden="true" className="@container">
      <p className="font-display display-hero text-[40px] leading-none lg:text-[length:min(var(--text-hero),20cqi)]"><Letters key={to} text={to || "Where to?"} /></p>
      <div className="mt-3 space-y-0.5 text-[16px] text-on-deep lg:text-[19px]">
        {from ? <p>From {from}</p> : null}
        {dates ? <p className="tabular-nums">{dates}</p> : null}
        {party ? <p className="max-lg:hidden">{party}</p> : null}
        {wizard.cabin ? <p className="max-lg:hidden">{CABINS[wizard.cabin].name}, by the window</p> : null}
      </div>
    </div>
  );
}
