"use client";

import Link from "next/link";
import type { RefObject } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowRightIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Destinations } from "@/components/product/plan/destinations";
import { TripBar } from "@/components/product/plan/trip-bar";
import { DescribeTrip } from "@/components/product/plan/describe-trip";
import { AppFrame } from "@/components/product/app-frame";
import { CoverImage, PageCover } from "@/components/product/city-cover";
import { coverFor } from "@/lib/scenes/scenes";
import { listSessionsPlanningSessionsGet, type SessionSummaryOut } from "@/lib/api";
import { apiClient } from "@/lib/api/client-config";
import { unwrap } from "@/lib/api/failure";
import { formatDay } from "@/lib/plan/dates";
import { placeName } from "@/lib/plan/places";
import { usePlanOptions } from "@/lib/plan/use-plan-options";
import { carryPicture } from "@/lib/motion/carry-picture";
import type { WizardData } from "@/lib/wizard/types";

const LINKS: Record<SessionSummaryOut["status"], { note: string; action: string; plan: boolean } | null> = {
  interviewing: { note: "Questions not finished", action: "Continue", plan: false },
  awaiting_assistant: { note: "Questions not finished", action: "Continue", plan: false },
  reviewing: { note: "Ready for you to check", action: "Review", plan: false },
  confirmed: { note: "Being planned", action: "See progress", plan: true },
  planning: { note: "Planned or being planned", action: "Open", plan: true },
  complete: { note: "Plan ready", action: "Open", plan: true },
  failed: { note: "Planning stopped", action: "Fix and try again", plan: false },
  abandoned: null,
};

function StartedTrips() {
  const sessions = useQuery({
    queryKey: ["workspace", "sessions"],
    queryFn: async () => unwrap(await listSessionsPlanningSessionsGet({ client: apiClient })),
  });
  const { data: options } = usePlanOptions(sessions.data?.flatMap((session) => [session.origin, session.destination]));
  if (sessions.isPending) return <div role="status" aria-label="Looking for trips you started"><Skeleton className="h-20 w-full" /></div>;
  if (sessions.isError) {
    return (
      <div role="alert" className="rounded-lg border border-warning/50 bg-warning/10 px-5 py-4 text-[15px]">
        <p>We couldn&rsquo;t check for trips you already started.</p>
        <Button variant="outline" className="mt-3 min-h-11" onClick={() => void sessions.refetch()}>Try again</Button>
      </div>
    );
  }
  const started = sessions.data.filter((session) => LINKS[session.status] && !session.saved_trip_id).slice(0, 5);
  if (started.length === 0) return null;
  const places = [...(options?.destinations ?? []), ...(options?.origins ?? [])];
  return (
    <section aria-labelledby="started-heading">
      <h2 id="started-heading" className="text-h2 font-semibold tracking-[-0.02em] text-text">Pick up where you left off</h2>
      <ul className="mt-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {started.map((session) => {
          const link = LINKS[session.status];
          if (!link) return null;
          const trip = session.destination ? `${placeName(places, session.origin)} to ${placeName(places, session.destination)}` : "Trip without a destination yet";
          return (
            <li key={session.id} className="rise-in">
              <Link onClick={carryPicture} transitionTypes={["carry"]} href={`${link.plan ? "/plan" : "/plan/conversation"}?session=${encodeURIComponent(session.id)}`} className="cover group flex h-full items-stretch overflow-hidden rounded-xl border border-border bg-surface transition-[border-color,box-shadow] hover:border-primary hover:shadow-2">
                <span className="cover relative w-32 shrink-0 overflow-hidden bg-deep"><CoverImage view={coverFor(session.destination)} sizes="256px" className="cover-zoom" /></span>
                <span className="flex min-w-0 flex-1 flex-col px-4 py-4">
                  <span className="block text-[16px] font-semibold leading-snug text-text">{trip}</span>
                  <span className="mt-1 block text-[14px] text-text-muted">{session.start_date && session.end_date ? `${formatDay(session.start_date)} to ${formatDay(session.end_date, true)}. ` : ""}{link.note}</span>
                  <span className="mt-auto inline-flex items-center gap-1.5 pt-3 text-[14px] font-semibold text-primary">{link.action}<ArrowRightIcon aria-hidden="true" className="size-4 transition-transform group-hover:translate-x-0.5" /></span>
                </span>
              </Link>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/** Where a signed-in visitor begins. Both ways in lead to a plan that can be changed and saved. */
export function PlanStart({ headingRef, wizard, onChange, onDone }: {
  headingRef: RefObject<HTMLHeadingElement | null>;
  wizard: WizardData;
  onChange: (next: WizardData) => void;
  onDone: () => void;
}) {
  return (
    <div data-testid="plan-start">
      <AppFrame
        className="space-y-14"
        cover={
          <PageCover tall place={wizard.destination || "SIN"} headingRef={headingRef} title="Plan a trip" intro="Get a day-by-day plan, what it costs, and which of your cards to use.">
            <div className="mt-8"><TripBar wizard={wizard} onChange={onChange} onDone={onDone} /></div>
            <div className="mt-6 max-w-[62ch]"><DescribeTrip tone="cover" /></div>
            <p className="mt-4 text-[16px] text-on-deep">
              Not sure yet? <Link href="/plan/conversation" className="inline-flex min-h-11 items-center font-semibold underline decoration-on-deep/60 underline-offset-4 transition-colors hover:decoration-on-deep">Answer a few questions instead</Link>. It takes about 5 minutes and keeps your answers as you go.
            </p>
          </PageCover>
        }
      >
        <StartedTrips />
        <Destinations />
      </AppFrame>
    </div>
  );
}
