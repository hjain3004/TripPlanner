"use client";

import Link from "next/link";
import { useState, type ReactNode } from "react";
import {
  ArmchairIcon, BedSingleIcon, CoffeeIcon, FootprintsIcon, GemIcon, PiggyBankIcon, ScaleIcon, SofaIcon, UsersIcon, ZapIcon, type LucideIcon,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Stepper } from "@/components/ui/stepper";
import { CardChip } from "@/components/product/card-face";
import { CoverImage } from "@/components/product/city-cover";
import { DateRangeFields } from "@/components/product/dates/date-fields";
import { CityPicker } from "@/components/product/plan/city-picker";
import type { PlanOptionsOut, UserWallet } from "@/lib/api";
import { programName, sourceName } from "@/lib/advisor/names";
import { groupCards, SEARCH_ABOVE } from "@/lib/plan/card-groups";
import { formatDay, nightsBetween } from "@/lib/plan/dates";
import { CABINS } from "@/lib/plan/linked-answers";
import { placeName } from "@/lib/plan/places";
import { balanceText, programsShown } from "@/lib/plan/points-programs";
import type { SceneName } from "@/lib/scenes/scenes";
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

export function StepTripBasics({ wizard, update, options, errors, owned }: {
  wizard: WizardData; update: Update; options: PlanOptionsOut; errors: BasicsErrors; owned: boolean;
}) {
  return (
    <div className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-2">
        <CityPicker id="origin" leaving label="Leaving from" options={options.origins} value={wizard.origin} onChange={(origin) => update({ origin })} error={errors.origin} />
        <CityPicker id="destination" label="Going to" options={options.destinations} value={wizard.destination} onChange={(destination) => update({ destination })} error={errors.destination} />
      </div>
      <DateRangeFields
        startId="start-date"
        endId="end-date"
        start={wizard.startDate}
        end={wizard.endDate}
        minNights={options.min_nights}
        maxNights={options.max_nights}
        onChange={({ start, end }) => update({ ...(start !== undefined && { startDate: start }), ...(end !== undefined && { endDate: end }) })}
        startError={errors.startDate}
        endError={errors.endDate}
      />
      <Stepper id="travelers" label="Travelers" icon={<UsersIcon />} min={1} max={options.max_travelers} value={wizard.travelers} onChange={(travelers) => update({ travelers })} error={errors.travelers} />
      {wizard.cabin ? <ChosenSeat cabin={wizard.cabin} owned={owned} update={update} /> : null}
    </div>
  );
}

const CHOICE = "relative flex cursor-pointer items-center rounded-lg border transition-[background-color,border-color,box-shadow] focus-within:outline-3 focus-within:outline-offset-2 focus-within:outline-primary";
const CHOSEN = "border-primary bg-accent-2 ring-1 ring-inset ring-primary";
const UNCHOSEN = "border-text-faint bg-surface hover:border-primary";

const count = (value: number) => value.toLocaleString("en-IN");
const cardName = (options: PlanOptionsOut, id: string) => options.cards.some((card) => card.card_id === id) ? sourceName(id, options) : "A card we no longer list";
const pointsName = (options: PlanOptionsOut, id: string) => options.points_programs.find((program) => program.program_id === id)?.display_name ?? programName(id);

function WalletSummary({ cards, points, options }: { cards: string[]; points: Record<string, number>; options: PlanOptionsOut }) {
  const balances = Object.entries(points).filter(([, balance]) => balance > 0);
  if (cards.length === 0 && balances.length === 0) return <p className="text-[15px] text-text">No cards or points. Your plan will show cash prices.</p>;
  return (
    <ul className="space-y-1 text-[15px] text-text">
      {cards.map((id) => <li key={id}>{cardName(options, id)}</li>)}
      {balances.map(([id, balance]) => <li key={id} className="text-text-muted">{balanceText(balance, pointsName(options, id))}</li>)}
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
        <CardChoices cards={options.cards} home={options.origins.find((place) => place.code === wizard.origin)?.country_code} chosen={wizard.cardIds} onToggle={toggle} />
      </fieldset>
      {options.points_programs.length > 0 ? <PointsBoxes wizard={wizard} options={options} setPoints={setPoints} /> : null}
    </div>
  );
}

