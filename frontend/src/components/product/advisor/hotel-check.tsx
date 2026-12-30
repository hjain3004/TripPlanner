"use client";

import { useState } from "react";
import { AdvisorProblem, count, LABEL, Notice, Unverified, Working } from "@/components/product/advisor/advisor-parts";
import { TransferOptions } from "@/components/product/advisor/transfer-options";
import { MoneyText } from "@/components/product/money-text";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Picker } from "@/components/ui/picker";
import { HOTELS, type HotelId } from "@/lib/advisor/answers";
import { rupeesToMinor, wholeNumber } from "@/lib/advisor/form";
import { programName } from "@/lib/advisor/names";
import { HOME_CURRENCY, useHotelCases, useHotelTransfer, type Held, type HotelCase, type HotelStay } from "@/lib/advisor/use-advisor";
import type { PlanOptionsOut } from "@/lib/api";
import { formatMoney } from "@/lib/plan/money";
import { cn } from "@/lib/utils";

const MOST_NIGHTS = 30;
/** Chains that give a free night on long points stays only to some guests. */
const FREE_NIGHT_NEEDS: Partial<Record<HotelId, string>> = {
  "hilton-honors": "I have Hilton Silver, Gold or Diamond status",
  "ihg-one-rewards": "I have an IHG credit card",
};

type Errors = Partial<Record<"nights" | "cash" | "points", string>>;

export function HotelCheck({ hotel, onHotel, held, options }: { hotel: HotelId; onHotel: (hotel: HotelId) => void; held: Held; options?: PlanOptionsOut }) {
  const [form, setForm] = useState({ nights: "", cash: "", points: "", fee: "" });
  const [member, setMember] = useState(false);
  const [errors, setErrors] = useState<Errors>({});
  const [stay, setStay] = useState<HotelStay | null>(null);
  const set = (field: keyof typeof form) => (event: React.ChangeEvent<HTMLInputElement>) => {
    setForm((now) => ({ ...now, [field]: event.target.value }));
    setErrors((now) => ({ ...now, [field]: undefined }));
  };
  const needs = FREE_NIGHT_NEEDS[hotel];

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    const nights = wholeNumber(form.nights);
    const cashMinor = rupeesToMinor(form.cash);
    const points = wholeNumber(form.points);
    const found: Errors = {
      nights: nights && nights <= MOST_NIGHTS ? undefined : `Type a number from 1 to ${MOST_NIGHTS}`,
      cash: cashMinor ? undefined : "Type the price of one night",
      points: points ? undefined : "Type the points for one night",
    };
    setErrors(found);
    const first = (["nights", "cash", "points"] as const).find((field) => found[field]);
    if (first) return document.getElementById(`hotel-${first}`)?.focus();
    if (nights && cashMinor && points) setStay({ hotel, nights, cashMinor, points, feeMinor: rupeesToMinor(form.fee) ?? 0, freeNight: needs ? member : true });
  };

  return (
    <div className="grid gap-x-16 gap-y-10 lg:grid-cols-[minmax(0,380px)_minmax(0,1fr)]">
      <form noValidate onSubmit={submit} className="space-y-5">
        <div>
          <label id="hotel-chain-label" htmlFor="hotel-chain" className={LABEL}>Hotel group</label>
          <Picker id="hotel-chain" aria-labelledby="hotel-chain-label hotel-chain" value={hotel} onChange={(chosen) => { const next = HOTELS.find(({ id }) => id === chosen); if (next) onHotel(next.id); }} options={HOTELS.map(({ id }) => ({ value: id, label: programName(id) }))} />
        </div>
        <Field id="hotel-nights" label="Nights" value={form.nights} onChange={set("nights")} error={errors.nights} placeholder="5" />
        <Field id="hotel-cash" label="Price per night in rupees, with taxes" value={form.cash} onChange={set("cash")} error={errors.cash} placeholder="18,000" />
        <Field id="hotel-points" label="Points per night" value={form.points} onChange={set("points")} error={errors.points} placeholder="30,000" />
        <Field id="hotel-fee" label="Extra hotel fee per night, if any" value={form.fee} onChange={set("fee")} placeholder="0" />
        {needs ? (
          <label className="flex min-h-11 cursor-pointer items-center gap-3 text-[16px] text-text">
            <input type="checkbox" className="shrink-0" checked={member} onChange={(event) => setMember(event.target.checked)} />{needs}
          </label>
        ) : null}
        <Button type="submit" size="lg">Compare cash and points</Button>
      </form>
      <div aria-live="polite" className="min-w-0">
        {stay ? <HotelResult key={JSON.stringify(stay)} stay={stay} held={held} options={options} /> : (
          <Notice>Look up one hotel on its own website. It shows a price in money and a price in points. Type both here, and we&rsquo;ll say which is better and what it takes from your cards.</Notice>
        )}
      </div>
    </div>
  );
}

export function Field({ id, label, error, ...input }: { id: string; label: string; error?: string } & Omit<React.ComponentProps<typeof Input>, "id">) {
  return (
    <div>
      <label htmlFor={id} className={LABEL}>{label}</label>
      <Input id={id} inputMode="numeric" autoComplete="off" className="tabular-nums" aria-invalid={error ? true : undefined} aria-describedby={error ? `${id}-error` : undefined} {...input} />
      {error ? <p id={`${id}-error`} role="alert" className="mt-1.5 text-[14px] font-medium text-danger">{error}</p> : null}
    </div>
  );
}

