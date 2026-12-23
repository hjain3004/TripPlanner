"use client";

import { useRef, useState, type ReactNode } from "react";
import dynamic from "next/dynamic";
import { Button } from "@/components/ui/button";
import type {
  AddItem,
  MoveItem,
  PlanJobStatus,
  RemoveItem,
  ReorderDay,
  ReplaceItem,
} from "@/lib/api";
import { AppFrame } from "@/components/product/app-frame";
import { VerdictHeader } from "@/components/product/verdict-header";
import { ItineraryTimeline } from "@/components/product/itinerary-timeline";
import { MoneyText } from "@/components/product/money-text";
import { PaymentStrategyCard } from "@/components/product/payment-strategy-card";
import { TransferPlanPanel } from "@/components/product/transfer-plan-panel";
import { BookingChecklist } from "@/components/product/booking-checklist";
import { TrustChip } from "@/components/product/trust-chip";
import { TripMap } from "@/components/product/trip-map";
import { AssumptionsFooter } from "@/components/product/assumptions-footer";
import { TravelInventory } from "@/components/product/travel-inventory";

const GsapEntrance = dynamic(
  () => import("@/components/product/gsap-entrance").then((m) => ({ default: m.GsapEntrance })),
  { ssr: false }
);

export function ResultsView({ report: initialReport, onRetry }: {
  report: NonNullable<PlanJobStatus["report"]>;
  onRetry: () => void;
}) {
  const [report, setReport] = useState(initialReport);
  const [isRecomputing, setIsRecomputing] = useState(false);
  const [isRefreshingProse, setIsRefreshingProse] = useState(false);
  const [recomputeError, setRecomputeError] = useState<string | null>(null);
  const [lastFailedEdit, setLastFailedEdit] = useState<
    (({ op: "move_item" } & MoveItem) | ({ op: "remove_item" } & RemoveItem) | ({ op: "reorder_day" } & ReorderDay) | ({ op: "add_item" } & AddItem) | ({ op: "replace_item" } & ReplaceItem)) | null
  >(null);
  const [proseError, setProseError] = useState<string | null>(null);

  const requestSeqRef = useRef(0);
  const proseSeqRef = useRef(0);

  const bt = report.budget_totals;
  const destination = report.trip_spec?.destination_city ?? "destination";
  const numDays = report.itinerary?.days?.length ?? 0;

  const handleEdit = async (
    edit: ({ op: "move_item" } & MoveItem) | ({ op: "remove_item" } & RemoveItem) | ({ op: "reorder_day" } & ReorderDay) | ({ op: "add_item" } & AddItem) | ({ op: "replace_item" } & ReplaceItem)
  ) => {
    if (isRecomputing) return;
    const currentSeq = ++requestSeqRef.current;
    setIsRecomputing(true);
    setRecomputeError(null);
    setLastFailedEdit(null);
    try {
      const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";
      const resp = await fetch(`${apiBase}/plan/recompute`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          trip_spec: report.trip_spec,
          itinerary: report.itinerary,
          edit,
          previous_freshness: report.freshness,
        }),
      });
      if (currentSeq !== requestSeqRef.current) return;
      if (!resp.ok) {
        throw new Error(`Recompute failed (${resp.status}): ${resp.statusText}`);
      }
      const updated = await resp.json();
      if (currentSeq !== requestSeqRef.current) return;
      setReport(updated);
    } catch (err: unknown) {
      if (currentSeq !== requestSeqRef.current) return;
      setLastFailedEdit(edit);
      setRecomputeError(err instanceof Error ? err.message : "Failed to recompute plan");
    } finally {
      if (currentSeq === requestSeqRef.current) {
        setIsRecomputing(false);
      }
    }
  };

  const handleRefreshProse = async () => {
    if (isRecomputing || isRefreshingProse) return;
    const currentSeq = ++proseSeqRef.current;
    setIsRefreshingProse(true);
    setProseError(null);
    try {
      const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";
      const resp = await fetch(`${apiBase}/plan/refresh-prose`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          trip_spec: report.trip_spec,
          itinerary: report.itinerary,
          kernel_result: {
            optimizer_result: report.optimizer_result,
            transfer_advice: report.transfer_advice,
          },
          previous_freshness: report.freshness,
        }),
      });
      if (currentSeq !== proseSeqRef.current) return;
      if (!resp.ok) {
        throw new Error(`Prose refresh failed (${resp.status}): ${resp.statusText}`);
      }
      const updated = await resp.json();
      if (currentSeq !== proseSeqRef.current) return;
      setReport(updated);
    } catch (err: unknown) {
      if (currentSeq !== proseSeqRef.current) return;
      setProseError(err instanceof Error ? err.message : "Failed to refresh explanation");
    } finally {
      if (currentSeq === proseSeqRef.current) {
        setIsRefreshingProse(false);
      }
    }
  };

  const assignments = report.optimizer_result?.assignments ?? [];
  const strategyRows = assignments.length === 0 ? report.payment_strategy ?? [] : [];
  const checklist = report.booking_checklist ?? [];
  const warnings = report.provenance_warnings ?? [];
  const gaps = report.region_capability?.known_gaps ?? [];
  const catalog = report.region_capability?.catalog_status;
  const sections = [
    ["itinerary", "Itinerary"],
    ["budget", "Budget"],
    ...(assignments.length + strategyRows.length > 0 ? [["payment", "How to pay"]] : []),
    ...(report.transfer_advice ? [["points", "Points"]] : []),
    ...(checklist.length > 0 ? [["checklist", "Checklist"]] : []),
  ] as [string, string][];

  return (
    <div data-testid="results-view">
      <AppFrame
        className="space-y-16 pt-0 sm:pt-0"
        cover={<VerdictHeader totals={bt} destination={destination} days={numDays} confidence={report.confidence} summary={report.summary} />}
      >
        <nav aria-label="Parts of this plan" className="sticky top-0 z-30 -mx-5 mb-10 flex gap-7 overflow-x-auto border-b border-border bg-bg px-5 text-[15px] font-semibold sm:mx-0 sm:px-0">
          {sections.map(([id, label]) => (
            <a key={id} href={`#${id}`} className="relative inline-flex min-h-14 shrink-0 items-center text-text-muted transition-colors after:absolute after:inset-x-0 after:bottom-0 after:h-[3px] after:origin-left after:scale-x-0 after:rounded-full after:bg-accent-3 after:transition-transform hover:text-text hover:after:scale-x-100">{label}</a>
          ))}
        </nav>

        {report.freshness?.prose === "stale" || proseError || recomputeError || report.region_capability ? (
          <div className="-mt-6 space-y-4">
            {report.freshness?.prose === "stale" && (
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1" data-testid="stale-prose-marker">
                <TrustChip variant="needs-verification" label="Written before your last edit" />
                <button
                  type="button"
                  onClick={handleRefreshProse}
                  disabled={isRefreshingProse || isRecomputing}
                  className="min-h-11 cursor-pointer text-[15px] font-semibold text-primary underline-offset-4 hover:underline disabled:opacity-50"
                >
                  {isRefreshingProse ? "Refreshing explanation..." : "Refresh explanation"}
                </button>
              </div>
            )}
            {proseError && (
              <div className="rounded-lg border border-danger/40 bg-surface px-4 py-3 text-[15px] text-danger flex flex-wrap items-center justify-between gap-3" role="alert">
                <span>{proseError}</span>
                <button type="button" onClick={handleRefreshProse} className="min-h-10 rounded-md bg-danger px-4 text-[14px] font-semibold text-text-on-primary transition-opacity hover:opacity-90 cursor-pointer">Retry</button>
              </div>
            )}
            {recomputeError && (
              <div className="rounded-lg border border-danger/40 bg-surface px-4 py-3 text-[15px] text-danger flex flex-wrap items-center justify-between gap-3" role="alert">
                <span>{recomputeError}</span>
                {lastFailedEdit && (
                  <button type="button" onClick={() => handleEdit(lastFailedEdit)} className="min-h-10 rounded-md bg-danger px-4 text-[14px] font-semibold text-text-on-primary transition-opacity hover:opacity-90 cursor-pointer">Retry</button>
                )}
              </div>
            )}
            {report.region_capability && (
              <div className="flex flex-wrap items-center gap-2" data-testid="region-capability-note">
                {catalog === "provisioning" && (
                  <TrustChip variant="needs-verification" label="Places catalog is being prepared offline; using curated highlights for this run" />
                )}
                {catalog === "absent" && (
                  <TrustChip variant="needs-verification" label={`Curated highlights only — no open data place catalog active for ${report.region_capability.region}`} />
                )}
                {gaps.map((gap, i) => <TrustChip key={i} variant="needs-verification" label={gap} />)}
              </div>
            )}
          </div>
        ) : null}

        <GsapEntrance />

        <section id="itinerary" className="gsap-section" aria-busy={isRecomputing}>
          <SectionHeading intro={report.itinerary_overview} chip={report.freshness?.itinerary === "recomputed" ? "Recomputed after edit" : undefined}>Itinerary</SectionHeading>
          <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_minmax(340px,44%)] lg:gap-10">
            <div className="order-2 lg:order-1">
              <ItineraryTimeline
                itinerary={report.itinerary}
                assignments={report.optimizer_result?.assignments}
                destination={destination}
                onEdit={handleEdit}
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

        <section id="budget" className="gsap-section">
          <SectionHeading chip={report.freshness?.budget === "recomputed" ? "Recomputed live" : undefined}>Budget</SectionHeading>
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
          {report.payment_overview && <p className="mt-6 max-w-[70ch] text-[15px] leading-relaxed text-text-muted">{report.payment_overview}</p>}
        </section>

        {assignments.length > 0 && (
          <section id="payment" className="gsap-section">
            <SectionHeading>Payment strategy</SectionHeading>
            <div className="grid items-start gap-5 md:grid-cols-2">
              {assignments.map((assignment) => <PaymentStrategyCard key={assignment.line.id} assignment={assignment} />)}
            </div>
          </section>
        )}
        {strategyRows.length > 0 && (
          <section id="payment" className="gsap-section">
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
          <section id="points" className="gsap-section">
            <SectionHeading>Points & transfers</SectionHeading>
            <TransferPlanPanel advice={report.transfer_advice} />
          </section>
        )}

        {checklist.length > 0 && (
          <section id="checklist" className="gsap-section">
            <BookingChecklist steps={checklist} />
          </section>
        )}

        {warnings.length > 0 && (
          <section className="gsap-section">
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
          assumptions={report.assumptions ?? []}
          disclaimers={report.caveats}
          minVerifiedDate={report.trip_spec?.start_date}
          footer={report.footer}
        />

        {report.transfer_advice?.recommendation?.kind === "NO_DATA" && !report.transfer_advice?.plans?.length && (
          <p className="text-[15px] text-text-muted">Share your points balances to unlock transfer recommendations.</p>
        )}

        <Button variant="outline" size="lg" onClick={onRetry}>Plan another trip</Button>
      </AppFrame>
    </div>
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
