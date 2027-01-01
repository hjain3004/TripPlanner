"use client";

import { UsersIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Stepper } from "@/components/ui/stepper";
import { DateRangeFields } from "@/components/product/dates/date-fields";
import { CityPicker } from "@/components/product/plan/city-picker";
import type { PlanOptionsOut } from "@/lib/api";
import { today } from "@/lib/plan/dates";
import { usePlanOptions } from "@/lib/plan/use-plan-options";
import { basicsErrors, type TripBasics } from "@/lib/wizard/validate";
import type { StructuredAnswerValue } from "./conversational-types";

const text = (value: unknown) => (typeof value === "string" ? value : "");

export function basicsFromAnswer(value: StructuredAnswerValue): TripBasics {
  const travelers = value.travelers;
  return {
    origin: text(value.origin),
    destination: text(value.destination),
    startDate: text(value.start_date),
    endDate: text(value.end_date),
    travelers: typeof travelers === "number" && travelers > 0 ? travelers : null,
  };
}

/** The first thing still wrong with the trip, or null when it can be sent. */
export function tripProblem(value: StructuredAnswerValue, options: PlanOptionsOut): string | null {
  return Object.values(basicsErrors(basicsFromAnswer(value), options, today()))[0] ?? null;
}

export function TripEssentialsControl({ id, label, value, onChange, disabled, describedBy }: {
  id: string;
  label: string;
  value: StructuredAnswerValue;
  onChange: (value: StructuredAnswerValue) => void;
  disabled?: boolean;
  describedBy?: string;
}) {
  const trip = basicsFromAnswer(value);
  const options = usePlanOptions([trip.origin, trip.destination]);
  if (options.isPending) return <div role="status" aria-label="Loading cities"><Skeleton className="h-40 w-full" /></div>;
  if (options.isError) {
    return (
      <div role="alert" className="rounded-lg border border-warning/50 bg-warning/10 px-5 py-4 text-[15px]">
        <p>We couldn&rsquo;t load the list of cities.</p>
        <Button type="button" variant="outline" className="mt-3 min-h-11" onClick={() => void options.refetch()}>Try again</Button>
      </div>
    );
  }
  const set = (patch: StructuredAnswerValue) => onChange({ ...value, ...patch });
  const errors = basicsErrors(trip, options.data, today());
  // Say what is wrong with something already entered; an empty box is not a mistake yet.
  const shown = {
    destination: trip.destination ? errors.destination : undefined,
    startDate: trip.startDate ? errors.startDate : undefined,
    endDate: trip.endDate ? errors.endDate : undefined,
    travelers: value.travelers ? errors.travelers : undefined,
  };
  const { min_nights: least, max_nights: most, max_travelers: maxTravelers } = options.data;
  return (
    <fieldset className="space-y-3" aria-label={label} aria-describedby={describedBy} disabled={disabled}>
      <legend className="sr-only">{label}</legend>
      <div className="grid gap-3 sm:grid-cols-2">
        <CityPicker id={`${id}-origin`} leaving label="Leaving from" options={options.data.origins} value={trip.origin} onChange={(origin) => set({ origin })} disabled={disabled} />
        <CityPicker id={`${id}-destination`} label="Going to" options={options.data.destinations} value={trip.destination} onChange={(destination) => set({ destination })} error={shown.destination} disabled={disabled} />
      </div>
      <DateRangeFields
        startId={`${id}-start`}
        endId={`${id}-end`}
        start={trip.startDate}
        end={trip.endDate}
        minNights={least}
        maxNights={most}
        onChange={({ start, end }) => set({ ...(start !== undefined && { start_date: start }), ...(end !== undefined && { end_date: end }) })}
        startError={shown.startDate}
        endError={shown.endDate}
        disabled={disabled}
      />
      <div className="grid gap-3 sm:grid-cols-2">
        <Stepper id={`${id}-travelers`} label="Travelers" icon={<UsersIcon />} min={1} max={maxTravelers} value={trip.travelers} onChange={(travelers) => set({ travelers: travelers ?? 0 })} error={shown.travelers} disabled={disabled} />
        <Stepper id={`${id}-flex`} label="Days you could shift either way" min={0} max={14} value={typeof value.date_flexibility_days === "number" ? value.date_flexibility_days : 0} onChange={(days) => set({ date_flexibility_days: Math.min(14, Math.max(0, days ?? 0)) })} disabled={disabled} />
      </div>
    </fieldset>
  );
}
