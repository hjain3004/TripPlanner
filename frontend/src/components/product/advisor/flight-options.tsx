"use client";

import { ExternalLinkIcon } from "lucide-react";
import { AdvisorProblem, count, Notice, Unverified, Working } from "@/components/product/advisor/advisor-parts";
import { CardChip } from "@/components/product/card-face";
import { MoneyText } from "@/components/product/money-text";
import { Button } from "@/components/ui/button";
import { airportName } from "@/lib/advisor/airports";
import type { Cabin } from "@/lib/advisor/answers";
import { plainNote, programName, sourceName } from "@/lib/advisor/names";
import { useFlightOptions, type FlightSearch } from "@/lib/advisor/use-advisor";
import type { PlanOptionsOut, RankedPointDeal } from "@/lib/api";
import { formatDay } from "@/lib/plan/dates";
import { cn } from "@/lib/utils";

export const CABINS: Record<Cabin, string> = { economy: "Economy", premium: "Premium economy", business: "Business", first: "First" };

/** Ways to pay for one flight with the points held, in the order the server ranked them. */
export function FlightOptions({ search, options, heading: Heading = "h3" }: { search: FlightSearch; options?: PlanOptionsOut; heading?: "h2" | "h3" }) {
  const query = useFlightOptions(search);
  const title = `${airportName(search.origin)} to ${airportName(search.destination)}`;
  const deals = query.data?.deal_result.deals ?? [];
  const best = deals[0];
  return (
    <section data-testid="flight-options" aria-label={`${title} on points`}>
      <Heading className="text-[24px] font-semibold leading-[1.15] tracking-[-0.02em] text-text">{title}</Heading>
      <p className="mt-1 text-[16px] text-text-muted">
        {CABINS[search.cabin]}, one way, {formatDay(search.date, true)}, {search.travelers === 1 ? "1 traveler" : `${search.travelers} travelers`}
      </p>
      <div className="mt-6">
        {Object.keys(search.held.points).length === 0 ? (
          <Notice>Add the points you have on your cards, and we&rsquo;ll show which ones can pay for this flight. <a href="#your-cards" className="font-semibold text-primary underline underline-offset-4">Add your points</a></Notice>
        ) : query.isPending ? <Working label="Looking for ways to pay with points" />
          : query.isError ? <AdvisorProblem error={query.error} onRetry={() => void query.refetch()} />
          : !best ? (
            <Notice>Your points don&rsquo;t cover this flight with any partner we know. Try another cabin, or fewer travelers.</Notice>
          ) : (
            <div className="space-y-6">
              {best.net_savings_vs_cash_minor != null && best.net_savings_vs_cash_minor <= 0
                ? <Notice><strong className="font-semibold">Pay cash for this one.</strong>{" "}Once you count what your points are worth, none of these beats the price you found.</Notice>
                : null}
              <ol className="space-y-5">
                {deals.map((deal) => <FlightOption key={`${deal.rank}-${deal.program_id}`} deal={deal} first={deal === best} options={options} />)}
              </ol>
              <Unverified>We have not checked that seats are free. Miles, fees and the value of your points are our estimates.</Unverified>
            </div>
          )}
      </div>
    </section>
  );
}

function FlightOption({ deal, first, options }: { deal: RankedPointDeal; first: boolean; options?: PlanOptionsOut }) {
  const program = programName(deal.program_id);
  const used = Object.entries(deal.source_points_used);
  const through = deal.funding_path.slice(1, -1).map(programName);
  const saving = deal.net_savings_vs_cash_minor;
  const notes = [...new Set([...(deal.clarifications_needed ?? []), ...deal.gotchas].map(plainNote))];
  return (
    <li data-testid="flight-option" className={cn("rounded-lg border bg-surface p-5 sm:p-6", first ? "border-primary" : "border-border")}>
      <div className="grid gap-x-10 gap-y-5 md:grid-cols-[minmax(0,1fr)_auto]">
        <div className="min-w-0">
          {first ? <p className="mb-2.5 w-fit rounded-full bg-accent-3 px-2.5 py-0.5 text-[13px] font-semibold text-text">Lowest total cost</p> : null}
          <h4 className="text-[20px] font-semibold leading-tight tracking-[-0.02em] text-text">Book with {program}</h4>
          <ul className="mt-4 space-y-2.5">
            {used.map(([id, points]) => (
              <li key={id} className="flex items-center gap-3 text-[16px] text-text">
                <CardChip cardId={id} />
                <span className="tabular-nums">Move {count(points)} {sourceName(id, options)} points</span>
              </li>
            ))}
          </ul>
          <p className="mt-3 text-[15px] leading-[1.55] text-text-muted tabular-nums">
            {through.length > 0 ? `First to ${through.join(", then ")}, then to ${program}. ` : ""}
            You need {count(deal.miles_required)} {program}{/avios/i.test(program) ? "" : " miles"}.
          </p>
        </div>
        <dl className="grid content-start gap-y-3 md:min-w-[230px] md:text-right">
          <div>
            <dt className="text-[14px] text-text-muted">You pay in taxes and fees</dt>
            <dd className="text-[24px] font-semibold leading-tight tracking-[-0.02em] text-text"><MoneyText minor={deal.taxes_yq_minor} currency={deal.currency} /></dd>
          </div>
          <div>
            <dt className="text-[14px] text-text-muted">Total, counting your points&rsquo; value</dt>
            <dd className="text-[16px] font-semibold text-text"><MoneyText minor={deal.true_effective_cost_minor} currency={deal.currency} /></dd>
          </div>
          {saving != null ? (
            <div>
              <dt className="sr-only">Against the cash price</dt>
              <dd className={cn("text-[15px] font-semibold", saving > 0 ? "text-savings-text" : "text-text")}>
                {saving === 0 ? "The same as paying cash" : <><MoneyText minor={Math.abs(saving)} currency={deal.currency} /> {saving > 0 ? "less than paying cash" : "more than paying cash"}</>}
              </dd>
            </div>
          ) : null}
        </dl>
      </div>
      <div className="mt-5 flex flex-wrap items-start gap-x-6 gap-y-2 border-t border-border pt-4">
        {deal.verification_url ? (
          <Button asChild variant={first ? "default" : "outline"}>
            <a href={deal.verification_url} target="_blank" rel="noreferrer">Check for seats<ExternalLinkIcon aria-hidden="true" /><span className="sr-only"> with {program} (opens a new tab)</span></a>
          </Button>
        ) : null}
        {notes.length > 0 ? (
          <details className="min-w-0 flex-1 basis-[280px] text-[15px] leading-[1.55] text-text-muted">
            <summary className="flex min-h-11 w-fit cursor-pointer items-center font-semibold text-primary underline underline-offset-4">Good to know<span className="sr-only"> about {program}</span></summary>
            <ul className="mt-1 max-w-[70ch] list-disc space-y-1.5 pl-5">{notes.map((note) => <li key={note}>{note}</li>)}</ul>
          </details>
        ) : null}
      </div>
    </li>
  );
}
