"use client";

import { useState } from "react";
import { CityPicker } from "@/components/product/plan/city-picker";
import { DateRangeFields } from "@/components/product/dates/date-fields";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Stepper } from "@/components/ui/stepper";
import { today } from "@/lib/plan/dates";
import { usePlanOptions } from "@/lib/plan/use-plan-options";
import type { WizardData } from "@/lib/wizard/types";
import { basicsErrors, type BasicsErrors } from "@/lib/wizard/validate";

const BOX = "rounded-xl bg-surface p-3 text-text shadow-3 [&_[data-slot=field-icon]]:hidden [&_[role=combobox]]:text-[18px]";
const FIRST = { origin: "bar-origin", destination: "bar-destination", startDate: "bar-start", endDate: "bar-end", travelers: "bar-travelers" } as const;

/** Where, when and how many, written straight onto the view. It hands over to the rest of the quick form. */
export function TripBar({ wizard, onChange, onDone }: { wizard: WizardData; onChange: (next: WizardData) => void; onDone: () => void }) {
  const { data: options, isPending } = usePlanOptions([wizard.origin, wizard.destination]);
  const [errors, setErrors] = useState<BasicsErrors>({});
  // As tall as the bar it stands in for, so that nothing below it jumps.
  if (isPending) return <div role="status" aria-label="Loading cities" className={BOX}><Skeleton className="h-[486px] w-full sm:h-[250px] xl:h-[78px]" /></div>;
  if (!options) return null;
  const update = (patch: Partial<WizardData>) => {
    onChange({ ...wizard, ...patch });
    setErrors((now) => Object.fromEntries(Object.entries(now).filter(([field]) => !(field in patch))));
  };
  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    const found = basicsErrors(wizard, options, today());
    setErrors(found);
    const first = (Object.keys(FIRST) as (keyof typeof FIRST)[]).find((field) => found[field]);
    if (first) document.getElementById(FIRST[first])?.focus();
    else onDone();
  };
  return (
    <form noValidate aria-label="Your trip" onSubmit={submit} className={BOX}>
      <div className="grid items-start gap-2 sm:grid-cols-2 xl:grid-cols-[minmax(0,1.1fr)_minmax(0,1.1fr)_minmax(0,2.2fr)_minmax(0,1.1fr)_auto]">
        <CityPicker id={FIRST.origin} leaving label="Leaving from" options={options.origins} value={wizard.origin} onChange={(origin) => update({ origin })} error={errors.origin} />
        <CityPicker id={FIRST.destination} label="Going to" options={options.destinations} value={wizard.destination} onChange={(destination) => update({ destination })} error={errors.destination} />
        <DateRangeFields
          className="gap-2 sm:col-span-2 xl:col-span-1"
          startId={FIRST.startDate}
          endId={FIRST.endDate}
          start={wizard.startDate}
          end={wizard.endDate}
          minNights={options.min_nights}
          maxNights={options.max_nights}
          onChange={({ start, end }) => update({ ...(start !== undefined && { startDate: start }), ...(end !== undefined && { endDate: end }) })}
          startError={errors.startDate}
          endError={errors.endDate}
        />
        <Stepper id={FIRST.travelers} label="Travelers" min={1} max={options.max_travelers} value={wizard.travelers} onChange={(travelers) => update({ travelers })} error={errors.travelers} />
        <Button type="submit" size="lg" className="h-[78px] rounded-lg px-7 text-[17px] max-sm:h-14">Plan it</Button>
      </div>
    </form>
  );
}
