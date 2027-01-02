"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { AppFrame } from "@/components/product/app-frame";
import { RequireSession } from "@/components/product/auth/require-session";
import { PageCover } from "@/components/product/city-cover";
import { DeleteTripDialog } from "@/components/product/trips/delete-trip-dialog";
import { SavedPlan } from "@/components/product/trips/saved-plan";
import { TripUpdatePanel } from "@/components/product/trips/trip-update";
import { Notice, TripsProblem } from "@/components/product/trips/trips-problem";
import { VerdictFigures } from "@/components/product/verdict-header";
import { VersionHistory } from "@/components/product/trips/version-history";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import type { FinalReport, TripDetailOut, TripSummaryOut } from "@/lib/api";
import { planCurrency } from "@/lib/plan/money";
import { failureFrom } from "@/lib/api/failure";
import { useSession } from "@/lib/auth/use-session";
import { formatDay } from "@/lib/plan/dates";
import { usePlanOptions } from "@/lib/plan/use-plan-options";
import { readablePlan } from "@/lib/trips/readable-plan";
import { ageInWords, allPlaces, savedDay, tripName } from "@/lib/trips/trip-text";
import { useTripUpdate } from "@/lib/trips/use-trip-update";
import { tripKeys, useTrip, useTripVersion } from "@/lib/trips/use-trips";

const Loading = ({ label }: { label: string }) => (
  <div role="status" aria-label={label} className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_minmax(340px,44%)] lg:gap-10">
    <Skeleton className="h-96 w-full" />
    <Skeleton className="h-96 w-full" />
  </div>
);

export function TripScreen({ tripId }: { tripId: string }) {
  const { status } = useSession();
  if (status === "signed-in") return <SignedInTrip tripId={tripId} />;
  return (
    <AppFrame cover={<PageCover plain="lake" title="Your saved trip" />}>
      <RequireSession next={`/trips/${encodeURIComponent(tripId)}`} reason="Saved trips can only be opened by the account that saved them.">{null}</RequireSession>
    </AppFrame>
  );
}

/** One page from the first moment: its picture and name stay in place while the trip is filled in under them. */
function SignedInTrip({ tripId }: { tripId: string }) {
  const trip = useTrip(tripId);
  const queryClient = useQueryClient();
  // Opened from the list, the trip is known already, so its own picture and name are there from the start.
  const [listed] = useState(() => queryClient.getQueryData<TripSummaryOut[]>(tripKeys.list)?.find((item) => item.id === tripId));
  const missing = trip.isError && failureFrom(trip.error).status === 404;
  const known = trip.isError ? undefined : trip.data ?? listed;
  const { data: options, isPending: namesPending } = usePlanOptions([known?.origin_city, known?.destination_city]);
  const loading = trip.isPending || namesPending;
  return (
    <AppFrame
      className="space-y-12"
      cover={
        <PageCover
          tall={!trip.isError}
          still={listed !== undefined}
          plain="lake"
          place={known?.destination_city}
          title={missing ? <>This trip isn&rsquo;t here</> : known && !namesPending ? tripName(known, allPlaces(options)) : "Your saved trip"}
          intro={missing ? "It may have been deleted, or it belongs to a different account."
            : known ? <p className="tabular-nums">{formatDay(known.start_date)} to {formatDay(known.end_date, true)}</p> : undefined}
        >
          {trip.data && !loading ? <TripFigures trip={trip.data} /> : null}
        </PageCover>
      }
    >
      {missing ? <div data-testid="trip-missing"><Button asChild size="lg"><Link href="/trips">See your trips</Link></Button></div>
        : trip.isError ? <TripsProblem error={trip.error} what="This trip" next={`/trips/${encodeURIComponent(tripId)}`} onRetry={() => void trip.refetch()} />
          : loading ? <Loading label="Loading your trip" />
            : <OpenTrip trip={trip.data} onReload={() => void trip.refetch()} />}
    </AppFrame>
  );
}

/** The version the address asks for, or the latest. */
function useShownVersion(trip: TripDetailOut) {
  const asked = useSearchParams().get("version");
  const shown = asked === null ? trip.latest_revision : Number(asked);
  const summary = trip.revisions.find((item) => item.revision === shown);
  return { asked, shown, summary, version: useTripVersion(trip.id, summary ? shown : null) };
}

function TripFigures({ trip }: { trip: TripDetailOut }) {
  const { version } = useShownVersion(trip);
  if (!version.data || !readablePlan(version.data.report)) return null;
  const saved = version.data.report as unknown as FinalReport;
  return <VerdictFigures totals={saved.budget_totals} currency={planCurrency(saved)} confidence={saved.confidence} overBudget={saved.over_budget} />;
}

function OpenTrip({ trip, onReload }: { trip: TripDetailOut; onReload: () => void }) {
  const router = useRouter();
  const params = useSearchParams();
  const { data: options } = usePlanOptions([trip.origin_city, trip.destination_city]);
  const name = tripName(trip, allPlaces(options));
  const home = `/trips/${encodeURIComponent(trip.id)}`;

  const { asked, shown, summary, version } = useShownVersion(trip);

  const { update, start, dismiss } = useTripUpdate({
    tripId: trip.id,
    jobId: params.get("update"),
    onStarted: (jobId) => router.replace(`${home}?${new URLSearchParams({ ...(asked ? { version: asked } : {}), update: jobId })}`, { scroll: false }),
    onFinished: () => router.replace(home, { scroll: false }),
  });
  useEffect(() => { document.title = `${name} · Cardinerary`; }, [name]);

  return (
    <>
      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_minmax(340px,44%)] lg:items-start lg:gap-10">
        <div className="space-y-6">
          {summary ? (
            <p data-testid="version-age" className="max-w-[62ch] text-[17px] leading-[1.6] text-text">
              This is version {summary.revision}, saved {savedDay(summary.computed_at)} ({ageInWords(summary.computed_at, new Date())}). Prices, offers and card rules may have changed since then.
              {summary.revision !== trip.latest_revision ? (
                <> There is a newer one: <Link href={home} scroll={false} className="font-semibold text-primary underline underline-offset-4">open version {trip.latest_revision}</Link>.</>
              ) : null}
            </p>
          ) : (
            <Notice testId="version-missing">
              <p>This trip has no version by that number.</p>
              <Button asChild variant="outline" className="mt-3 min-h-11 px-5"><Link href={home}>Open the latest version</Link></Button>
            </Notice>
          )}
          <TripUpdatePanel trip={trip} shown={shown} update={update} onStart={start} onCheckAgain={() => { dismiss(); onReload(); }} />
        </div>
        <VersionHistory trip={trip} shown={shown} />
      </div>

      {!summary ? null : version.isPending ? <Loading label="Loading this version" />
        : version.isError ? <TripsProblem error={version.error} what="This version" next={home} onRetry={() => void version.refetch()} />
          : <SavedPlan tripId={trip.id} version={version.data} />}

      <div className="flex flex-wrap items-center gap-4">
        <Button asChild variant="outline"><Link href="/trips">All your trips</Link></Button>
        <DeleteTripDialog tripId={trip.id} name={name} versions={trip.revision_count} onDeleted={() => router.replace("/trips")} />
      </div>
    </>
  );
}
