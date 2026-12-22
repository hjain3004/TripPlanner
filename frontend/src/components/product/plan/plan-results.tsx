"use client";

import { useRef, useState } from "react";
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

  return (
    <div className="min-h-screen bg-bg font-ui text-text" data-testid="results-view">
      <div className="mx-auto max-w-2xl px-6 py-12 space-y-8">

        <VerdictHeader
          totals={bt}
          destination={destination}
          days={numDays}
          confidence={report.confidence}
        />

        {report.summary && (
          <p className="text-sm text-text-muted text-center -mt-4">{report.summary}</p>
        )}

        {report.travel_inventory && <><hr className="border-border" /><TravelInventory inventory={report.travel_inventory} /></>}

        {report.freshness?.prose === "stale" && (
          <div className="flex flex-wrap items-center justify-center gap-2 -mt-4" data-testid="stale-prose-marker">
            <TrustChip variant="needs-verification" label="Written before your last edit" />
            <button
              type="button"
              onClick={handleRefreshProse}
              disabled={isRefreshingProse || isRecomputing}
              className="text-xs font-medium text-accent-1 hover:underline cursor-pointer disabled:opacity-50"
            >
              {isRefreshingProse ? "Refreshing explanation..." : "Refresh explanation"}
            </button>
          </div>
        )}

        {proseError && (
          <div className="p-3 rounded bg-accent-2 border border-border text-xs text-danger flex items-center justify-between gap-2" role="alert">
            <span>{proseError}</span>
            <button
              type="button"
              onClick={handleRefreshProse}
              className="px-2 py-0.5 bg-danger text-text-on-primary text-xs rounded hover:opacity-90 transition-opacity font-medium cursor-pointer"
            >
              Retry
            </button>
          </div>
        )}

        {recomputeError && (
          <div className="p-3 rounded bg-accent-2 border border-border text-xs text-danger flex items-center justify-between gap-2" role="alert">
            <span>{recomputeError}</span>
            {lastFailedEdit && (
              <button
                type="button"
                onClick={() => handleEdit(lastFailedEdit)}
                className="px-2 py-0.5 bg-danger text-text-on-primary text-xs rounded hover:opacity-90 transition-opacity font-medium cursor-pointer"
              >
                Retry
              </button>
            )}
          </div>
        )}

        {report.region_capability && (
          <div className="flex flex-wrap items-center justify-center gap-2 -mt-4" data-testid="region-capability-note">
            {report.region_capability.catalog_status === "provisioning" && (
              <TrustChip
                variant="needs-verification"
                label="Places catalog is being prepared offline; using curated highlights for this run"
              />
            )}
            {report.region_capability.catalog_status === "absent" && (
              <TrustChip
                variant="needs-verification"
                label={`Curated highlights only — no open data place catalog active for ${report.region_capability.region}`}
              />
            )}
            {(report.region_capability.known_gaps?.length ?? 0) > 0 &&
              report.region_capability.known_gaps!.map((gap, i) => (
                <TrustChip key={i} variant="needs-verification" label={gap} />
              ))}
          </div>
        )}

        <GsapEntrance />

        {/* Itinerary */}
        <section className="gsap-section" aria-busy={isRecomputing}>
          <div className="flex items-center justify-between gap-2 mb-4">
            <h2 className="font-ui font-semibold text-h2">Itinerary</h2>
            {report.freshness?.itinerary === "recomputed" && (
              <TrustChip variant="verified" label="Recomputed after edit" />
            )}
          </div>
          {report.itinerary_overview && <p className="text-sm text-text-muted mb-4">{report.itinerary_overview}</p>}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-8">
            <ItineraryTimeline
              itinerary={report.itinerary}
              assignments={report.optimizer_result?.assignments}
              destination={destination}
              onEdit={handleEdit}
              isRecomputing={isRecomputing}
            />
            <div>
              <div className="sticky top-24">
                <TripMap 
                  itinerary={report.itinerary} 
                  destination={destination}
                />
              </div>
            </div>
          </div>
        </section>

        <hr className="border-border" />

        {/* Budget breakdown */}
        <section className="gsap-section">
          <div className="flex items-center justify-between gap-2 mb-4">
            <h2 className="font-ui font-semibold text-h2">Budget</h2>
            {report.freshness?.budget === "recomputed" && (
              <TrustChip variant="verified" label="Recomputed live" />
            )}
          </div>
          <div className="border border-border rounded-sm">
            <div className="px-4 py-2 border-b border-border">
              <span className="text-xs font-semibold uppercase tracking-wider text-text-muted">Cost breakdown</span>
            </div>
            <div className="px-4 space-y-1 py-2">
              <Row label="Gross cost" minor={bt.gross_minor} />
              <Row label="Discounts" minor={bt.discounts_minor} />
              <Row label="Rewards value" minor={bt.rewards_value_minor} />
              <Row label="Forex fees" minor={bt.forex_fees_minor} />
              <Row label="Effective cost" minor={bt.effective_cost_minor} bold />
              <Row label="Cash outlay now" minor={bt.cash_outlay_now_minor} />
              <Row label="Deferred value" minor={bt.deferred_value_minor} />
            </div>
          </div>
          {bt.savings_pct_bp != null && (
            /* token-lint-disable-next-line no-dead-classes -- arbitrary opacity values compile to direct CSS values, not class names */
            <div className="flex items-center justify-between px-4 py-3 mt-2 bg-accent-2/50 rounded-sm">
              <span className="text-sm font-medium text-text">Total savings</span>
              <span className="text-lg font-semibold text-savings-text tabular-nums">
                {(bt.savings_pct_bp / 100).toFixed(1)}%
              </span>
            </div>
          )}
          {report.payment_overview && <p className="text-xs text-text-muted mt-4">{report.payment_overview}</p>}
        </section>

        <hr className="border-border" />

        {/* Payment strategy */}
        {report.optimizer_result?.assignments && report.optimizer_result.assignments.length > 0 && (
          <section className="gsap-section">
            <h2 className="font-ui font-semibold text-h2 mb-4">Payment strategy</h2>
            <div className="space-y-3">
              {report.optimizer_result.assignments.map((assignment) => (
                <PaymentStrategyCard key={assignment.line.id} assignment={assignment} />
              ))}
            </div>
          </section>
        )}
        {report.payment_strategy && report.payment_strategy.length > 0 && !report.optimizer_result?.assignments?.length && (
          <section className="gsap-section">
            <h2 className="font-ui font-semibold text-h2 mb-4">Payment strategy</h2>
            <div className="space-y-2 text-sm">
              {report.payment_strategy.map((row, i) => (
                <div key={i} className="flex items-start gap-2">
                  <span className="font-mono text-xs text-text-muted w-16 shrink-0">{row.line_id}</span>
                  <span className="flex-1">{row.action_sentence}</span>
                </div>
              ))}
            </div>
          </section>
        )}

        {/* Transfer advice */}
        {report.transfer_advice && (
          <>
            <hr className="border-border" />
            <section className="gsap-section">
              <h2 className="font-ui font-semibold text-h2 mb-4">Points & transfers</h2>
              <TransferPlanPanel advice={report.transfer_advice} />
            </section>
          </>
        )}

        {/* Booking checklist */}
        {report.booking_checklist && report.booking_checklist.length > 0 && (
          <>
            <hr className="border-border" />
            <section className="gsap-section">
              <BookingChecklist steps={report.booking_checklist} />
            </section>
          </>
        )}

        {/* Provenance warnings */}
        {report.provenance_warnings && report.provenance_warnings.length > 0 && (
          <>
            <hr className="border-border" />
            <section className="gsap-section">
              <h2 className="font-ui font-semibold text-h2 mb-4">Data quality</h2>
              <div className="space-y-2">
                {report.provenance_warnings.map((w, i) => (
                  <div key={i} className="flex items-start gap-2 text-sm">
                    <TrustChip variant="warning" label="needs verification" />
                    <span className="text-text-muted">{w}</span>
                  </div>
                ))}
              </div>
            </section>
          </>
        )}

        {/* Assumptions and footer */}
        <AssumptionsFooter
          assumptions={report.assumptions ?? []}
          disclaimers={report.caveats}
          minVerifiedDate={report.trip_spec?.start_date}
          footer={report.footer}
        />

        {/* Transfer advice NO_DATA note */}
        {report.transfer_advice?.recommendation?.kind === "NO_DATA" && !report.transfer_advice?.plans?.length && (
          <div className="text-center">
            <p className="text-sm text-text-muted">Share your points balances to unlock transfer recommendations.</p>
          </div>
        )}

        <div className="text-center py-4">
          <Button variant="outline" onClick={onRetry}>Plan another trip</Button>
        </div>
      </div>
    </div>
  );
}

function Row({ label, minor, bold }: { label: string; minor: number; bold?: boolean }) {
  return (
    <div className="flex justify-between py-1.5">
      <span className="text-sm text-text-muted">{label}</span>
      <span className={`tabular-nums text-sm ${bold ? "font-semibold text-text" : "text-text"}`}>
        <MoneyText minor={minor} />
      </span>
    </div>
  );
}
