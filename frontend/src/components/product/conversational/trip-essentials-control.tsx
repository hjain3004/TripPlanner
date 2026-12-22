"use client";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { CityPicker } from "@/components/product/plan/city-picker";
import type { PlanOptionsOut } from "@/lib/api";
import { addDays, nightsBetween, today } from "@/lib/plan/dates";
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

const FIELD = "h-12 rounded-none bg-surface text-base md:text-base";
const LABEL = "mb-1.5 block text-[13px] font-semibold text-text";

export function TripEssentialsControl({ id, label, value, onChange, disabled, describedBy }: {
  id: string;
  label: string;
  value: StructuredAnswerValue;
  onChange: (value: StructuredAnswerValue) => void;
  disabled?: boolean;
  describedBy?: string;
}) {
  const options = usePlanOptions();
  if (options.isPending) return <div role="status" aria-label="Loading cities"><Skeleton className="h-40 w-full" /></div>;
  if (options.isError) {
    return (
      <div role="alert" className="border-2 border-warning bg-accent-2 px-5 py-4 text-[15px]">
        <p>We couldn&rsquo;t load the list of cities.</p>
        <Button type="button" variant="outline" className="mt-3 min-h-11" onClick={() => void options.refetch()}>Try again</Button>
      </div>
    );
  }
  const trip = basicsFromAnswer(value);
  const set = (patch: StructuredAnswerValue) => onChange({ ...value, ...patch });
  const errors = basicsErrors(trip, options.data, today());
  // Say what is wrong with something already entered; an empty box is not a mistake yet.
  const shown = {
    destination: trip.destination ? errors.destination : undefined,
    startDate: trip.startDate ? errors.startDate : undefined,
    endDate: trip.endDate ? errors.endDate : undefined,
    travelers: value.travelers ? errors.travelers : undefined,
  };
  const nights = nightsBetween(trip.startDate, trip.endDate);
  const { min_nights: least, max_nights: most, max_travelers: maxTravelers } = options.data;
  return (
    <fieldset className="space-y-5" aria-label={label} aria-describedby={describedBy} disabled={disabled}>
      <legend className="sr-only">{label}</legend>
      <div className="grid gap-5 sm:grid-cols-2">
        <CityPicker id={`${id}-origin`} label="Leaving from" options={options.data.origins} value={trip.origin} onChange={(origin) => set({ origin })} disabled={disabled} />
        <CityPicker id={`${id}-destination`} label="Going to" options={options.data.destinations} value={trip.destination} onChange={(destination) => set({ destination })} error={shown.destination} disabled={disabled} />
        <div>
          <label htmlFor={`${id}-start`} className={LABEL}>Leave on</label>
          <Input id={`${id}-start`} type="date" min={today()} value={trip.startDate} onChange={(event) => set({ start_date: event.target.value })} aria-invalid={shown.startDate ? true : undefined} className={FIELD} />
          {shown.startDate ? <p role="alert" className="mt-1.5 text-[13px] text-danger">{shown.startDate}</p> : null}
        </div>
        <div>
          <label htmlFor={`${id}-end`} className={LABEL}>Come back on</label>
          <Input id={`${id}-end`} type="date" min={trip.startDate ? addDays(trip.startDate, least) : today()} max={trip.startDate ? addDays(trip.startDate, most) : undefined} value={trip.endDate} onChange={(event) => set({ end_date: event.target.value })} aria-invalid={shown.endDate ? true : undefined} className={FIELD} />
          <p role={shown.endDate ? "alert" : undefined} className={shown.endDate ? "mt-1.5 text-[13px] text-danger" : "mt-1.5 text-[13px] text-text-muted"}>{shown.endDate ?? (nights ? `${nights} nights` : `${least} to ${most} nights`)}</p>
        </div>
        <div>
          <label htmlFor={`${id}-travelers`} className={LABEL}>Travelers</label>
          <Input id={`${id}-travelers`} type="number" inputMode="numeric" min={1} max={maxTravelers} value={trip.travelers ?? ""} onChange={(event) => set({ travelers: Number(event.target.value) || 0 })} aria-invalid={shown.travelers ? true : undefined} className={FIELD} />
          {shown.travelers ? <p role="alert" className="mt-1.5 text-[13px] text-danger">{shown.travelers}</p> : null}
        </div>
        <div>
          <label htmlFor={`${id}-flex`} className={LABEL}>Days you could shift either way</label>
          <Input id={`${id}-flex`} type="number" inputMode="numeric" min={0} max={14} value={typeof value.date_flexibility_days === "number" ? value.date_flexibility_days : ""} onChange={(event) => set({ date_flexibility_days: Math.min(14, Math.max(0, Number(event.target.value) || 0)) })} className={FIELD} />
        </div>
      </div>
    </fieldset>
  );
}
