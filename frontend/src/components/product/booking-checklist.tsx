"use client";

import { useState } from "react";
import { CheckIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ProgressRing } from "@/components/ui/progress-ring";
import { plainStep, SiteLink, sitesIn } from "./step-text";

export interface SavedTicks {
  /** The ticked steps, by place. Undefined until they are loaded. */
  done: number[] | undefined;
  onToggle: (step: number) => void;
  problem?: string;
  onRetry?: () => void;
}

interface BookingChecklistProps {
  steps: string[];
  /** Ticks kept with a saved trip. Without it they last only while the page is open. */
  saved?: SavedTicks;
}

/** The ticks after one step is ticked or unticked. */
export function toggled(done: readonly number[], step: number): number[] {
  return done.includes(step) ? done.filter((kept) => kept !== step) : [...done, step].sort((a, b) => a - b);
}

export function BookingChecklist({ steps, saved }: BookingChecklistProps) {
  const [here, setHere] = useState<number[]>([]);
  const checked = new Set(saved ? saved.done : here);
  const waiting = saved !== undefined && saved.done === undefined;

  const progress = steps.length > 0 ? (checked.size / steps.length) * 100 : 0;

  const toggle = (i: number) => {
    if (saved) saved.onToggle(i);
    else setHere((done) => toggled(done, i));
  };

  return (
    <div>
      <div className="flex items-center gap-4">
        <div className="relative size-12" data-motion="checklist-progress">
          <ProgressRing progress={progress} />
          <span className="absolute inset-0 flex items-center justify-center text-[13px] font-semibold tabular-nums text-text">
            {Math.round(progress)}%
          </span>
        </div>
        <h2 className="text-h2 font-semibold tracking-[-0.02em] text-text">Booking checklist</h2>
      </div>
      {steps.length === 0 ? (
        <p className="mt-4 text-[15px] text-text-muted">No checklist items for this booking.</p>
      ) : (
        <>
          <p className="mt-3 text-[15px] text-text-muted">{saved ? "Your ticks are kept with this version of the trip." : "Ticks here are not kept. Save the trip and tick them there to keep them."}</p>
          {saved?.problem ? (
            <div role="alert" className="mt-3 flex flex-wrap items-center gap-3 text-[15px] font-medium text-danger">
              {saved.problem}
              {saved.onRetry ? <Button variant="outline" onClick={saved.onRetry}>Retry</Button> : null}
            </div>
          ) : null}
          <ul className="mt-5 divide-y divide-border border-y border-border">
            {steps.map((step, i) => (
              <li key={i}>
                <button
                  type="button"
                  disabled={waiting}
                  onClick={() => toggle(i)}
                  className="flex min-h-14 w-full cursor-pointer items-center gap-4 py-3 text-left transition-colors hover:bg-accent-2 disabled:cursor-default disabled:hover:bg-transparent"
                  aria-label={`${checked.has(i) ? "Uncheck" : "Check"}: ${plainStep(step)}`}
                >
                  <span aria-hidden="true" className={`flex size-6 shrink-0 items-center justify-center rounded-md border transition-colors ${checked.has(i) ? "border-primary bg-primary text-text-on-primary" : "border-text-faint bg-surface"}`}>
                    {checked.has(i) ? <CheckIcon className="size-4 stroke-3" /> : null}
                  </span>
                  <span className={`text-[16px] ${checked.has(i) ? "text-text-muted line-through" : "text-text"}`}>{plainStep(step)}</span>
                </button>
                {sitesIn(step).map((address) => <p key={address} className="-mt-2 pb-2 pl-10 text-[15px] [&>a]:inline-flex [&>a]:min-h-11 [&>a]:items-center"><SiteLink address={address}>{`Open ${plainStep(address)}`}</SiteLink></p>)}
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}
