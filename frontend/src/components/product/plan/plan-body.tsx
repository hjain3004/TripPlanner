"use client";

import type { ReactNode } from "react";
import type { FinalReport } from "@/lib/api";
import { AssumptionsFooter } from "@/components/product/assumptions-footer";
import { BookingChecklist, type SavedTicks } from "@/components/product/booking-checklist";
import { BudgetRows } from "@/components/product/budget-rows";
import { ItineraryTimeline } from "@/components/product/itinerary-timeline";
import { MoneyText } from "@/components/product/money-text";
import { planCurrency } from "@/lib/plan/money";
import { PriceWarnings } from "@/components/product/plan/price-warnings";
import { PlanNav } from "@/components/product/plan/plan-nav";
import { PaymentStrategyCard } from "@/components/product/payment-strategy-card";
import { TransferPlanPanel } from "@/components/product/transfer-plan-panel";
import { TravelInventory } from "@/components/product/travel-inventory";
import { TripMap } from "@/components/product/trip-map";
import { formatDay } from "@/lib/plan/dates";
import { TrustChip } from "@/components/product/trust-chip";
import { Fold } from "@/components/ui/fold";
import { useSession } from "@/lib/auth/use-session";
import { usePlanOptions } from "@/lib/plan/use-plan-options";
import { unverifiedFact } from "@/lib/plan/unverified";

