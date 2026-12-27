"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { MoneyText } from "@/components/product/money-text";
import { TrustChip } from "@/components/product/trust-chip";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import type { FinalReport, FlightPriceObservation, InventoryQuoteSummary } from "@/lib/api";
import { signInHref } from "@/lib/auth/safe-next";
import { formatMoment } from "@/lib/plan/dates";
import { applyChoice, choiceProblem, isExpired, keepCurrent, landsLate, previewChoice, priceCovers, readOptions, termsOf, whyNot, type ChoiceProblem, type Preview, type PriceDomain } from "@/lib/plan/price-choice";
import { planState } from "@/lib/trips/plan-state";

export type ChoiceProps = {
  sessionId: string;
  report: FinalReport;
  /** The plan is being changed or saved right now. */
  disabled: boolean;
  /** The plan with the chosen price in it. */
  onPlan: (report: FinalReport) => void;
  onReload: () => Promise<void>;
};

type Describe = { title: (quote: InventoryQuoteSummary) => string; detail: (quote: InventoryQuoteSummary) => string[] };

/** Compare, preview, then apply or keep. The plan only changes on Apply. */
export function ChoiceDialog({ domain, sessionId, report, disabled, onPlan, onReload, title, detail }: ChoiceProps & Describe & { domain: PriceDomain }) {
  const [open, setOpen] = useState(false);
  const [working, setWorking] = useState<string | null>(null);
  const [preview, setPreview] = useState<{ quote: InventoryQuoteSummary; result: Preview } | null>(null);
  const [problem, setProblem] = useState<(ChoiceProblem & { again?: () => void }) | null>(null);
  const [done, setDone] = useState("");
  // When the list was opened: prices are judged against this moment, and again by the server.
  const [now, setNow] = useState(0);
  const busy = useRef(false);
  const openRef = useRef<HTMLButtonElement>(null);
  const boxRef = useRef<HTMLDivElement>(null);
  // A preview or a problem starts at the top of the box, however far down the list the visitor was.
  useEffect(() => {
    if (!preview && !problem) return;
    boxRef.current?.scrollTo({ top: 0 });
    boxRef.current?.focus({ preventScroll: true });
  }, [preview, problem]);

  const options = useQuery({
    queryKey: ["workspace", "price-options", sessionId, domain, planState(report)],
    enabled: open,
    gcTime: 0,
    retry: false,
    refetchOnWindowFocus: false,
    queryFn: () => readOptions(sessionId, report, domain),
  });

  const start = () => { setNow(Date.now()); setPreview(null); setProblem(null); setDone(""); setOpen(true); };
  const close = () => { if (!busy.current) setOpen(false); };

  const run = async (label: string, task: () => Promise<void>) => {
    if (busy.current) return;
    busy.current = true;
    setWorking(label);
    setProblem(null);
    try {
      await task();
    } catch (error) {
      setProblem({ ...choiceProblem(error, domain), again: () => void run(label, task) });
    } finally {
      busy.current = false;
      setWorking(null);
    }
  };
  const look = (quote: InventoryQuoteSummary) => run(quote.quote_id, async () => setPreview({ quote, result: await previewChoice(sessionId, report, domain, quote.quote_id) }));
  const apply = () => preview && run("apply", async () => {
    onPlan(await applyChoice(sessionId, preview.result));
    setDone(`Your plan now uses ${title(preview.quote)}.`);
    setOpen(false);
  });
  const keep = () => preview && run("keep", async () => {
    // The plan never changed, so a lost answer here leaves nothing for the visitor to put right.
    await keepCurrent(sessionId, preview.result).catch(() => undefined);
    setDone(`Your current ${domain} was kept.`);
    setOpen(false);
  });
  const reload = () => run("reload", async () => { await onReload(); setPreview(null); setOpen(false); });

  const { selected = null, others = [], observations = [] } = options.data ?? {};
  const trip = report.trip_spec;
  const returns = trip.end_date > trip.start_date;
  const canChoose = others.some((quote) => !whyNot(quote, returns, now));
  return (
    <div>
      <Button ref={openRef} variant="outline" size="lg" disabled={disabled} onClick={start}>Choose a different {domain}</Button>
      <p role="status" className={done ? "mt-2 text-[15px] text-text-muted" : "sr-only"}>{done}</p>
      <Dialog open={open} onOpenChange={(next) => { if (!next) close(); }}>
        <DialogContent ref={boxRef} className="max-h-[85vh] overflow-y-auto sm:max-w-3xl" showCloseButton={working === null} onCloseAutoFocus={(event) => { event.preventDefault(); openRef.current?.focus(); }}>
          <DialogTitle className="text-[20px] font-semibold text-text">{preview ? `Use ${title(preview.quote)}?` : `Choose a different ${domain}`}</DialogTitle>
          <DialogDescription className="text-[15px] text-text-muted">
            {preview ? "This is what your plan would look like. Nothing changes until you press Apply, and nothing is booked."
              : `These are the ${domain} prices we compared for your plan. ${others.length === 0 || canChoose ? "Preview one to see what it does to your total and card payments." : "None of the others can be chosen for this trip, and each one says why."}`}
          </DialogDescription>

          {problem ? (
            <div role="alert" className="flex flex-wrap items-center gap-x-5 gap-y-2 rounded-lg border border-danger/40 bg-surface px-4 py-3 text-[15px] text-danger">
              <span>{problem.message}</span>
              {problem.way === "sign-in" ? <Link href={signInHref(`/plan?session=${sessionId}`)} className="inline-flex min-h-11 items-center font-semibold text-primary underline underline-offset-4">Sign in</Link> : null}
              {problem.way === "reload-plan" ? <Button variant="outline" disabled={working !== null} onClick={() => void reload()}>Load the latest plan</Button> : null}
              {problem.way === "again" ? <Button variant="outline" disabled={working !== null} onClick={problem.again}>Try again</Button> : null}
            </div>
          ) : null}

          {preview ? (
            <Comparison domain={domain} preview={preview.result} about={[...detail(preview.quote), ...termsOf(preview.quote).terms]} warning={landsLate(preview.quote, trip)}>
              <Button size="lg" disabled={working !== null} onClick={() => void apply()}>{working === "apply" ? "Applying…" : "Apply"}</Button>
              <Button size="lg" variant="outline" disabled={working !== null} onClick={() => void keep()}>Keep the current one</Button>
              <Button size="lg" variant="ghost" disabled={working !== null} onClick={() => { setPreview(null); setProblem(null); }}>Back to the list</Button>
            </Comparison>
          ) : options.isPending ? (
            <div role="status" aria-label="Loading the other prices" className="space-y-3"><Skeleton className="h-28 w-full" /><Skeleton className="h-28 w-full" /></div>
          ) : options.isError ? (
            <OptionsProblem problem={choiceProblem(options.error, domain)} sessionId={sessionId} onRetry={() => void options.refetch()} onReload={() => void reload()} />
          ) : (
            <div className="space-y-4">
              {others.length === 0 ? <p className="text-[16px] text-text">{selected ? `This is the only ${domain} price we have for your trip, so there is nothing to swap it for.` : `We have no ${domain} prices for your trip.`}</p> : null}
              <ul className="space-y-4">
                {selected ? <Option quote={selected} title={title} detail={detail} now={now} travelers={trip.travelers} warning={landsLate(selected, trip)} current /> : null}
                {others.map((quote) => (
                  <Option key={quote.quote_id} quote={quote} title={title} detail={detail} now={now} travelers={trip.travelers} warning={landsLate(quote, trip)} blocked={whyNot(quote, returns, now)}>
                    <Button variant="outline" disabled={working !== null} aria-label={`Preview ${[title(quote), detail(quote)[0] ?? termsOf(quote).terms[0]].filter(Boolean).join(", ")}`} onClick={() => void look(quote)}>{working === quote.quote_id ? "Working it out…" : "Preview"}</Button>
                  </Option>
                ))}
              </ul>
              {canChoose ? <p className="text-[14px] text-text-muted">Once you preview another price, this plan&rsquo;s written explanation can no longer be rewritten. You can still change your days and save the trip.</p> : null}
              {observations.length > 0 ? <Observations seen={observations} /> : null}
            </div>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}

function OptionsProblem({ problem, sessionId, onRetry, onReload }: { problem: ChoiceProblem; sessionId: string; onRetry: () => void; onReload: () => void }) {
  return (
    <div role="alert" className="space-y-3 text-[15px] text-text">
      <p>{problem.message}</p>
      {problem.way === "sign-in" ? <Link href={signInHref(`/plan?session=${sessionId}`)} className="inline-flex min-h-11 items-center font-semibold text-primary underline underline-offset-4">Sign in</Link> : null}
      {problem.way === "again" ? <Button variant="outline" onClick={onRetry}>Try again</Button> : null}
      {problem.way === "reload-plan" ? <Button variant="outline" onClick={onReload}>Load the latest plan</Button> : null}
    </div>
  );
}


function Option({ quote, title, detail, now, travelers, warning, current = false, blocked = null, children }: Describe & {
  quote: InventoryQuoteSummary; now: number; travelers: number; current?: boolean;
  warning: string | null;
  /** Why it cannot be chosen. */
  blocked?: string | null;
  children?: React.ReactNode;
}) {
  const expired = isExpired(quote, now);
  const checked = quote.status === "live" && !quote.needs_verification && !expired;
  const { terms, notes } = termsOf(quote);
  return (
    <li className="space-y-2 rounded-xl border border-border bg-surface p-5" data-testid="price-option">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <h3 className="text-[17px] font-semibold text-text">{title(quote)}{current ? <span className="font-normal text-text-muted"> (in your plan now)</span> : null}</h3>
        <TrustChip variant={checked ? "verified" : "needs-verification"} label={expired ? "Expired price" : "Check before booking"} />
      </div>
      {detail(quote).map((line) => <p key={line} className="text-[15px] text-text">{line}</p>)}
      <p className="flex flex-wrap items-baseline gap-x-3 text-[15px] text-text-muted">
        <MoneyText minor={quote.source_amount_minor} currency={quote.source_currency} className="text-[18px] font-semibold text-text" />
        {priceCovers(quote, travelers)}
      </p>
      {terms.map((term) => <p key={term} className="text-[15px] text-text">{term}</p>)}
      {warning ? <p className="text-[15px] font-semibold text-text">{warning}</p> : null}
      <p className="text-[14px] text-text-muted">From {quote.attribution ?? quote.provider_id}. Fetched {formatMoment(quote.retrieved_at)}.</p>
      {notes.map((note) => <p key={note} className="text-[14px] text-text-muted">{note}</p>)}
      {current ? null : blocked ? <p className="text-[15px] font-semibold text-text">{blocked}</p> : children}
    </li>
  );
}

function Observations({ seen }: { seen: FlightPriceObservation[] }) {
  return (
    <section aria-label="Prices seen, not bookable" className="space-y-3">
      <h3 className="text-[17px] font-semibold text-text">Also seen, but not bookable</h3>
      <p className="text-[15px] text-text-muted">These are prices seen for the route without full flight details, so they can&rsquo;t be chosen.</p>
      <ul className="divide-y divide-border border-y border-border">
        {seen.map((item) => (
          <li key={item.id} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 py-3 text-[15px]" data-testid="price-observation">
            <span className="text-text">{item.carrier_name ?? "Airline not given"}, {item.origin} to {item.destination}<span className="block text-[14px] text-text-muted">Seen {formatMoment(item.observed_at)}</span></span>
            <span className="flex items-center gap-3"><MoneyText minor={item.observed_total_minor} currency={item.currency} /><TrustChip variant="needs-verification" label="Not bookable" /></span>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** The plan now and the plan after, both worked out by the server. */
function Comparison({ domain, preview: { before, after, notes }, about, warning, children }: {
  domain: PriceDomain; preview: Preview; children: React.ReactNode;
  /** Which flight or room this is: two can share a name. */
  about: string[];
  warning: string | null;
}) {
  const rows = [
    [domain === "hotel" ? "Hotel" : "Flight", before.price, after.price],
    ["Whole trip", before.trip, after.trip],
    ["Rewards value", before.rewards, after.rewards],
    ["Forex fees", before.forex, after.forex],
    ["After cards and points", before.effective, after.effective],
  ] as const;
  const now = new Set(before.pay.map((row) => `${row.line_id} ${row.action_sentence}`));
  const changed = after.pay.filter((row) => !now.has(`${row.line_id} ${row.action_sentence}`));
  return (
    <div className="space-y-6" data-testid="price-preview">
      <div className="space-y-1 text-[15px] text-text">
        {about.map((line) => <p key={line}>{line}</p>)}
        {warning ? <p className="pt-1 font-semibold">{warning}</p> : null}
      </div>
      <table className="w-full text-left text-[16px]">
        <thead><tr className="border-b border-border text-[14px] text-text-muted"><th scope="col" className="py-2 font-semibold">In your plan</th><th scope="col" className="py-2 text-right font-semibold">Now</th><th scope="col" className="py-2 text-right font-semibold">With this {domain}</th></tr></thead>
        <tbody className="divide-y divide-border">
          {rows.map(([label, was, will], index) => (
            <tr key={label}>
              <th scope="row" className="py-3 font-normal text-text">{label}</th>
              <td className="py-3 text-right text-text-muted"><MoneyText minor={was} currency={index === 0 ? before.currency : undefined} /></td>
              <td className="py-3 text-right font-semibold text-text"><MoneyText minor={will} currency={index === 0 ? after.currency : undefined} /></td>
            </tr>
          ))}
        </tbody>
      </table>
      <div>
        <h3 className="text-[16px] font-semibold text-text">How you would pay</h3>
        {changed.length === 0 ? <p className="mt-1 text-[15px] text-text">Your card payments stay the same.</p> : (
          <ul className="mt-1 divide-y divide-border">
            {changed.map((row) => <li key={row.line_id} className="py-2 text-[15px] text-text"><span className="block text-[14px] text-text-muted">{row.label}</span>{row.action_sentence}</li>)}
          </ul>
        )}
      </div>
      <div className="space-y-1.5">{notes.map((note) => <p key={note} className="text-[14px] text-text-muted">{note}</p>)}</div>
      <div className="flex flex-wrap gap-4">{children}</div>
    </div>
  );
}
