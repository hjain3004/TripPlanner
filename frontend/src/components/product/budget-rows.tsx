import type { BudgetTotals } from "@/lib/api";
import { MoneyText } from "@/components/product/money-text";

/** The costs behind the total, each as the server worked it out. */
export function BudgetRows({ totals, currency }: { totals: BudgetTotals; currency: string }) {
  return (
    <div className="mt-2 divide-y divide-border">
      <Row label="Gross cost" minor={totals.gross_minor} currency={currency} />
      <Row label="Discounts" minor={totals.discounts_minor} currency={currency} />
      <Row label="Rewards value" minor={totals.rewards_value_minor} currency={currency} />
      <Row label="Forex fees" minor={totals.forex_fees_minor} currency={currency} />
      {totals.surcharges_minor ? <Row label="Booking fees" minor={totals.surcharges_minor} currency={currency} /> : null}
      <Row label="Effective cost" minor={totals.effective_cost_minor} currency={currency} bold />
      <Row label="Cash outlay now" minor={totals.cash_outlay_now_minor} currency={currency} />
      <Row label="Deferred value" minor={totals.deferred_value_minor} currency={currency} />
    </div>
  );
}

function Row({ label, minor, currency, bold }: { label: string; minor: number; currency: string; bold?: boolean }) {
  return (
    <div className="flex items-baseline justify-between gap-4 py-3 text-[16px]">
      <span className={bold ? "font-semibold text-text" : "text-text-muted"}>{label}</span>
      <MoneyText minor={minor} currency={currency} className={bold ? "font-bold text-text" : "text-text"} />
    </div>
  );
}