/** Every section of a plan under its cover, for a plan just made and for a saved one. Read-only without `onEdit`. */
export function PlanBody({ report, onEdit, isRecomputing = false, notices, priceChoices, savedTicks }: {
  report: FinalReport;
  onEdit?: React.ComponentProps<typeof ItineraryTimeline>["onEdit"];
  isRecomputing?: boolean;
  /** Shown between the section links and the itinerary. */
  notices?: ReactNode;
  /** Shown right under the flight and hotel prices. */
  priceChoices?: ReactNode;
  /** The checklist ticks kept with a saved trip. */
  savedTicks?: SavedTicks;
}) {
  const bt = report.budget_totals;
  const currency = planCurrency(report);
  const destination = report.trip_spec?.destination_city ?? "destination";
  const { status: sessionStatus } = useSession();
  const { data: planOptions } = usePlanOptions();
  const tripadvisorEnabled =
    sessionStatus === "signed-in" && planOptions?.tripadvisor_available === true;
  // With no prices, every card comes back as worth nothing, so there is no advice to give.
  const priced = bt.gross_minor !== 0;
  const assignments = priced ? report.optimizer_result?.assignments ?? [] : [];
  // A stop at zero needs no card. Most have no known price, so a "₹0.00" card would read as free.
  const paid = assignments.filter((assignment) => assignment.line.amount_minor !== 0);
  const unpaid = assignments.filter((assignment) => assignment.line.amount_minor === 0);
  const whyByLine = new Map((report.payment_strategy ?? []).map((row) => [row.line_id, row.why]));
  const strategyRows = priced && assignments.length === 0 ? report.payment_strategy ?? [] : [];
  const checklist = report.booking_checklist ?? [];
  const warnings = report.provenance_warnings ?? [];
  const sections = [
    ["itinerary", "Itinerary"],
    ["budget", "Budget"],
    ...(assignments.length + strategyRows.length > 0 ? [["payment", "How to pay"]] : []),
    ...(report.transfer_advice ? [["points", "Points"]] : []),
    ...(checklist.length > 0 ? [["checklist", "Checklist"]] : []),
  ] as [string, string][];

  return (
    <>
      <PlanNav sections={sections} />

      {report.summary ? <p className="max-w-[60ch] text-[20px] leading-[1.55] tracking-[-0.01em] text-text">{report.summary.replace(/\d{4}-\d{2}-\d{2}/g, (day) => formatDay(day, true))}</p> : null}

      <PriceWarnings assumptions={report.assumptions ?? []} />

      {notices}

      <section id="itinerary" aria-busy={isRecomputing}>
        <SectionHeading intro={report.itinerary_overview} chip={report.freshness?.itinerary === "recomputed" ? "Recomputed after edit" : undefined}>Itinerary</SectionHeading>
        <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_minmax(340px,44%)] lg:gap-10">
          <div className="order-2 lg:order-1">
            <ItineraryTimeline
              itinerary={report.itinerary}
              assignments={assignments}
              destination={destination}
              tripadvisorEnabled={tripadvisorEnabled}
              onEdit={onEdit}
              isRecomputing={isRecomputing}
            />
          </div>
          <div className="order-1 lg:order-2">
            <div className="lg:sticky lg:top-20">
              <TripMap itinerary={report.itinerary} destination={destination} />
            </div>
          </div>
        </div>
      </section>

      {report.travel_inventory && <TravelInventory inventory={report.travel_inventory} currency={currency} />}
      {priceChoices}

      <section id="budget">
        <SectionHeading chip={report.freshness?.budget === "recomputed" ? "Recomputed live" : undefined}>Budget</SectionHeading>
        {!priced ? <p className="text-[16px] text-text">We have no prices for this trip yet, so there is no budget or card advice to show.</p> : (
          <div className="grid gap-x-10 gap-y-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
            <div className="flex flex-col justify-between gap-8 rounded-xl bg-accent-2 p-6 sm:p-8">
              <CostBars currency={currency} gross={bt.gross_minor} effective={bt.effective_cost_minor} />
              {bt.savings_pct_bp != null && (
                <div className="flex items-baseline justify-between gap-4 border-t border-text/10 pt-5">
                  <span className="text-[16px] font-semibold text-text">Total savings</span>
                  <span className="text-[34px] font-bold leading-none tracking-[-0.03em] text-savings-text tabular-nums">{(bt.savings_pct_bp / 100).toFixed(1)}%</span>
                </div>
              )}
          </div>
          <div>
            <h3 className="text-[16px] font-semibold text-text">Cost breakdown</h3>
            <BudgetRows totals={bt} currency={currency} />
          </div>
        </div>
        )}
        {priced && report.payment_overview && <p className="mt-6 max-w-[70ch] text-[15px] leading-relaxed text-text-muted">{report.payment_overview}</p>}
      </section>

      {assignments.length > 0 && (
        <section id="payment">
          <SectionHeading intro="The best card for each part of the trip, and what it gives back.">How to pay</SectionHeading>
          <div className="grid items-start gap-5 md:grid-cols-2">
            {paid.map((assignment) => <PaymentStrategyCard key={assignment.line.id} assignment={assignment} why={whyByLine.get(assignment.line.id)} />)}
          </div>
          {unpaid.length > 0 && <p className="mt-6 max-w-[70ch] text-[15px] leading-relaxed text-text-muted">No card picked for {unpaid.map((assignment) => assignment.line.label).join(", ")}. This plan has no cost for {unpaid.length === 1 ? "it" : "them"}, but you may still pay on the day.</p>}
        </section>
      )}
      {strategyRows.length > 0 && (
        <section id="payment">
          <SectionHeading intro="The best card for each part of the trip, and what it gives back.">How to pay</SectionHeading>
          <ul className="divide-y divide-border border-y border-border text-[16px]">
            {strategyRows.map((row, i) => (
              <li key={i} className="grid gap-1 py-4 sm:grid-cols-[10rem_1fr] sm:gap-6">
                <span className="break-words text-[14px] text-text-muted">{row.line_id}</span>
                <span>{row.action_sentence}</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {report.transfer_advice && (
        <section id="points">
          <SectionHeading>Points & transfers</SectionHeading>
          <TransferPlanPanel advice={report.transfer_advice} currency={currency} />
        </section>
      )}

      {checklist.length > 0 && (
        <section id="checklist">
          <BookingChecklist steps={checklist} saved={savedTicks} />
        </section>
      )}

      {warnings.length > 0 && (
        <section>
          <div className="mb-5 flex flex-wrap items-center gap-x-4 gap-y-2">
            <h2 className="font-ui text-h2 font-semibold tracking-[-0.02em]">Not checked by a person</h2>
            <TrustChip variant="warning" label="Needs verification" />
          </div>
          <p className="mb-5 max-w-[70ch] text-[16px] leading-relaxed text-text-muted">This plan uses card and program facts that no person has checked. Some were read from the bank&rsquo;s page by AI. Check them yourself before you pay.</p>
          <Fold summary="See which facts">
            <ul className="grid gap-x-10 sm:grid-cols-2">
              {warnings.map((w, i) => {
                const fact = unverifiedFact(w);
                return (
                  <li key={i} title={w} className="border-t border-border py-3 text-[16px] text-text">
                    {fact ? <>{fact.which}<span className="block text-[14px] text-text-muted">{fact.kind}</span></> : w}
                  </li>
                );
              })}
            </ul>
          </Fold>
        </section>
      )}

      <AssumptionsFooter
        assumptions={(report.assumptions ?? []).filter((note) => !report.travel_inventory || !note.startsWith("gateway:"))}
        disclaimers={report.caveats}
        footer={report.footer}
      />

      {report.transfer_advice?.recommendation?.kind === "NO_DATA" && !report.transfer_advice?.plans?.length && (
        <p className="text-[15px] text-text-muted">Share your points balances to unlock transfer recommendations.</p>
      )}
    </>
  );
}

function SectionHeading({ children, intro, chip }: { children: ReactNode; intro?: string | null; chip?: string }) {
  return (
    <div className="mb-7">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <h2 className="font-ui text-h2 font-semibold tracking-[-0.02em]">{children}</h2>
        {chip ? <TrustChip variant="verified" label={chip} /> : null}
      </div>
      {intro ? <p className="mt-2 max-w-[70ch] text-[16px] leading-relaxed text-text-muted">{intro}</p> : null}
    </div>
  );
}

/** The two totals on one scale. The amounts are the server's; only the bar lengths are worked out here. */
function CostBars({ currency, gross, effective }: { currency: string; gross: number; effective: number }) {
  const most = Math.max(gross, effective, 1);
  return (
    <div className="space-y-6">
      {([["Before cards and points", gross, "bg-text-faint"], ["After cards and points", effective, "bg-accent-3"]] as const).map(([label, minor, fill]) => (
        <div key={label}>
          <div className="flex flex-wrap items-baseline justify-between gap-x-4">
            <span className="text-[15px] text-text-muted">{label}</span>
            <MoneyText minor={minor} currency={currency} className="text-[22px] font-semibold tracking-[-0.02em] text-text" />
          </div>
          <div aria-hidden="true" className="grow-track mt-2 h-4 overflow-hidden rounded-full bg-surface">
            <div className={`grow-bar h-full rounded-full ${fill}`} style={{ width: `${Math.max(0, (minor / most) * 100)}%` }} />
          </div>
        </div>
      ))}
    </div>
  );
}
