"use client";

import type { ReactNode } from "react";
import type { FinalReport } from "@/lib/api";
import { AssumptionsFooter } from "@/components/product/assumptions-footer";
import { BookingChecklist } from "@/components/product/booking-checklist";
import { ItineraryTimeline } from "@/components/product/itinerary-timeline";
import { MoneyText } from "@/components/product/money-text";
import { PaymentStrategyCard } from "@/components/product/payment-strategy-card";
import { TransferPlanPanel } from "@/components/product/transfer-plan-panel";
import { TravelInventory } from "@/components/product/travel-inventory";
import { TripMap } from "@/components/product/trip-map";
import { TrustChip } from "@/components/product/trust-chip";

/** Every section of a plan under its cover, for a plan just made and for a saved one. Read-only without `onEdit`. */
export function PlanBody({ report, onEdit, isRecomputing = false, notices }: {
  report: FinalReport;
  onEdit?: React.ComponentProps<typeof ItineraryTimeline>["onEdit"];
  isRecomputing?: boolean;
  /** Shown between the section links and the itinerary. */
  notices?: ReactNode;
}) {
  const bt = report.budget_totals;
  const destination = report.trip_spec?.destination_city ?? "destination";
  const assignments = report.optimizer_result?.assignments ?? [];
  const strategyRows = assignments.length === 0 ? report.payment_strategy ?? [] : [];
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
      <nav aria-label="Parts of this plan" className="sticky top-0 z-30 -mx-5 mb-10 flex gap-7 overflow-x-auto border-b border-border bg-bg px-5 text-[15px] font-semibold sm:mx-0 sm:px-0">
        {sections.map(([id, label]) => (
          <a key={id} href={`#${id}`} className="relative inline-flex min-h-14 shrink-0 items-center text-text-muted transition-colors after:absolute after:inset-x-0 after:bottom-0 after:h-[3px] after:origin-left after:scale-x-0 after:rounded-full after:bg-accent-3 after:transition-transform hover:text-text hover:after:scale-x-100">{label}</a>
        ))}
      </nav>

      {notices}

      <section id="itinerary" aria-busy={isRecomputing}>
        <SectionHeading intro={report.itinerary_overview} chip={report.freshness?.itinerary === "recomputed" ? "Recomputed after edit" : undefined}>Itinerary</SectionHeading>
        <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_minmax(340px,44%)] lg:gap-10">
          <div className="order-2 lg:order-1">
            <ItineraryTimeline
              itinerary={report.itinerary}
              assignments={report.optimizer_result?.assignments}
              destination={destination}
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

      {report.travel_inventory && <TravelInventory inventory={report.travel_inventory} />}

      <section id="budget">
        <SectionHeading chip={report.freshness?.budget === "recomputed" ? "Recomputed live" : undefined}>Budget</SectionHeading>
        {bt.gross_minor === 0 ? <p className="text-[16px] text-text">We have no prices for this trip yet, so there is no budget to show.</p> : (
          <div className="grid gap-x-10 gap-y-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
            <div className="flex flex-col justify-between gap-8 rounded-lg bg-accent-2 p-6 sm:p-8">
              <CostBars gross={bt.gross_minor} effective={bt.effective_cost_minor} />
              {bt.savings_pct_bp != null && (
                <div className="flex items-baseline justify-between gap-4 border-t border-text/10 pt-5">
                  <span className="text-[16px] font-semibold text-text">Total savings</span>
                  <span className="text-[34px] font-bold leading-none tracking-[-0.03em] text-savings-text tabular-nums">{(bt.savings_pct_bp / 100).toFixed(1)}%</span>
                </div>
              )}
          </div>
          <div>
            <h3 className="text-[16px] font-semibold text-text">Cost breakdown</h3>
            <div className="mt-2 divide-y divide-border">
              <Row label="Gross cost" minor={bt.gross_minor} />
              <Row label="Discounts" minor={bt.discounts_minor} />
              <Row label="Rewards value" minor={bt.rewards_value_minor} />
              <Row label="Forex fees" minor={bt.forex_fees_minor} />
              <Row label="Effective cost" minor={bt.effective_cost_minor} bold />
              <Row label="Cash outlay now" minor={bt.cash_outlay_now_minor} />
              <Row label="Deferred value" minor={bt.deferred_value_minor} />
            </div>
          </div>
        </div>
        )}
        {report.payment_overview && <p className="mt-6 max-w-[70ch] text-[15px] leading-relaxed text-text-muted">{report.payment_overview}</p>}
      </section>

      {assignments.length > 0 && (
        <section id="payment">
          <SectionHeading>Payment strategy</SectionHeading>
          <div className="grid items-start gap-5 md:grid-cols-2">
            {assignments.map((assignment) => <PaymentStrategyCard key={assignment.line.id} assignment={assignment} />)}
          </div>
        </section>
      )}
      {strategyRows.length > 0 && (
        <section id="payment">
          <SectionHeading>Payment strategy</SectionHeading>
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
          <TransferPlanPanel advice={report.transfer_advice} />
        </section>
      )}

      {checklist.length > 0 && (
        <section id="checklist">
          <BookingChecklist steps={checklist} />
        </section>
      )}

      {warnings.length > 0 && (
        <section>
          <SectionHeading>Data quality</SectionHeading>
          <ul className="divide-y divide-border border-y border-border">
            {warnings.map((w, i) => (
              <li key={i} className="flex flex-wrap items-start gap-x-4 gap-y-2 py-3.5 text-[15px]">
                <TrustChip variant="warning" label="needs verification" />
                <span className="min-w-0 flex-1 basis-60 text-text">{w}</span>
              </li>
            ))}
          </ul>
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
function CostBars({ gross, effective }: { gross: number; effective: number }) {
  const most = Math.max(gross, effective, 1);
  return (
    <div className="space-y-6">
      {([["Before cards and points", gross, "bg-text-faint"], ["After cards and points", effective, "bg-accent-3"]] as const).map(([label, minor, fill]) => (
        <div key={label}>
          <div className="flex flex-wrap items-baseline justify-between gap-x-4">
            <span className="text-[15px] text-text-muted">{label}</span>
            <MoneyText minor={minor} className="text-[22px] font-semibold tracking-[-0.02em] text-text" />
          </div>
          <div aria-hidden="true" className="mt-2 h-4 overflow-hidden rounded-full bg-surface">
            <div className={`h-full rounded-full ${fill}`} style={{ width: `${Math.max(0, (minor / most) * 100)}%` }} />
          </div>
        </div>
      ))}
    </div>
  );
}

function Row({ label, minor, bold }: { label: string; minor: number; bold?: boolean }) {
  return (
    <div className="flex items-baseline justify-between gap-4 py-3 text-[16px]">
      <span className={bold ? "font-semibold text-text" : "text-text-muted"}>{label}</span>
      <MoneyText minor={minor} className={bold ? "font-bold text-text" : "text-text"} />
    </div>
  );
}
