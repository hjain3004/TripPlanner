import type { ReactNode } from "react";
import { progressLabel } from "./conversational-types";

interface QuestionProgressProps {
  current: number;
  total: number;
  context?: ReactNode;
}
export function QuestionProgress({ current, total, context }: QuestionProgressProps) {
  const percent = Math.round((Math.min(Math.max(current, 0), Math.max(total, 1)) / Math.max(total, 1)) * 100);

  return (
    <div className="space-y-2" data-testid="question-progress">
      <div className="flex items-baseline justify-between gap-4 text-[14px] tabular-nums text-text-muted">
        <span>
          <span className="font-semibold text-text">{progressLabel(current, total)}</span> questions
        </span>
        {context ? <span className="text-right">{context}</span> : null}
      </div>
      <div
        className="h-1 overflow-hidden rounded-full bg-accent-1"
        role="progressbar"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
        aria-label={`Interview progress: ${progressLabel(current, total)} questions`}
      >
        <div
          className="h-full rounded-full bg-primary transition-[width] dur-base motion-reduce:transition-none"
          style={{ width: `${percent}%` }}
        />
      </div>
    </div>
  );
}
