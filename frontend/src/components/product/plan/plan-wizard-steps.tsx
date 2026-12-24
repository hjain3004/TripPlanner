"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import {
  CoffeeIcon, DramaIcon, FootprintsIcon, GemIcon, LandmarkIcon, PiggyBankIcon, ScaleIcon, TreesIcon, UtensilsIcon, ZapIcon, type LucideIcon,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { CardChip } from "@/components/product/card-face";
import { CityPicker } from "@/components/product/plan/city-picker";
import type { PlanOptionsOut, UserWallet } from "@/lib/api";
import { addDays, formatDay, nightsBetween, today } from "@/lib/plan/dates";
import { placeName } from "@/lib/plan/places";
import type { MustPlanAround } from "@/lib/plan/quick-session";
import type { WizardData } from "@/lib/wizard/types";
import type { BasicsErrors } from "@/lib/wizard/validate";
import { cn } from "@/lib/utils";

export const STEPS = ["Trip", "Cards", "Preferences", "Review"] as const;

type Update = (patch: Partial<WizardData>) => void;

/** The signed-in visitor's saved cards; `null` means nobody is signed in. */
export type SavedWallet =
  | { state: "loading" }
  | { state: "error"; retry: () => void }
  | { state: "ready"; wallet: UserWallet };

const FIELD = "tabular-nums";
const LABEL = "mb-1.5 block text-[15px] font-semibold text-text";

function FieldError({ id, children }: { id: string; children?: string }) {
  return children ? <p id={id} role="alert" className="mt-1.5 text-[14px] font-medium text-danger">{children}</p> : null;
}

export function StepTripBasics({ wizard, update, options, errors }: {
  wizard: WizardData; update: Update; options: PlanOptionsOut; errors: BasicsErrors;
}) {
  const now = today();
  const nights = nightsBetween(wizard.startDate, wizard.endDate);
  return (
    <div className="space-y-6">
      <div className="grid gap-5 sm:grid-cols-2">
        <CityPicker id="origin" label="Leaving from" options={options.origins} value={wizard.origin} onChange={(origin) => update({ origin })} error={errors.origin} />
        <CityPicker id="destination" label="Going to" options={options.destinations} value={wizard.destination} onChange={(destination) => update({ destination })} error={errors.destination} />
      </div>
      <div className="grid gap-5 sm:grid-cols-2">
        <div>
          <label htmlFor="start-date" className={LABEL}>Leave on</label>
          <Input id="start-date" type="date" min={now} value={wizard.startDate} onChange={(event) => update({ startDate: event.target.value })} aria-invalid={errors.startDate ? true : undefined} aria-describedby={errors.startDate ? "start-date-note" : undefined} className={FIELD} />
          <FieldError id="start-date-note">{errors.startDate}</FieldError>
        </div>
        <div>
          <label htmlFor="end-date" className={LABEL}>Come back on</label>
          <Input
            id="end-date"
            type="date"
            min={wizard.startDate ? addDays(wizard.startDate, options.min_nights) : now}
            max={wizard.startDate ? addDays(wizard.startDate, options.max_nights) : undefined}
            value={wizard.endDate}
            onChange={(event) => update({ endDate: event.target.value })}
            aria-invalid={errors.endDate ? true : undefined}
            aria-describedby="end-date-note"
            className={FIELD}
          />
          {errors.endDate ? <FieldError id="end-date-note">{errors.endDate}</FieldError> : (
            <p id="end-date-note" className="mt-1.5 text-[14px] text-text-muted">
              {nights !== null && nights > 0 ? `${nights} nights` : `${options.min_nights} to ${options.max_nights} nights`}
            </p>
          )}
        </div>
      </div>
      <div className="sm:w-1/2 sm:pr-2.5">
        <label htmlFor="travelers" className={LABEL}>Travelers</label>
        <Input id="travelers" type="number" inputMode="numeric" min={1} max={options.max_travelers} value={wizard.travelers ?? ""} onChange={(event) => update({ travelers: event.target.value === "" ? null : Number(event.target.value) })} aria-invalid={errors.travelers ? true : undefined} aria-describedby={errors.travelers ? "travelers-note" : undefined} className={FIELD} />
        <FieldError id="travelers-note">{errors.travelers}</FieldError>
      </div>
    </div>
  );
}

