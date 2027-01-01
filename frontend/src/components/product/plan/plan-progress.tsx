"use client";

import { useEffect, useState, type RefObject } from "react";
import { CheckIcon } from "lucide-react";
import { QuipRotator } from "@/components/product/quip-rotator";
import type { PlanJobStatus } from "@/lib/api";
import { useQuips } from "@/lib/quips/useQuips";
import { cn } from "@/lib/utils";

const STAGES = [
  ["intake", "Reading your trip details"],
  ["itinerary", "Arranging your days"],
  ["costing", "Adding up the costs"],
  ["optimizing", "Choosing how to pay"],
  ["transfer", "Checking your points"],
  ["critic", "Checking the plan"],
  ["explaining", "Writing it up"],
] as const;

const SLOW_AFTER_MS = 60_000;

/** The stages the server reports, in order. Nothing here is timed or guessed. */
/** Many trips being planned at once: say where this one is in line. */
export function waitingLine(position: number | null): string {
  if (position === null || position < 1) return "Waiting to start";
  if (position === 1) return "Many trips are being planned right now. Yours starts next.";
  return `Many trips are being planned right now. Yours is number ${position} in line.`;
}

export function PollingView({ jobStatus, headingRef, destination, planId }: {
  jobStatus: PlanJobStatus | null;
  headingRef: RefObject<HTMLHeadingElement | null>;
  destination: string;
  planId: string;
}) {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const timer = window.setTimeout(() => setSlow(true), SLOW_AFTER_MS);
    return () => window.clearTimeout(timer);
  }, []);
  const stage = jobStatus?.stage ?? null;
  const current = STAGES.findIndex(([id]) => id === stage);
  const { quips } = useQuips(destination, stage, planId);

  return (
    <section data-testid="plan-progress">
      <h1 ref={headingRef} tabIndex={-1} className="font-display display-hero text-h1 leading-[1.08] outline-none">Making your plan</h1>
      <p role="status" className="mt-3 text-[17px] text-text">{current >= 0 ? STAGES[current]?.[1] : waitingLine(jobStatus?.queue_position ?? null)}</p>
      <ol className="mt-9">
        {STAGES.map(([id, label], index) => {
          const state = index < current ? "done" : index === current ? "now" : "next";
          return (
            <li key={id} aria-current={state === "now" ? "step" : undefined} className="relative flex min-h-[52px] items-start gap-4 text-[16px] last:min-h-0">
              {index < STAGES.length - 1 ? (
                <span aria-hidden="true" className="absolute bottom-0 left-[13px] top-7 w-0.5 bg-accent-1">
                  <span className={cn("block size-full origin-top bg-accent-3 transition-transform dur-base", state === "done" ? "scale-y-100" : "scale-y-0")} />
                </span>
              ) : null}
              <span aria-hidden="true" className={cn(
                "relative flex size-7 shrink-0 items-center justify-center rounded-full text-[13px] font-bold tabular-nums transition-colors",
                state === "next" ? "bg-accent-2 text-text-muted" : state === "done" ? "bg-accent-3 text-text" : "bg-primary text-text-on-primary",
              )}>
                {state === "now" ? <span className="absolute inset-0 animate-ping rounded-full bg-primary/40 motion-reduce:animate-none" /> : null}
                {state === "done" ? <CheckIcon className="size-4 stroke-3" /> : <span className="relative">{index + 1}</span>}
              </span>
              <span className={cn("pt-0.5", state === "now" ? "font-semibold text-text" : state === "done" ? "text-text" : "text-text-muted")}>{label}</span>
              {state === "done" ? <span className="sr-only">, done</span> : null}
            </li>
          );
        })}
      </ol>
      <div className="mt-8"><QuipRotator quips={quips} intervalMs={6000} /></div>
      <p className="mt-6 max-w-[60ch] text-[15px] text-text-muted">
        {slow ? "This is taking longer than usual. We are still working on it. " : ""}
        You can reload or come back to this page&rsquo;s address and your plan will still be here.
      </p>
    </section>
  );
}
