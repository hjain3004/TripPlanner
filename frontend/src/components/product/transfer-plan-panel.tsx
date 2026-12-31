"use client";

import type { ReactNode } from "react";
import type { TransferAdvice } from "@/lib/api";
import { programName } from "@/lib/advisor/names";
import { formatMoney } from "@/lib/plan/money";
import { MoneyText } from "./money-text";
import { StepBeam } from "./points-route";
import { StepText } from "./step-text";
import { TrustChip } from "./trust-chip";
import { WhyThis } from "./why-this";

interface TransferPlanPanelProps {
  advice: TransferAdvice;
  /** The money the plan is counted in. */
  currency: string;
}

export function TransferPlanPanel({ advice, currency }: TransferPlanPanelProps) {
  const kind = advice.recommendation.kind;

  const fellShort = (title: string) => advice.infeasible.length > 0 && (
    <div>
      <h3 className="text-[16px] font-semibold text-text">{title}</h3>
      <ul className="mt-2 list-disc space-y-1.5 pl-5 text-[15px] text-text-muted">
        {advice.infeasible.map((inf, i) => <li key={i}>{inf.note}</li>)}
      </ul>
    </div>
  );

  if (kind === "NO_DATA") {
    return (
      <div className="max-w-[70ch] space-y-5 text-[16px]">
        <p className="text-text">{advice.recommendation.reason}</p>
        {fellShort("What fell short")}
        <p className="text-[15px] text-text-muted">Share your points balances to unlock transfer options.</p>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <p className="flex flex-wrap items-center gap-x-3 gap-y-2 text-[16px]">
        <strong className="rounded-md bg-accent-3 px-2.5 py-1 text-[15px] font-bold text-text">{WORDS[kind] ?? kind}</strong>
        <span className="text-text">{advice.recommendation.reason}</span>
      </p>

      {/* Someone told to pay cash must not also be shown how to move points: a transfer cannot be undone. */}
      {kind === "PAY_CASH" ? advice.plans.length > 0 && (
        <WhyThis summary="See the points option we compared">
          <ul className="space-y-3">
            {advice.plans.map((plan) => (
              <li key={plan.id}>
                {plan.points_consumed.toLocaleString()} {programName(plan.source_currency)} points for {plan.award.origin} to {plan.award.destination}, {plan.award.cabin}, booked with {programName(plan.award.program_id)}.
                {plan.value_per_point_micro > 0 && <> Each point would be worth {formatMoney(Math.trunc(plan.value_per_point_micro / 10_000), currency)}{beforeTaxes(plan)}.</>}
              </li>
            ))}
          </ul>
        </WhyThis>
      ) : advice.plans.map((plan) => (
        <article key={plan.id} className="rounded-lg border border-border bg-surface px-5 pt-5 sm:px-6">
          <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
            <h3 className="text-[18px] font-semibold text-text">{programName(plan.source_currency)}</h3>
            <span className="text-[18px] font-semibold text-text tabular-nums">{plan.points_consumed.toLocaleString()} pts</span>
          </div>
          {plan.award && (
            <p className="mt-1 text-[15px] text-text-muted">
              {plan.award.origin} to {plan.award.destination}, {plan.award.cabin}, {plan.award.operating_airline_hint}
            </p>
          )}
          {plan.award?.provenance?.needs_verification && (
            <div className="mt-3"><TrustChip variant="warning" label="Verify award availability before transferring" /></div>
          )}
          <div className="grid gap-x-12 gap-y-6 py-6 md:grid-cols-2">
            {plan.steps.length > 0 && (
              <div>
                <h4 className="text-[15px] font-semibold text-text">Transfer path</h4>
                <ol className="mt-3 space-y-3">
                  {plan.steps.map((step, i) => (
                    <li key={i} className="text-[15px]">
                      <span className="flex items-center gap-3 font-medium text-text">
                        <span className="break-words">{programName(step.from_id)}</span>
                        <span className="sr-only">to</span>
                        <StepBeam />
                        <span className="break-words">{programName(step.to_id)}</span>
                      </span>
                      <span className="mt-1 block text-text-muted tabular-nums">{step.amount_source.toLocaleString()} pts · {step.transfer_time_hours_typical}h</span>
                    </li>
                  ))}
                </ol>
              </div>
            )}
            <dl className="space-y-2 text-[15px]">
              {plan.value_per_point_micro > 0 && (
                <Line label={`Value per point${beforeTaxes(plan)}`}><span className="font-medium text-text tabular-nums">{formatMoney(Math.trunc(plan.value_per_point_micro / 10_000), currency)}</span></Line>
              )}
              {plan.savings_vs_cash_minor > 0 && (
                <Line label={`Savings vs cash${beforeTaxes(plan)}`}><MoneyText minor={plan.savings_vs_cash_minor} currency={currency} className="font-bold text-savings-text" /></Line>
              )}
              {plan.effective_redemption_cost_minor > 0 && (
                <Line label={`Effective cost${beforeTaxes(plan)}`}><MoneyText minor={plan.effective_redemption_cost_minor} currency={currency} className="font-medium text-text" /></Line>
              )}
              {plan.total_fees_minor > 0 && (
                <Line label="Fees"><MoneyText minor={plan.total_fees_minor} currency={currency} className="font-medium text-text" /></Line>
              )}
              {plan.award?.fees_known === false && (
                <Line label="Taxes and fees"><span className="font-medium text-text">Not in the airline&apos;s price list</span></Line>
              )}
              {plan.leftover_miles > 0 && (
                <Line label="Leftover miles"><span className="font-medium text-text tabular-nums">{plan.leftover_miles.toLocaleString()}</span></Line>
              )}
            </dl>
          </div>
          {plan.checklist_steps && plan.checklist_steps.length > 0 && (
            <div className="border-t border-border py-5">
              <h4 className="text-[15px] font-semibold text-warning-text">Before you transfer</h4>
              <ol className="mt-2 list-decimal space-y-1.5 pl-5 text-[15px] text-text">
                {plan.checklist_steps.map((step, i) => <li key={i}><StepText step={step} /></li>)}
              </ol>
            </div>
          )}
          <WhyThis summary="How this recommendation was calculated">
            <div className="space-y-1.5">
              {plan.explanation && plan.explanation.length > 0
                ? plan.explanation.map((e, i) => <p key={i}>{e}</p>)
                : <p>No detailed breakdown available.</p>}
            </div>
          </WhyThis>
        </article>
      ))}

      {fellShort("Options you don’t have enough for")}
    </div>
  );
}

/** Airline price lists leave taxes out, so those figures are only a best case. */
function beforeTaxes(plan: TransferAdvice["plans"][number]): string {
  return plan.award?.fees_known === false ? ", before taxes" : "";
}

/** Plain words for the server's recommendation; anything new is shown as sent. */
const WORDS: Record<string, string> = { REDEEM: "Use points", PAY_CASH: "Pay cash", CHECK_TAXES: "Check taxes first" };

function Line({ label, children }: { label: string; children: ReactNode }) {
  return <div className="flex items-baseline justify-between gap-4"><dt className="text-text-muted">{label}</dt><dd>{children}</dd></div>;
}
