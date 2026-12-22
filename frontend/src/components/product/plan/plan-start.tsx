"use client";

import Link from "next/link";
import type { RefObject } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowRightIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { listSessionsPlanningSessionsGet, type SessionSummaryOut } from "@/lib/api";
import { apiClient } from "@/lib/api/client-config";
import { unwrap } from "@/lib/api/failure";
import { formatDay } from "@/lib/plan/dates";
import { placeName } from "@/lib/plan/places";
import { usePlanOptions } from "@/lib/plan/use-plan-options";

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
  const { data: options } = usePlanOptions();
  const sessions = useQuery({
    queryKey: ["workspace", "sessions"],
    queryFn: async () => unwrap(await listSessionsPlanningSessionsGet({ client: apiClient })),
  });
  if (sessions.isPending) return <div role="status" aria-label="Looking for trips you started"><Skeleton className="h-20 w-full" /></div>;
  if (sessions.isError) {
    return (
      <div role="alert" className="border-2 border-warning bg-accent-2 px-5 py-4 text-[15px]">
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
      <h2 id="started-heading" className="text-[20px] font-semibold text-text">Pick up where you left off</h2>
      <ul className="mt-3 border-2 border-border bg-surface">
        {started.map((session) => {
          const link = LINKS[session.status];
          if (!link) return null;
          const trip = session.destination ? `${placeName(places, session.origin)} to ${placeName(places, session.destination)}` : "Trip without a destination yet";
          return (
            <li key={session.id} className="border-b border-border last:border-b-0">
              <Link href={`${link.plan ? "/plan" : "/plan/conversation"}?session=${encodeURIComponent(session.id)}`} className="flex min-h-16 flex-wrap items-center justify-between gap-x-6 gap-y-1 px-5 py-3 hover:bg-accent-2">
                <span>
                  <span className="block text-[16px] font-semibold text-text">{trip}</span>
                  <span className="block text-[14px] text-text-muted">{session.start_date && session.end_date ? `${formatDay(session.start_date)} to ${formatDay(session.end_date, true)}. ` : ""}{link.note}</span>
                </span>
                <span className="inline-flex items-center gap-1.5 text-[14px] font-semibold text-primary">{link.action}<ArrowRightIcon aria-hidden="true" className="size-4" /></span>
              </Link>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/** Where a signed-in visitor begins. Only plans made from the questions can be edited and saved. */
export function PlanStart({ headingRef }: { headingRef: RefObject<HTMLHeadingElement | null> }) {
  return (
    <div className="space-y-10" data-testid="plan-start">
      <div>
        <h1 ref={headingRef} tabIndex={-1} className="font-display display-hero text-h1 outline-none">Plan a trip</h1>
        <p className="mt-2 max-w-[56ch] text-[16px] text-text">Answer a few questions and get a day-by-day plan, what it costs, and which of your cards to use.</p>
      </div>
      <section className="border-2 border-border bg-surface px-6 py-7 shadow-2">
        <h2 className="text-[20px] font-semibold text-text">Answer a few questions</h2>
        <p className="mt-2 max-w-[56ch] text-[15px] text-text-muted">About 5 minutes. Uses the cards in your wallet, saves your answers as you go, and lets you change and save the plan afterwards.</p>
        <Button asChild className="mt-5 min-h-12 px-6 text-[15px]"><Link href="/plan/conversation">Start planning</Link></Button>
      </section>
      <StartedTrips />
      <p className="text-[15px] text-text-muted">
        In a hurry? <Link href="/plan?quick=1" className="inline-flex min-h-11 items-center font-semibold text-primary underline underline-offset-4">Use the quick form</Link>. Those plans can&rsquo;t be saved.
      </p>
    </div>
  );
}