const CHOICE = "relative flex cursor-pointer items-center rounded-lg border transition-[background-color,border-color,box-shadow] focus-within:outline-3 focus-within:outline-offset-2 focus-within:outline-primary";
const CHOSEN = "border-primary bg-accent-2 ring-1 ring-inset ring-primary";
const UNCHOSEN = "border-text-faint bg-surface hover:border-primary";

const count = (value: number) => value.toLocaleString("en-IN");
const cardName = (options: PlanOptionsOut, id: string) => options.cards.find((card) => card.card_id === id)?.display_name ?? "A card we no longer list";
const programName = (options: PlanOptionsOut, id: string) => options.points_programs.find((program) => program.program_id === id)?.display_name ?? id.replaceAll("-", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());

function WalletSummary({ cards, points, options }: { cards: string[]; points: Record<string, number>; options: PlanOptionsOut }) {
  const balances = Object.entries(points).filter(([, balance]) => balance > 0);
  if (cards.length === 0 && balances.length === 0) return <p className="text-[15px] text-text">No cards or points. Your plan will show cash prices.</p>;
  return (
    <ul className="space-y-1 text-[15px] text-text">
      {cards.map((id) => <li key={id}>{cardName(options, id)}</li>)}
      {balances.map(([id, balance]) => <li key={id} className="text-text-muted">{count(balance)} {programName(options, id)} points</li>)}
    </ul>
  );
}

export function StepWallet({ wizard, update, options, saved }: {
  wizard: WizardData; update: Update; options: PlanOptionsOut; saved: SavedWallet | null;
}) {
  if (saved) {
    if (saved.state === "loading") return <div role="status" aria-label="Loading your wallet"><Skeleton className="h-24 w-full" /></div>;
    if (saved.state === "error") {
      return (
        <div role="alert" className="rounded-lg border border-warning/50 bg-warning/10 px-5 py-4 text-text">
          <p>We couldn&rsquo;t load your wallet, so this plan would leave your cards out.</p>
          <Button className="mt-4 min-h-11" variant="outline" onClick={saved.retry}>Try again</Button>
        </div>
      );
    }
    return (
      <div className="space-y-4">
        <p className="text-[15px] text-text-muted">We&rsquo;ll use the wallet saved in your account.</p>
        <div className="rounded-lg bg-accent-2 p-5">
          <WalletSummary cards={saved.wallet.card_ids ?? []} points={saved.wallet.points_balances ?? {}} options={options} />
        </div>
        <Link href="/wallet" className="inline-flex min-h-11 items-center text-[15px] font-semibold text-primary underline underline-offset-4">Change your wallet</Link>
      </div>
    );
  }
  const toggle = (id: string) => update({ cardIds: wizard.cardIds.includes(id) ? wizard.cardIds.filter((card) => card !== id) : [...wizard.cardIds, id] });
  const setPoints = (id: string, raw: string) => {
    const next = { ...wizard.pointsBalances };
    const amount = Number(raw.replace(/[^\d]/g, ""));
    if (amount > 0) next[id] = amount; else delete next[id];
    update({ pointsBalances: next });
  };
  return (
    <div className="space-y-8">
      <fieldset>
        <legend className={LABEL}>Cards you hold</legend>
        <p className="mb-4 text-[15px] text-text-muted">Pick any you would pay with. We only need the card&rsquo;s name, never its number.</p>
        <div className="grid gap-3 sm:grid-cols-2">
          {options.cards.map((card) => (
            <label key={card.card_id} className={cn(CHOICE, "min-h-[68px] gap-3.5 px-4 py-3", wizard.cardIds.includes(card.card_id) ? CHOSEN : UNCHOSEN)}>
              <input type="checkbox" className="order-last ml-auto size-5 shrink-0 accent-primary" checked={wizard.cardIds.includes(card.card_id)} onChange={() => toggle(card.card_id)} />
              <CardChip cardId={card.card_id} />
              <span className="min-w-0"><span className="block text-[16px] font-semibold leading-snug text-text">{card.display_name}</span><span className="block text-[14px] text-text-muted">{card.issuer}</span></span>
            </label>
          ))}
        </div>
      </fieldset>
      {options.points_programs.length > 0 ? (
        <fieldset>
          <legend className={LABEL}>Points you have</legend>
          <p className="mb-4 text-[15px] text-text-muted">Leave a box empty if you have none or don&rsquo;t know.</p>
          <div className="grid gap-4 sm:grid-cols-2">
            {options.points_programs.map((program) => (
              <div key={program.program_id}>
                <label htmlFor={`points-${program.program_id}`} className="mb-1 block text-[15px] font-medium text-text">{program.display_name}</label>
                <Input id={`points-${program.program_id}`} inputMode="numeric" value={wizard.pointsBalances[program.program_id] ? count(wizard.pointsBalances[program.program_id] ?? 0) : ""} onChange={(event) => setPoints(program.program_id, event.target.value)} className={FIELD} />
              </div>
            ))}
          </div>
        </fieldset>
      ) : null}
    </div>
  );
}

