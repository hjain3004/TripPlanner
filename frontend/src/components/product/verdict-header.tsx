"use client";

import type { ReactNode } from "react";
import type { BudgetTotals } from "@/lib/api";
import { nightsBetween } from "@/lib/plan/dates";
import { PageCover } from "./city-cover";
import { CountUp } from "./count-up";
import { useReducedMotionSafe } from "@/lib/motion/use-reduced-motion-safe";

interface VerdictHeaderProps {
  totals: BudgetTotals;
  /** The money the whole plan is counted in. */
  currency: string;
  destination: string;
  days: number;
  startDate?: string | null;
  endDate?: string | null;
  confidence?: number;
  /** The cost before discounts is above the budget the traveler gave. */
  overBudget?: boolean;
  /** When and for how many, under the title. */
  intro?: ReactNode;
  /** The city's name when the page knows it; otherwise the code is shown. */
  destinationName?: string;
  /** What the visitor can do with the plan, under its figures. */
  children?: ReactNode;
}

/** Formats trip duration from dates as nights, falling back to day count when dates are missing. */
export function planLengthLabel(days: number, startDate?: string | null, endDate?: string | null): string | null {
  const nights = startDate && endDate ? nightsBetween(startDate, endDate) : null;
  if (nights !== null && nights >= 0) {
    if (nights === 0) return "same-day";
    return `${nights}-night`;
  }
  return days > 0 ? `${days}-day` : null;
}

function confidenceLabel(score?: number): string {
  if (score == null) return "Unknown";
  if (score >= 0.8) return "High";
  if (score >= 0.5) return "Medium";
  return "Low";
}

export function VerdictHeader({ totals, currency, destination, days, startDate, endDate, confidence, overBudget, intro, destinationName, children }: VerdictHeaderProps) {
  const length = planLengthLabel(days, startDate, endDate);
  const name = destinationName ?? destination;
  return (
    <PageCover
      tall
      place={destination}
      title={<>Your {length ? `${length} ` : ""}{name} plan</>}
      intro={intro}
    >
      <VerdictFigures totals={totals} currency={currency} confidence={confidence} overBudget={overBudget} />
      {children}
    </PageCover>
  );
}

/** What the plan costs, set large on a cover. A place without prices says so instead of showing zeros. */
export function VerdictFigures({ totals, currency, confidence, overBudget }: Pick<VerdictHeaderProps, "totals" | "currency" | "confidence" | "overBudget">) {
  useReducedMotionSafe();
  if (totals.gross_minor === 0) return <p className="mt-6 text-[17px] font-semibold">No prices for this trip yet</p>;
  return (
    <>
      <dl data-motion="verdict" className="mt-8 flex flex-wrap items-end gap-x-12 gap-y-5">
        <div className="flex flex-col-reverse">
          <dt className="mt-1 text-[15px] text-on-deep-muted">Effective cost</dt>
          <dd className="text-[40px] font-bold leading-none tracking-[-0.035em] tabular-nums sm:text-[52px]"><CountUp valueMinor={totals.effective_cost_minor} currency={currency} /></dd>
        </div>
        <div className="flex flex-col-reverse">
          <dt className="mt-1 text-[15px] text-on-deep-muted">Gross cost</dt>
          <dd className="text-[24px] font-semibold leading-none tracking-[-0.02em] tabular-nums"><CountUp valueMinor={totals.gross_minor} currency={currency} /></dd>
        </div>
        <div className="flex flex-col-reverse">
          <dt className="mt-1 text-[15px] text-on-deep-muted">Savings</dt>
          <dd className="text-[24px] font-semibold leading-none tracking-[-0.02em] text-accent-3 tabular-nums"><CountUp valueMinor={totals.gross_minor - totals.effective_cost_minor} currency={currency} /></dd>
        </div>
        {confidence != null && (
          <div className="flex flex-col-reverse">
            <dt className="mt-1 text-[15px] text-on-deep-muted">Confidence</dt>
            <dd className="text-[24px] font-semibold leading-none tracking-[-0.02em]">{confidenceLabel(confidence)}</dd>
          </div>
        )}
      </dl>
      {overBudget && (
        <p data-testid="over-budget" className="mt-6 w-fit rounded-lg bg-surface px-4 py-2.5 text-[15px] font-semibold text-warning-text">
          The estimated cost before discounts is above the budget you stated.
        </p>
      )}
    </>
  );
}
