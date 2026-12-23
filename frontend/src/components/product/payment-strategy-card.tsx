"use client";

import type { ReactNode } from "react";
import type { LineAssignment } from "@/lib/api";
import { cardLabel } from "@/lib/plan/card-names";
import { CardChip } from "./card-face";
import { MoneyText } from "./money-text";
import { WhyThis } from "./why-this";
import { TrustChip } from "./trust-chip";

interface PaymentStrategyCardProps {
  assignment: LineAssignment;
}

export function PaymentStrategyCard({ assignment }: PaymentStrategyCardProps) {
  const runnerUp = assignment.runner_up;

  const amount = "font-medium text-text";
  return (
    <article className="overflow-hidden rounded-lg border border-border bg-surface">
      <div className="flex items-start gap-4 p-5">
        <CardChip cardId={assignment.card_id} className="mt-0.5 h-10 w-[63px]" />
        <div className="min-w-0 flex-1">
          <h3 className="text-[17px] font-semibold leading-snug text-text">{cardLabel(assignment.card_id)}</h3>
          <p className="mt-0.5 text-[15px] text-text-muted">{assignment.line.label}, {assignment.channel.replaceAll("_", " ")}</p>
        </div>
        <MoneyText minor={assignment.line.amount_minor} className="text-[17px] font-semibold text-text" />
      </div>
      <dl className="space-y-2 px-5 pb-5 text-[15px]">
        {assignment.points_earned > 0 && (
          <Line label="Points earned"><span className="font-medium text-text tabular-nums">{assignment.points_earned.toLocaleString()}</span></Line>
        )}
        {assignment.points_value_minor > 0 && (
          <Line label="Points value"><MoneyText minor={assignment.points_value_minor} className={amount} /></Line>
        )}
        {assignment.forex_fee_minor > 0 && (
          <Line label="Forex fee"><MoneyText minor={assignment.forex_fee_minor} className={amount} /></Line>
        )}
        <Line label="Benefit"><MoneyText minor={assignment.benefit_minor} className="text-[17px] font-bold text-savings-text" /></Line>
      </dl>
      {(assignment.offers_applied?.length || assignment.provenance_flags?.length) ? (
        <div className="flex flex-wrap gap-2 px-5 pb-5">
          {assignment.offers_applied?.map((offer, i) => (
            <TrustChip key={`offer-${i}`} variant="verified" label={`${offer.offer_id}: -₹${(offer.discount_minor / 100).toFixed(0)}`} />
          ))}
          {assignment.provenance_flags?.map((flag, i) => <TrustChip key={`flag-${i}`} variant="needs-verification" label={flag} />)}
        </div>
      ) : null}
      <div className="px-5">
        {runnerUp && (
          <WhyThis summary={`Why not ${cardLabel(runnerUp.card_id)}?`}>
            <p>{runnerUp.summary}</p>
            <p className="mt-2 flex justify-between gap-4"><span>Delta</span><MoneyText minor={runnerUp.delta_minor} className={amount} /></p>
          </WhyThis>
        )}
        {assignment.explanation && assignment.explanation.length > 0 && (
          <WhyThis summary="How we got here">
            <ul className="space-y-1.5">{assignment.explanation.map((e, i) => <li key={i}>{e}</li>)}</ul>
          </WhyThis>
        )}
      </div>
    </article>
  );
}

function Line({ label, children }: { label: string; children: ReactNode }) {
  return <div className="flex items-baseline justify-between gap-4"><dt className="text-text-muted">{label}</dt><dd>{children}</dd></div>;
}
