"use client";

import { useRef, useState } from "react";
import Link from "next/link";
import { useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import type { FinalReport, PlanJobStatus } from "@/lib/api";
import { planCurrency } from "@/lib/plan/money";
import { AppFrame } from "@/components/product/app-frame";
import { PlanBody } from "@/components/product/plan/plan-body";
import { PlanChat } from "@/components/product/plan/plan-chat";
import { PriceChoices } from "@/components/product/plan/stay-choice";
import { SaveTrip } from "@/components/product/plan/save-trip";
import { VerdictHeader } from "@/components/product/verdict-header";
import { TrustChip } from "@/components/product/trust-chip";
import { signInHref } from "@/lib/auth/safe-next";
import { editPlan, editProblem, refreshPlanWords, type EditProblem, type PlanEdit } from "@/lib/plan/edit-plan";
import { formatDay } from "@/lib/plan/dates";
import { placeName } from "@/lib/plan/places";
import { usePlanOptions } from "@/lib/plan/use-plan-options";
import { planJobKey, type PlanSource } from "@/lib/plan/use-plan-job";
import { useSavePlan } from "@/lib/trips/use-save-plan";
import { allPlaces } from "@/lib/trips/trip-text";

export function ResultsView({ report: initialReport, source, onReload, onRetry }: {
  report: FinalReport;
  source: PlanSource;
  /** Reads the plan again as the server has it now. */
  onReload: () => Promise<FinalReport | null>;
  onRetry: () => void;
}) {
  const queryClient = useQueryClient();
  const [report, setReport] = useState(initialReport);
  const [isRecomputing, setIsRecomputing] = useState(false);
  const [isRefreshingProse, setIsRefreshingProse] = useState(false);
  const [recomputeError, setRecomputeError] = useState<EditProblem | null>(null);
  const [lastFailedEdit, setLastFailedEdit] = useState<PlanEdit | null>(null);
  const [proseError, setProseError] = useState<EditProblem | null>(null);
  // One change at a time: each is made on the plan the one before it returned.
  const busy = useRef(false);

  const destination = report.trip_spec?.destination_city ?? "destination";
  const { data: options } = usePlanOptions([destination, report.trip_spec?.origin_city]);
  const cityName = placeName(allPlaces(options), destination) || destination;
  const numDays = report.itinerary?.days?.length ?? 0;

  const show = (next: FinalReport) => {
    setReport(next);
    // Coming back to this address must show the plan as changed, not as first made.
    queryClient.setQueryData<PlanJobStatus>(planJobKey(source), (job) => job && { ...job, report: next });
  };
  const savePlan = useSavePlan({ sessionId: source.kind === "session" ? source.id : null, report, onServerPlan: show });

  const handleEdit = async (edit: PlanEdit) => {
    if (busy.current || savePlan.pending) return;
    busy.current = true;
    setIsRecomputing(true);
    setRecomputeError(null);
    setLastFailedEdit(null);
    try {
      show(await editPlan(source, report, edit));
    } catch (error) {
      setLastFailedEdit(edit);
      setRecomputeError(editProblem(error));
    } finally {
      busy.current = false;
      setIsRecomputing(false);
    }
  };

  const handleRefreshProse = async () => {
    if (busy.current || savePlan.pending) return;
    busy.current = true;
    setIsRefreshingProse(true);
    setProseError(null);
    try {
      show(await refreshPlanWords(source, report));
    } catch (error) {
      setProseError(editProblem(error));
    } finally {
      busy.current = false;
      setIsRefreshingProse(false);
    }
  };

  const loadLatest = async () => {
    const latest = await onReload();
    if (!latest) return;
    show(latest);
    setRecomputeError(null);
    setProseError(null);
  };

  const trip = report.trip_spec;
  const travelers = trip?.travelers;
  const gaps = report.region_capability?.known_gaps ?? [];
  const catalog = report.region_capability?.catalog_status;
  const notices = report.freshness?.prose === "stale" || proseError || recomputeError || report.region_capability ? (
          <div className="-mt-6 space-y-4">
            {report.freshness?.prose === "stale" && (
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1" data-testid="stale-prose-marker">
                <TrustChip variant="needs-verification" label="Written before your last edit" />
                {/* Once another price is chosen the server can no longer rewrite the words, so it is not offered. */}
                {report.flight_selection || report.hotel_selection ? null : <button
                  type="button"
                  onClick={handleRefreshProse}
                  disabled={isRefreshingProse || isRecomputing}
                  className="min-h-11 cursor-pointer text-[15px] font-semibold text-primary underline-offset-4 hover:underline disabled:opacity-50"
                >
                  {isRefreshingProse ? "Refreshing explanation..." : "Refresh explanation"}
                </button>}
              </div>
            )}
            {proseError ? <ChangeProblem problem={proseError} source={source} onAgain={handleRefreshProse} onReload={loadLatest} /> : null}
            {recomputeError && lastFailedEdit ? <ChangeProblem problem={recomputeError} source={source} onAgain={() => handleEdit(lastFailedEdit)} onReload={loadLatest} /> : null}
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
        cover={<VerdictHeader totals={report.budget_totals} currency={planCurrency(report)} destination={destination} destinationName={cityName} days={numDays} startDate={trip?.start_date} endDate={trip?.end_date} confidence={report.confidence} overBudget={report.over_budget} intro={trip ? <p className="tabular-nums">{formatDay(trip.start_date)} to {formatDay(trip.end_date, true)}, {travelers === 1 ? "1 traveler" : `${travelers} travelers`}</p> : undefined}>
          <SaveTrip source={source} plan={savePlan} automaticName={`${placeName(allPlaces(options), report.trip_spec?.origin_city ?? "")} to ${cityName}`} busy={isRecomputing || isRefreshingProse} />
        </VerdictHeader>}
      >
        {source.kind === "session" ? <PlanChat sessionId={source.id} report={report} busy={isRecomputing || isRefreshingProse || savePlan.pending} onPlan={show} onReload={loadLatest} /> : null}
        <PlanBody report={report} onEdit={handleEdit} isRecomputing={isRecomputing || savePlan.pending} notices={notices}
          priceChoices={source.kind === "session" ? <PriceChoices sessionId={source.id} report={report} disabled={isRecomputing || isRefreshingProse || savePlan.pending} onPlan={show} onReload={loadLatest} /> : null} />
        <Button variant="outline" size="lg" onClick={onRetry}>Plan another trip</Button>
      </AppFrame>
    </div>
  );
}

/** A change that was not made, with whatever gets the visitor past it. */
function ChangeProblem({ problem, source, onAgain, onReload }: {
  problem: EditProblem; source: PlanSource; onAgain: () => Promise<void>; onReload: () => Promise<void>;
}) {
  return (
    <div className="rounded-lg border border-danger/40 bg-surface px-4 py-3 text-[15px] text-danger flex flex-wrap items-center justify-between gap-3" role="alert">
      <span>{problem.message}</span>
      {problem.way === "sign-in" ? <Link href={signInHref(`/plan?${source.kind}=${source.id}`)} className="inline-flex min-h-11 items-center font-semibold text-primary underline underline-offset-4">Sign in</Link> : null}
      {problem.way === "reload-plan" ? <Button variant="outline" onClick={() => void onReload()}>Load the latest plan</Button> : null}
      {problem.way === "again" ? <button type="button" onClick={() => void onAgain()} className="min-h-10 rounded-md bg-danger px-4 text-[14px] font-semibold text-text-on-primary transition-opacity hover:opacity-90 cursor-pointer">Retry</button> : null}
    </div>
  );
}
