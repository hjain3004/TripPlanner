"use client";

import type { ReactNode } from "react";
import type { LineAssignment } from "@/lib/api";
import { formatMoney } from "@/lib/plan/money";
import { cardLabel } from "@/lib/plan/card-names";
import { idWords, payWhere, unverifiedFact } from "@/lib/plan/unverified";
import { Fold } from "@/components/ui/fold";
import { CardChip } from "./card-face";
import { MoneyText } from "./money-text";
import { TrustChip } from "./trust-chip";

interface PaymentStrategyCardProps {
  assignment: LineAssignment;
  why?: string;
}

export function PaymentStrategyCard({ assignment, why }: PaymentStrategyCardProps) {
  const runnerUp = assignment.runner_up;
  const explanation = assignment.explanation ?? [];
  const hasWorking = Boolean(runnerUp) || explanation.length > 0 || assignment.points_earned > 0 || assignment.points_value_minor > 0 || assignment.forex_fee_minor > 0 || Boolean(assignment.surcharge_minor);
  const amount = "font-medium text-text";
  const { currency } = assignment.line;
  const isExtraCost = assignment.benefit_minor < 0;
  return (
    <article className="rise-in overflow-hidden rounded-xl border border-border bg-surface">
      <div className="flex items-center gap-4 px-5 pt-5">
        <CardChip large cardId={assignment.card_id} />
        <h3 className="min-w-0 flex-1 text-[17px] font-semibold leading-snug text-text">{cardLabel(assignment.card_id)}</h3>
        <MoneyText minor={assignment.line.amount_minor} currency={currency} className="text-[17px] font-semibold text-text" />
      </div>
      <p className="px-5 pb-3 pt-3 text-[15px] text-text-muted">{assignment.line.label}, {payWhere(assignment.channel)}</p>
      {why ? <p className="px-5 pb-3 text-[15px] leading-relaxed text-text">{why}</p> : null}
      <dl className="px-5 pb-4 text-[15px]">
        <Line label={isExtraCost ? "Extra cost" : "Benefit"}>
          <MoneyText
            minor={Math.abs(assignment.benefit_minor)}
            currency={currency}
            className={isExtraCost ? "text-[17px] font-bold text-text" : "text-[17px] font-bold text-savings-text"}
          />
        </Line>
      </dl>
      {(assignment.offers_applied?.length || assignment.provenance_flags?.length) ? (
        <div className="flex flex-wrap gap-2 px-5 pb-4">
          {assignment.offers_applied?.map((offer, i) => (
            <TrustChip key={`offer-${i}`} variant="verified" label={`${idWords(offer.offer_id)}: -${formatMoney(offer.discount_minor, currency)}`} />
          ))}
          {assignment.provenance_flags?.map((flag, i) => {
            const fact = unverifiedFact(flag);
            return <TrustChip key={`flag-${i}`} variant="needs-verification" title={flag} label={fact ? `${fact.kind} not checked by a person` : flag} />;
          })}
        </div>
      ) : null}
      {hasWorking && (
        <Fold summary="See the working" className="mx-5 [&>div]:space-y-4 [&>div]:text-[15px] [&>div]:leading-relaxed [&>div]:text-text-muted">
          <dl className="space-y-2">
            {assignment.points_earned > 0 && (
              <Line label="Points earned"><span className="font-medium text-text tabular-nums">{assignment.points_earned.toLocaleString()}</span></Line>
            )}
            {assignment.points_value_minor > 0 && (
              <Line label="Points value"><MoneyText minor={assignment.points_value_minor} currency={currency} className={amount} /></Line>
            )}
            {assignment.forex_fee_minor > 0 && (
              <Line label="Forex fee"><MoneyText minor={assignment.forex_fee_minor} currency={currency} className={amount} /></Line>
            )}
            {assignment.surcharge_minor ? <Line label="Booking fee"><MoneyText minor={assignment.surcharge_minor} currency={currency} className={amount} /></Line> : null}
          </dl>
          {explanation.length > 0 && <ul className="space-y-1.5">{explanation.map((line, i) => <li key={i}>{line}</li>)}</ul>}
          {runnerUp && (
            <div>
              <h4 className="font-semibold text-text">Why not {cardLabel(runnerUp.card_id)}?</h4>
              <p className="mt-1">{runnerUp.summary}</p>
              <p className="mt-2 flex justify-between gap-4"><span>Difference</span><MoneyText minor={runnerUp.delta_minor} currency={currency} className={amount} /></p>
            </div>
          )}
        </Fold>
      )}
    </article>
  );
}

function Line({ label, children }: { label: string; children: ReactNode }) {
  return <div className="flex items-baseline justify-between gap-4"><dt className="text-text-muted">{label}</dt><dd>{children}</dd></div>;
}