type Choice = readonly [value: string, label: string, icon: LucideIcon];
const STYLES: readonly Choice[] = [["budget", "Keep it cheap", PiggyBankIcon], ["balanced", "Balanced", ScaleIcon], ["luxury", "Treat ourselves", GemIcon]];
const PACES: readonly Choice[] = [["relaxed", "Relaxed", CoffeeIcon], ["moderate", "Steady", FootprintsIcon], ["packed", "Packed", ZapIcon]];
const INTERESTS: readonly Choice[] = [["food", "Food", UtensilsIcon], ["culture", "Culture", DramaIcon], ["nature", "Nature", TreesIcon], ["landmark", "Famous sights", LandmarkIcon]];

function Choices({ legend, name, type, options, selected, onPick }: {
  legend: string; name: string; type: "radio" | "checkbox"; options: readonly Choice[];
  selected: (value: string) => boolean; onPick: (value: string) => void;
}) {
  return (
    <fieldset>
      <legend className={LABEL}>{legend}</legend>
      <div className={cn("grid gap-3", options.length === 4 ? "grid-cols-2 sm:grid-cols-4" : "grid-cols-3")}>
        {options.map(([value, label, Icon]) => (
          <label key={value} className={cn(CHOICE, "min-h-[104px] flex-col justify-center gap-2.5 px-2 py-4 text-center text-[15px] font-semibold leading-tight text-text", selected(value) ? CHOSEN : UNCHOSEN)}>
            <input type={type} name={name} value={value} checked={selected(value)} onChange={() => onPick(value)} className="absolute right-2.5 top-2.5 size-4 accent-primary" />
            <Icon aria-hidden="true" className={cn("size-7 stroke-[1.6]", selected(value) ? "text-primary" : "text-text-muted")} />
            {label}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

export function StepPreferences({ wizard, update }: { wizard: WizardData; update: Update }) {
  return (
    <div className="space-y-9">
      <Choices legend="Spending" name="budget-style" type="radio" options={STYLES} selected={(value) => wizard.budgetStyle === value} onPick={(value) => update({ budgetStyle: value as WizardData["budgetStyle"] })} />
      <Choices legend="Pace" name="pace" type="radio" options={PACES} selected={(value) => wizard.pace === value} onPick={(value) => update({ pace: value as WizardData["pace"] })} />
      <Choices legend="What you enjoy (pick any)" name="interests" type="checkbox" options={INTERESTS} selected={(value) => wizard.interests.includes(value)} onPick={(value) => update({ interests: wizard.interests.includes(value) ? wizard.interests.filter((item) => item !== value) : [...wizard.interests, value] })} />
    </div>
  );
}

function ReviewRow({ label, onEdit, children }: { label: string; onEdit: () => void; children: ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-4 border-b border-border py-4 last:border-b-0">
      <div className="min-w-0">
        <dt className="text-[14px] text-text-muted">{label}</dt>
        <dd className="mt-1 text-[16px] leading-relaxed text-text">{children}</dd>
      </div>
      <button type="button" onClick={onEdit} aria-label={`Change ${label.toLowerCase()}`} className="min-h-11 shrink-0 px-2 text-[14px] font-semibold text-primary underline underline-offset-4">Change</button>
    </div>
  );
}

const labelOf = (options: readonly Choice[], value: string) => options.find(([key]) => key === value)?.[1] ?? value;

export function StepReview({ wizard, options, saved, questions, goTo }: {
  wizard: WizardData; options: PlanOptionsOut; saved: SavedWallet | null; questions: string[]; goTo: (step: number) => void;
}) {
  const nights = nightsBetween(wizard.startDate, wizard.endDate);
  const destination = options.destinations.find((place) => place.code === wizard.destination);
  const wallet = saved?.state === "ready" ? saved.wallet : null;
  return (
    <div className="space-y-6">
      {questions.length > 0 ? (
        <div role="alert" className="rounded-lg border border-warning/50 bg-warning/10 px-5 py-4 text-[15px] text-text">
          <p className="font-semibold">We need these before we can plan:</p>
          <ul className="mt-2 list-inside list-disc space-y-1">{questions.map((question) => <li key={question}>{question}</li>)}</ul>
        </div>
      ) : null}
      <dl className="rounded-lg border border-border bg-surface px-5">
        <ReviewRow label="Trip" onEdit={() => goTo(1)}>
          <span className="block font-semibold">{placeName(options.origins, wizard.origin)} to {destination?.name ?? wizard.destination}</span>
          {formatDay(wizard.startDate)} to {formatDay(wizard.endDate, true)}{nights ? `, ${nights} nights` : ""}, {wizard.travelers === 1 ? "1 traveler" : `${wizard.travelers} travelers`}
        </ReviewRow>
        <ReviewRow label="Cards and points" onEdit={() => goTo(2)}>
          <WalletSummary cards={wallet ? wallet.card_ids ?? [] : wizard.cardIds} points={wallet ? wallet.points_balances ?? {} : wizard.pointsBalances} options={options} />
        </ReviewRow>
        <ReviewRow label="Preferences" onEdit={() => goTo(3)}>
          {labelOf(STYLES, wizard.budgetStyle)}, {labelOf(PACES, wizard.pace).toLowerCase()} pace{wizard.interests.length > 0 ? `, ${wizard.interests.map((value) => labelOf(INTERESTS, value).toLowerCase()).join(", ")}` : ""}
        </ReviewRow>
      </dl>
      {destination && !destination.prices_available ? (
        <p className="rounded-lg border border-warning/50 bg-warning/10 px-5 py-4 text-[15px] text-text">We have places to visit in {destination.name}, but no prices yet. Your plan will have an itinerary without a budget.</p>
      ) : null}
      <p className="text-[14px] text-text-muted">Flight and hotel prices are samples, not live offers. Nothing is booked.</p>
    </div>
  );
}

const AROUND: readonly (readonly [MustPlanAround, string, string])[] = [
  ["nothing", "No, nothing", "We make your plan right away."],
  ["something", "Yes, there is", "We ask you about it next, then make your plan."],
];

/** The one thing the planner may never assume, so the visitor has to say it. */
export function StepMustPlanAround({ value, missing, onPick }: { value: MustPlanAround | null; missing: boolean; onPick: (value: MustPlanAround) => void }) {
  return (
    <fieldset className="mt-8" aria-describedby={missing ? "around-help around-error" : "around-help"}>
      <legend className="text-[15px] font-semibold text-text">Is there anything we must plan around?</legend>
      <p id="around-help" className="mb-3 mt-0.5 text-[14px] text-text-muted">Such as a food allergy, step-free access or an event at a fixed time.</p>
      <div className="grid gap-3 sm:grid-cols-2">
        {AROUND.map(([key, label, note]) => (
          <label key={key} className={cn(CHOICE, "gap-3.5 px-4 py-3", value === key ? CHOSEN : UNCHOSEN)}>
            <input id={`around-${key}`} type="radio" name="around" value={key} checked={value === key} onChange={() => onPick(key)} className="size-4 shrink-0 accent-primary" />
            <span>
              <span className="block text-[15px] font-semibold text-text">{label}</span>
              <span className="block text-[14px] text-text-muted">{note}</span>
            </span>
          </label>
        ))}
      </div>
      <FieldError id="around-error">{missing ? "Choose one so we know what to plan around." : undefined}</FieldError>
    </fieldset>
  );
}

export function stepHeading(step: number, hasQuestions: boolean): string {
  if (step === 1) return "Where are you going?";
  if (step === 2) return "Your cards and points";
  if (step === 3) return "Trip preferences";
  return hasQuestions ? "A few details needed" : "Review your trip";
}