function PointsBoxes({ wizard, options, setPoints }: { wizard: WizardData; options: PlanOptionsOut; setPoints: (id: string, raw: string) => void }) {
  const programs = options.points_programs;
  const [search, setSearch] = useState("");
  // A box stays once it has been used, so it never vanishes while someone retypes the number.
  const [used, setUsed] = useState(() => Object.keys(wizard.pointsBalances));
  const shown = programsShown(programs, { cards: options.cards, chosen: wizard.cardIds, kept: used, search });
  const long = programs.length > SEARCH_ABOVE;
  return (
    <fieldset>
      <legend className={LABEL}>Points you have</legend>
      <p className="mb-4 text-[15px] text-text-muted">
        {long ? "We show the points your cards earn. Search for any others you hold, such as airline miles. " : ""}
        {"Leave a box empty if you have none or don’t know."}
      </p>
      {long ? (
        <div className="mb-5">
          <label htmlFor="points-search" className="mb-1 block text-[15px] font-medium text-text">Find other points</label>
          <Input id="points-search" type="search" autoComplete="off" placeholder="Airline, hotel or bank" value={search} onChange={(event) => setSearch(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter") event.preventDefault(); }} />
          <p role="status" className="mt-1.5 text-[14px] text-text-muted">{search.trim() && shown.length === 0 ? "No program matches. Try the airline’s, hotel’s or bank’s name." : ""}</p>
        </div>
      ) : null}
      <div className="grid gap-4 sm:grid-cols-2">
        {shown.map((program) => (
          <div key={program.program_id} className="flex flex-col justify-end">
            <label htmlFor={`points-${program.program_id}`} className="mb-1 block text-[15px] font-medium text-text">{program.display_name}</label>
            <Input
              id={`points-${program.program_id}`}
              inputMode="numeric"
              value={wizard.pointsBalances[program.program_id] ? count(wizard.pointsBalances[program.program_id] ?? 0) : ""}
              onChange={(event) => {
                setUsed((ids) => ids.includes(program.program_id) ? ids : [...ids, program.program_id]);
                setPoints(program.program_id, event.target.value);
              }}
              className={FIELD}
            />
          </div>
        ))}
      </div>
    </fieldset>
  );
}

function CardChoices({ cards, home, chosen, onToggle }: { cards: PlanOptionsOut["cards"]; home?: string | null; chosen: string[]; onToggle: (id: string) => void }) {
  const [search, setSearch] = useState("");
  const groups = groupCards(cards, search, home);
  return (
    <div className="space-y-6">
      {cards.length > SEARCH_ABOVE ? (
        <div>
          <label htmlFor="card-search" className="mb-1 block text-[15px] font-medium text-text">Find your card</label>
          <Input id="card-search" type="search" autoComplete="off" placeholder="Bank or card name" value={search} onChange={(event) => setSearch(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter") event.preventDefault(); }} />
          <p role="status" className="mt-1.5 text-[14px] text-text-muted">
            {groups.length === 0 ? "No card matches. Try the bank’s name." : chosen.length > 0 ? `${chosen.length} chosen` : ""}
          </p>
        </div>
      ) : null}
      {groups.map(({ key, bank, cards: held }) => (
        <div key={key} role="group" aria-label={bank}>
          <p aria-hidden="true" className="mb-2 text-[15px] font-semibold text-text">{bank}</p>
          <div className="grid gap-3 sm:grid-cols-2">
            {held.map((card) => (
              <label key={card.card_id} className={cn(CHOICE, "min-h-[84px] gap-3.5 py-2.5 pl-2.5 pr-4", chosen.includes(card.card_id) ? CHOSEN : UNCHOSEN)}>
                <input type="checkbox" className="order-last ml-auto" checked={chosen.includes(card.card_id)} onChange={() => onToggle(card.card_id)} />
                <CardChip cardId={card.card_id} large />
                <span className="min-w-0 text-[16px] font-semibold leading-snug text-text">{card.display_name}</span>
              </label>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}

type Choice = readonly [value: string, label: string, icon: LucideIcon];
const STYLES: readonly Choice[] = [["budget", "Keep it cheap", PiggyBankIcon], ["balanced", "Balanced", ScaleIcon], ["luxury", "Treat ourselves", GemIcon]];
const PACES: readonly Choice[] = [["relaxed", "Relaxed", CoffeeIcon], ["moderate", "Steady", FootprintsIcon], ["packed", "Packed", ZapIcon]];
const INTERESTS: readonly (readonly [value: string, label: string, scene: SceneName])[] = [["food", "Food", "dinner"], ["culture", "Culture", "tearoom"], ["nature", "Nature", "supertrees"], ["landmark", "Famous sights", "fuji"]];

/** One of three, side by side, so all of them can be compared at once. */
function OneOf({ legend, name, options, value, onPick }: { legend: string; name: string; options: readonly Choice[]; value: string; onPick: (value: string) => void }) {
  return (
    <fieldset>
      <legend className={LABEL}>{legend}</legend>
      <div className="grid grid-cols-3 gap-1 rounded-xl bg-accent-2 p-1.5">
        {options.map(([key, label, Icon]) => (
          <label key={key} className="relative flex min-h-[76px] cursor-pointer flex-col items-center justify-center gap-1.5 rounded-lg px-1 py-3 text-center text-[15px] font-semibold leading-tight text-text transition-[background-color,box-shadow] dur-fast hover:bg-surface/60 has-[:checked]:bg-surface has-[:checked]:text-primary-hover has-[:checked]:shadow-1 has-[:focus-visible]:outline-3 has-[:focus-visible]:outline-primary">
            <input type="radio" name={name} value={key} checked={value === key} onChange={() => onPick(key)} className="absolute inset-0 size-full rounded-lg opacity-0" />
            <Icon aria-hidden="true" className="size-6 stroke-[1.7]" />
            {label}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

const SEATS: readonly Choice[] = [["economy", CABINS.economy.name, ArmchairIcon], ["premium", CABINS.premium.name, SofaIcon], ["business", CABINS.business.name, BedSingleIcon]];

/** The sample prices are for economy only; a plan in any other cabin uses one of those and says so. */
const NO_PRICE = "Our flight prices are for economy only, so a seat like this usually costs more than your plan shows.";

/** The seat somebody sat down in on the way here. Only a trip of the visitor's own can use it, so the form says when it can't. */
function ChosenSeat({ cabin, owned, update }: { cabin: string; owned: boolean; update: Update }) {
  return (
    <div className="relative pt-2">
      <OneOf legend="Your window seat" name="cabin" options={SEATS} value={cabin} onPick={(value) => update({ cabin: value as WizardData["cabin"] })} />
      <p className="mt-2 text-[14px] text-text-muted">
        {owned ? `We look for flights in this cabin and ask for a window seat.${cabin === "economy" ? "" : ` ${NO_PRICE}`}` : "We can only use your seat when you’re signed in. Without an account, the cabin follows your spending choice."}
      </p>
      <button type="button" onClick={() => { update({ cabin: "" }); document.getElementById("travelers")?.focus(); }} className="absolute right-0 top-0 min-h-9 text-[14px] font-semibold text-primary underline underline-offset-4">Leave the seat out</button>
    </div>
  );
}

export function StepPreferences({ wizard, update }: { wizard: WizardData; update: Update }) {
  const toggle = (value: string) => update({ interests: wizard.interests.includes(value) ? wizard.interests.filter((item) => item !== value) : [...wizard.interests, value] });
  return (
    <div className="space-y-9">
      <fieldset>
        <legend className={LABEL}>What you enjoy (pick any)</legend>
        <div className="grid grid-cols-2 gap-3">
          {INTERESTS.map(([value, label, scene]) => (
            <label key={value} className="cover on-deep group relative isolate flex h-36 cursor-pointer items-end overflow-hidden rounded-lg bg-deep p-4 text-[18px] font-semibold tracking-[-0.015em] text-on-deep outline-offset-3 transition-[outline-color] has-[:checked]:outline-3 has-[:checked]:outline-primary has-[:focus-visible]:outline-3 has-[:focus-visible]:outline-accent-3 sm:h-40">
              <CoverImage view={scene} sizes="320px" className="-z-20 transition-[scale] dur-slow group-hover:scale-105" />
              <span aria-hidden="true" className="cover-shade-foot absolute inset-0 -z-10" />
              <input type="checkbox" name="interests" value={value} checked={wizard.interests.includes(value)} onChange={() => toggle(value)} className="absolute right-3 top-3 size-7 border-surface" />
              {label}
            </label>
          ))}
        </div>
      </fieldset>
      <OneOf legend="Spending" name="budget-style" options={STYLES} value={wizard.budgetStyle} onPick={(value) => update({ budgetStyle: value as WizardData["budgetStyle"] })} />
      <OneOf legend="Pace" name="pace" options={PACES} value={wizard.pace} onPick={(value) => update({ pace: value as WizardData["pace"] })} />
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

const labelOf = (options: readonly (readonly [string, string, unknown])[], value: string) => options.find(([key]) => key === value)?.[1] ?? value;

export function StepReview({ wizard, options, saved, questions, goTo }: {
  wizard: WizardData; options: PlanOptionsOut; saved: SavedWallet | null; questions: string[]; goTo: (step: number) => void;
}) {
  const nights = nightsBetween(wizard.startDate, wizard.endDate);
  const destination = options.destinations.find((place) => place.code === wizard.destination);
  const origin = options.origins.find((place) => place.code === wizard.origin);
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
        {wizard.cabin ? (
          <ReviewRow label="Seat" onEdit={() => goTo(1)}>
            {CABINS[wizard.cabin].name}, by the window
            {saved && wizard.cabin === "economy" ? null : <span className="block text-[14px] text-text-muted">{saved ? NO_PRICE : "Only used when you’re signed in."}</span>}
          </ReviewRow>
        ) : null}
        <ReviewRow label="Cards and points" onEdit={() => goTo(2)}>
          <WalletSummary cards={wallet ? wallet.card_ids ?? [] : wizard.cardIds} points={wallet ? wallet.points_balances ?? {} : wizard.pointsBalances} options={options} />
        </ReviewRow>
        <ReviewRow label="Preferences" onEdit={() => goTo(3)}>
          {labelOf(STYLES, wizard.budgetStyle)}, {labelOf(PACES, wizard.pace).toLowerCase()} pace{wizard.interests.length > 0 ? `, ${wizard.interests.map((value) => labelOf(INTERESTS, value).toLowerCase()).join(", ")}` : ""}
        </ReviewRow>
      </dl>
      {destination && !destination.prices_available ? (
        <p className="rounded-lg border border-warning/50 bg-warning/10 px-5 py-4 text-[15px] text-text">We have places to visit in {destination.name}, but no prices yet. Your plan will have an itinerary without a budget.</p>
      ) : origin && !origin.prices_available ? (
        <p className="rounded-lg border border-warning/50 bg-warning/10 px-5 py-4 text-[15px] text-text">We have no flight prices from {origin.name} yet. Your budget will leave the flights out.</p>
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
            <input id={`around-${key}`} type="radio" name="around" value={key} checked={value === key} onChange={() => onPick(key)} className="shrink-0" />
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
