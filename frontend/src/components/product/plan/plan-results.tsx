"use client";

import { useRef, useState } from "react";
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
import { PlanBody } from "@/components/product/plan/plan-body";
import { VerdictHeader } from "@/components/product/verdict-header";
import { TrustChip } from "@/components/product/trust-chip";
import { placeName } from "@/lib/plan/places";
import { usePlanOptions } from "@/lib/plan/use-plan-options";
import { allPlaces } from "@/lib/trips/trip-text";

export function ResultsView({ report: initialReport, onRetry, jobId }: {
  report: NonNullable<PlanJobStatus["report"]>;
  onRetry: () => void;
  jobId?: string;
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

  const destination = report.trip_spec?.destination_city ?? "destination";
  const { data: options } = usePlanOptions();
  const cityName = placeName(allPlaces(options), destination) || destination;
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
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          job_id: jobId,
          trip_spec: report.trip_spec,
          itinerary: report.itinerary,
          edit,
          previous_freshness: report.freshness,
        }),
      });
      if (currentSeq !== requestSeqRef.current) return;
      if (!resp.ok) {
        const failure = await resp.json().catch(() => null);
        throw new Error(failure?.detail?.message ?? (typeof failure?.detail === "string" ? failure.detail : "That change could not be made. Your prices have not changed."));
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
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          job_id: jobId,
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
        const failure = await resp.json().catch(() => null);
        throw new Error(failure?.detail?.message ?? "The explanation could not be refreshed. Your prices have not changed.");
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

  const gaps = report.region_capability?.known_gaps ?? [];
  const catalog = report.region_capability?.catalog_status;
  const notices = report.freshness?.prose === "stale" || proseError || recomputeError || report.region_capability ? (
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
        ) : null;

  return (
    <div data-testid="results-view">
      <AppFrame
        className="space-y-16 pt-0 sm:pt-0"
        cover={<VerdictHeader totals={report.budget_totals} destination={destination} destinationName={cityName} days={numDays} confidence={report.confidence} summary={report.summary} />}
      >
        <PlanBody report={report} onEdit={handleEdit} isRecomputing={isRecomputing} notices={notices} />
        <Button variant="outline" size="lg" onClick={onRetry}>Plan another trip</Button>
      </AppFrame>
    </div>
  );
}
