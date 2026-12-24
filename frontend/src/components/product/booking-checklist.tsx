"use client";

import { useState } from "react";
import { CheckIcon } from "lucide-react";
import { ProgressRing } from "@/components/ui/progress-ring";

interface BookingChecklistProps {
  steps: string[];
}

export function BookingChecklist({ steps }: BookingChecklistProps) {
  const [checked, setChecked] = useState<Set<number>>(new Set());

  const progress = steps.length > 0 ? (checked.size / steps.length) * 100 : 0;

  const toggle = (i: number) => {
    setChecked((prev) => {
      const next = new Set(prev);
      if (next.has(i)) next.delete(i);
      else next.add(i);
      return next;
    });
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
        <ul className="mt-5 divide-y divide-border border-y border-border">
          {steps.map((step, i) => (
            <li key={i}>
              <button
                type="button"
                onClick={() => toggle(i)}
                className="flex min-h-14 w-full cursor-pointer items-center gap-4 py-3 text-left transition-colors hover:bg-accent-2"
                aria-label={`${checked.has(i) ? "Uncheck" : "Check"}: ${step}`}
              >
                <span aria-hidden="true" className={`flex size-6 shrink-0 items-center justify-center rounded-md border transition-colors ${checked.has(i) ? "border-primary bg-primary text-text-on-primary" : "border-text-faint bg-surface"}`}>
                  {checked.has(i) ? <CheckIcon className="size-4 stroke-3" /> : null}
                </span>
                <span className={`text-[16px] ${checked.has(i) ? "text-text-muted line-through" : "text-text"}`}>{step}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
