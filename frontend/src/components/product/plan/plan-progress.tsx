"use client";

import { useEffect, useState, type RefObject } from "react";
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
    <section data-testid="plan-progress" className="border-2 border-border bg-surface px-6 py-8 shadow-2">
      <h1 ref={headingRef} tabIndex={-1} className="font-display display-hero text-h1 outline-none">Making your plan</h1>
      <p role="status" className="mt-2 text-[16px] text-text">{current >= 0 ? STAGES[current]?.[1] : "Waiting to start"}</p>
      <ol className="mt-7 border-t border-border">
        {STAGES.map(([id, label], index) => {
          const state = index < current ? "done" : index === current ? "now" : "next";
          return (
            <li key={id} aria-current={state === "now" ? "step" : undefined} className="flex min-h-11 items-center gap-3 border-b border-border text-[15px]">
              <span aria-hidden="true" className={cn("flex size-6 shrink-0 items-center justify-center border-2 text-[12px] font-bold", state === "next" ? "border-border text-text-muted" : "border-primary bg-primary text-text-on-primary", state === "now" ? "animate-pulse motion-reduce:animate-none" : "")}>{state === "done" ? "✓" : index + 1}</span>
              <span className={state === "now" ? "font-semibold text-text" : state === "done" ? "text-text" : "text-text-muted"}>{label}</span>
              {state === "done" ? <span className="sr-only">, done</span> : null}
            </li>
          );
        })}
      </ol>
      <div className="mt-6"><QuipRotator quips={quips} intervalMs={6000} /></div>
      <p className="mt-6 text-[14px] text-text-muted">
        {slow ? "This is taking longer than usual. We are still working on it. " : ""}
        You can reload or come back to this page&rsquo;s address and your plan will still be here.
      </p>
    </section>
  );
}
