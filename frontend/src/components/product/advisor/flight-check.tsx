"use client";

import { useState } from "react";
import { UsersIcon } from "lucide-react";
import { LABEL, Notice } from "@/components/product/advisor/advisor-parts";
import { CABINS, FlightOptions } from "@/components/product/advisor/flight-options";
import { DateField } from "@/components/product/dates/date-fields";
import { CityPicker } from "@/components/product/plan/city-picker";
import { Field } from "@/components/product/advisor/hotel-check";
import { Button } from "@/components/ui/button";
import { Picker } from "@/components/ui/picker";
import { Stepper } from "@/components/ui/stepper";
import { AIRPORT_OPTIONS } from "@/lib/advisor/airports";
import type { Cabin } from "@/lib/advisor/answers";
import { rupeesToMinor, wholeNumber } from "@/lib/advisor/form";
import type { FlightSearch, Held } from "@/lib/advisor/use-advisor";
import type { PlaceOption, PlanOptionsOut } from "@/lib/api";
import { today } from "@/lib/plan/dates";

const MOST_TRAVELERS = 9;
/** The same search box as the planner, over the airports we have award charts for. */
const AIRPORTS: PlaceOption[] = AIRPORT_OPTIONS.map(({ code, name }) => ({ code, name, country_code: "", country_name: null, state_name: null, airports: [code], available: true, prices_available: true, can_start: true }));

export type FlightForm = { origin: string; destination: string; cabin: Cabin; date: string; travelers: string; cash: string };
export const EMPTY_FLIGHT: FlightForm = { origin: "DEL", destination: "", cabin: "economy", date: "", travelers: "1", cash: "" };

type Errors = Partial<Record<"origin" | "destination" | "date" | "travelers" | "cash", string>>;

export function FlightCheck({ form, onForm, held, options }: { form: FlightForm; onForm: (form: FlightForm) => void; held: Held; options?: PlanOptionsOut }) {
  const [errors, setErrors] = useState<Errors>({});
  const [search, setSearch] = useState<Omit<FlightSearch, "held"> | null>(null);
  const set = (field: keyof FlightForm) => (event: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => {
    onForm({ ...form, [field]: event.target.value });
    setErrors((now) => ({ ...now, [field]: undefined }));
  };

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    const travelers = wholeNumber(form.travelers);
    const cashMinor = rupeesToMinor(form.cash);
    const found: Errors = {
      origin: form.origin ? undefined : "Choose where you are leaving from",
      destination: !form.destination ? "Choose where you are going" : form.destination === form.origin ? "Choose a different city from the one you leave" : undefined,
      date: !form.date ? "Choose a date" : form.date < today() ? "Choose a date that has not passed" : undefined,
      travelers: travelers && travelers <= MOST_TRAVELERS ? undefined : `Type a number from 1 to ${MOST_TRAVELERS}`,
      cash: form.cash.trim() && !cashMinor ? "Type an amount in rupees, or leave it empty" : undefined,
    };
    setErrors(found);
    const first = (["origin", "destination", "date", "travelers", "cash"] as const).find((field) => found[field]);
    if (first) return document.getElementById(`flight-${first}`)?.focus();
    if (travelers) setSearch({ origin: form.origin, destination: form.destination, cabin: form.cabin, date: form.date, travelers, cashMinor });
  };

  const put = (field: keyof FlightForm, value: string) => {
    onForm({ ...form, [field]: value });
    setErrors((now) => ({ ...now, [field]: undefined }));
  };
  return (
    <div className="grid gap-x-16 gap-y-10 lg:grid-cols-[minmax(0,420px)_minmax(0,1fr)]">
      <form noValidate onSubmit={submit} className="space-y-3">
        <CityPicker id="flight-origin" leaving label="Flying from" listed options={AIRPORTS} value={form.origin} onChange={(code) => put("origin", code)} error={errors.origin} />
        <CityPicker id="flight-destination" label="Flying to" listed options={AIRPORTS} value={form.destination} onChange={(code) => put("destination", code)} error={errors.destination} />
        <DateField id="flight-date" label="Date" value={form.date} onChange={(day) => put("date", day)} error={errors.date} />
        <Stepper id="flight-travelers" label="Travelers" icon={<UsersIcon />} min={1} max={MOST_TRAVELERS} value={wholeNumber(form.travelers) ?? null} onChange={(travelers) => put("travelers", travelers === null ? "" : String(travelers))} error={errors.travelers} />
        <div className="pt-2">
          <label id="flight-cabin-label" htmlFor="flight-cabin" className={LABEL}>Cabin</label>
          <Picker id="flight-cabin" aria-labelledby="flight-cabin-label flight-cabin" value={form.cabin} onChange={(cabin) => put("cabin", cabin)} options={Object.entries(CABINS).map(([value, label]) => ({ value, label }))} />
        </div>
        <Field id="flight-cash" label="Cash price you found, for everyone (optional)" value={form.cash} onChange={set("cash")} error={errors.cash} placeholder="45,000" />
        <Button type="submit" size="lg" className="mt-3">Show my options</Button>
      </form>
      <div aria-live="polite" className="min-w-0">
        {search ? <FlightOptions search={{ ...search, held }} options={options} /> : (
          <Notice>We match your points with the airline programs they can move to, and put the cheapest way first. Add a one-way cash price to see if points beat it.</Notice>
        )}
      </div>
    </div>
  );
}