/** Says only what the server was asked: which way each of the tried values went. */
function headline(cases: HotelCase[]): string {
  const points = cases.filter((item) => item.better === "points");
  const value = (item: HotelCase | undefined) => formatMoney((item?.valueMicro ?? 0) / 10_000, HOME_CURRENCY);
  if (points.length === 0) return `Pay cash if a point is worth ${value(cases[0])} or more to you`;
  return `Use points if one is worth ${value(points.at(-1))} or less to you`;
}

function HotelResult({ stay, held, options }: { stay: HotelStay; held: Held; options?: PlanOptionsOut }) {
  const { isPending, error, cases, retry } = useHotelCases(stay);
  if (error) return <AdvisorProblem error={error} onRetry={retry} />;
  const [first] = cases;
  if (isPending || !first) return <Working label="Comparing cash and points" />;
  const { cash, points } = first;
  const program = programName(stay.hotel);
  return (
    <div data-testid="hotel-result" className="space-y-9">
      <section>
        <h3 className="text-[28px] font-semibold leading-[1.12] tracking-[-0.025em] text-text">{headline(cases)}</h3>
        <dl className="mt-5 grid overflow-hidden rounded-lg border border-border bg-surface sm:grid-cols-2">
          <div className="p-5">
            <dt className="text-[15px] text-text-muted">Cash for {stay.nights === 1 ? "1 night" : `${stay.nights} nights`}</dt>
            <dd className="mt-1 text-[24px] font-semibold tracking-[-0.02em] text-text"><MoneyText minor={cash.cash_outlay_minor} currency={HOME_CURRENCY} /></dd>
          </div>
          <div className="border-t border-border p-5 sm:border-l sm:border-t-0">
            <dt className="text-[15px] text-text-muted">Or in points</dt>
            <dd className="mt-1 text-text">
              <span className="text-[24px] font-semibold tracking-[-0.02em] tabular-nums">{count(points.points_spent)}</span> {program} points
              {points.cash_outlay_minor > 0 ? <span className="block text-[15px]">and <MoneyText minor={points.cash_outlay_minor} currency={HOME_CURRENCY} /> in hotel fees</span> : null}
              {points.free_nights_waived > 0 ? <span className="block text-[15px] font-semibold text-savings-text">{points.free_nights_waived === 1 ? "1 night is free" : `${points.free_nights_waived} nights are free`} when you use points</span> : null}
            </dd>
          </div>
        </dl>
      </section>

      <section aria-labelledby="hotel-worth">
        <h4 id="hotel-worth" className="text-[20px] font-semibold tracking-[-0.02em] text-text">It depends on what a point is worth to you</h4>
        <p className="mt-1 max-w-[60ch] text-[16px] leading-[1.6] text-text-muted">Think of what you would get for one point elsewhere. The points price then counts as this much money.</p>
        <ul className="mt-4 divide-y divide-border border-y border-border">
          {cases.map((item) => (
            <li key={item.valueMicro} data-testid="hotel-case" className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-5 py-3 sm:grid-cols-[150px_minmax(0,1fr)_auto]">
              <span className="text-[16px] font-medium text-text tabular-nums">{formatMoney(item.valueMicro / 10_000, HOME_CURRENCY)} a point</span>
              <span className="text-[15px] text-text-muted max-sm:row-start-2">counts as <MoneyText minor={item.points.net_effective_cost_minor} currency={HOME_CURRENCY} /></span>
              <span className={cn("rounded-full px-3 py-1 text-[14px] font-semibold max-sm:row-span-2", item.better === "points" ? "bg-accent-3 text-text" : "bg-accent-1 text-text")}>{item.better === "points" ? "Use points" : "Pay cash"}</span>
            </li>
          ))}
        </ul>
        {first.unverified ? <div className="mt-4"><Unverified>Free nights and fees follow the hotel group&rsquo;s usual rules. Check the total on its website before you book.</Unverified></div> : null}
      </section>

      <FromYourCards stay={stay} points={points.points_spent} held={held} options={options} />
    </div>
  );
}

function FromYourCards({ stay, points, held, options }: { stay: HotelStay; points: number; held: Held; options?: PlanOptionsOut }) {
  const word = HOTELS.find(({ id }) => id === stay.hotel)?.word ?? "";
  const transfer = useHotelTransfer(word, points, held);
  return (
    <section aria-labelledby="hotel-cards">
      <h4 id="hotel-cards" className="mb-4 text-[20px] font-semibold tracking-[-0.02em] text-text">What that takes from your cards</h4>
      {held.cards.length === 0 ? <Notice><a href="#your-cards" className="font-semibold text-primary underline underline-offset-4">Pick your cards</a> to see how many of their points this stay needs.</Notice>
        : transfer.isPending ? <Working label="Checking your cards" />
        : transfer.isError ? <AdvisorProblem error={transfer.error} onRetry={() => void transfer.refetch()} />
        : <TransferOptions answer={transfer.data.answer} options={options} unverified={transfer.data.unverified} />}
    </section>
  );
}
