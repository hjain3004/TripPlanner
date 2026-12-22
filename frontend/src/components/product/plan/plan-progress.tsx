"use client";

import type { PlanJobStatus } from "@/lib/api";
import { StageTracker } from "@/components/product/stage-tracker";
import { QuipRotator } from "@/components/product/quip-rotator";
import { useQuips } from "@/lib/quips/useQuips";

const STAGE_LABELS: Record<string, string> = {
  intake: "Understanding your trip",
  itinerary: "Building your itinerary",
  costing: "Calculating costs",
  optimizing: "Optimizing rewards",
  transfer: "Checking transfers",
  critic: "Reviewing the plan",
  explaining: "Preparing your report",
};

export function PollingView({ jobStatus, headingRef, destination, jobId }: {
  jobStatus: PlanJobStatus | null;
  headingRef: React.RefObject<HTMLHeadingElement | null>;
  destination: string;
  jobId: string;
}) {
  const stage = jobStatus?.stage ?? null;
  const stageIndex = jobStatus?.stage_index ?? null;
  const stagesTotal = jobStatus?.stages_total ?? 7;
  const indeterminate = stage === null;
  const { quips } = useQuips(destination, stage, jobId);

  return (
    <div className="min-h-screen bg-bg font-ui text-text">
      <div className="mx-auto max-w-lg px-6 py-16">
        <h1 ref={headingRef} tabIndex={-1} className="font-display display-hero text-h1 mb-8 outline-none" role="alert" aria-live="polite">
          {indeterminate ? "Working on your plan" : (stage ? STAGE_LABELS[stage] ?? stage : "Working on your plan")}
        </h1>
        <div className="mb-8">
          <StageTracker stageIndex={stageIndex} stagesTotal={stagesTotal} stage={stage} indeterminate={indeterminate} />
        </div>
        <QuipRotator quips={quips} intervalMs={6000} />
{indeterminate && (
            <div className="mt-8 flex items-center justify-center gap-1.5">
              <span className="inline-block size-1.5 rounded-full bg-primary animate-pulse" />
              {/* token-lint-disable-next-line no-hardcoded-timing no-dead-classes -- animation-delay for stagger; --dur-* tokens don't match pulse interval; arbitrary opacity values compile to direct CSS */}
              <span className="inline-block size-1.5 rounded-full bg-primary/60 animate-pulse [animation-delay:0.2s]" />
              {/* token-lint-disable-next-line no-hardcoded-timing no-dead-classes -- animation-delay for stagger; --dur-* tokens don't match pulse interval; arbitrary opacity values compile to direct CSS */}
              <span className="inline-block size-1.5 rounded-full bg-primary/30 animate-pulse [animation-delay:0.4s]" />
            </div>
          )}
      </div>
    </div>
  );
}
