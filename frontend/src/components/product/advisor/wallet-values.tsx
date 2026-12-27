import { CardChip } from "@/components/product/card-face";
import { Unverified } from "@/components/product/advisor/advisor-parts";
import { expiryMonths, type PartnerValue, type WalletCheck } from "@/lib/advisor/answers";
import { programName, sourceName } from "@/lib/advisor/names";
import type { PlanOptionsOut } from "@/lib/api";
import { cn } from "@/lib/utils";

/** The server's verdict on each partner, best news first. A loss is always named as one. */
const VERDICTS = [
  { kind: "VALUE_GAIN", label: "Worth more", tone: "text-savings-text" },
  { kind: "NEAR_PARITY", label: "About the same", tone: "text-text" },
  { kind: "VALUE_DESTROYING", label: "Worth less", tone: "text-danger" },
] as const;

/** A point's value arrives in millionths of a rupee. */
function perPoint(micro: number): string {
  return new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(micro / 1_000_000);
}

export function WalletValues({ check, cards, options, unverified }: { check: WalletCheck; cards: string[]; options?: PlanOptionsOut; unverified: boolean }) {
  const valued = cards.filter((id) => check.evaluations.some((item) => item.card_id === id));
  const without = cards.filter((id) => !valued.includes(id));
  return (
    <div data-testid="wallet-values" className="space-y-8">
      {valued.length > 0 ? (
        <div className={cn("grid gap-x-10 gap-y-10", valued.length > 1 && "lg:grid-cols-2")}>
          {valued.map((id) => <CardValues key={id} id={id} name={sourceName(id, options)} partners={check.evaluations.filter((item) => item.card_id === id)} />)}
        </div>
      ) : null}
      {without.length > 0 ? (
        <p className="text-[16px] leading-[1.6] text-text-muted">
          {without.map((id) => sourceName(id, options)).join(" and ")}: we have no airline or hotel partners on file, so there is nothing to compare.
        </p>
      ) : null}
      {check.hold_flexible_points_recommended && valued.length > 0 ? (
        <p className="rounded-lg bg-accent-2 px-5 py-4 text-[16px] leading-[1.55] text-text">
          <strong className="font-semibold">Don&rsquo;t move points yet.</strong>{" "}First find a seat or room you can book with them. Moving points can&rsquo;t be undone.
        </p>
      ) : null}
      {unverified && valued.length > 0 ? <Unverified>These values are our estimates. Check the rate in your card account before you move points.</Unverified> : null}
    </div>
  );
}

function CardValues({ id, name, partners }: { id: string; name: string; partners: PartnerValue[] }) {
  const base = partners[0];
  return (
    <section aria-label={name}>
      <div className="flex items-center gap-3.5 border-b border-border pb-4">
        <CardChip cardId={id} />
        <div>
          <h3 className="text-[20px] font-semibold leading-tight tracking-[-0.02em] text-text">{name}</h3>
          {base ? <p className="mt-0.5 text-[15px] text-text-muted">A point is worth about <span className="tabular-nums">{perPoint(base.card_hurdle_micro)}</span> if you keep it with the bank</p> : null}
        </div>
      </div>
      {VERDICTS.map(({ kind, label, tone }) => {
        const rows = partners.filter((item) => item.classification === kind).sort((a, b) => b.effective_value_micro_per_source_pt - a.effective_value_micro_per_source_pt);
        if (rows.length === 0) return null;
        return (
          <div key={kind} className="mt-5">
            <h4 className={cn("text-[15px] font-semibold", tone)}>{label}</h4>
            <ul className="divide-y divide-border">
              {rows.map((row) => {
                const months = expiryMonths(row.hard_expiry_warning);
                const via = row.path_program_ids.slice(1, -1);
                return (
                  <li key={row.path_program_ids.join()} className="flex items-baseline justify-between gap-5 py-3">
                    <div className="min-w-0">
                      <p className="text-[16px] font-medium text-text">{programName(row.target_program_id)}</p>
                      {via.length > 0 ? <p className="text-[14px] text-text-muted">Move through {via.map(programName).join(", then ")}</p> : null}
                      {months ? <p className="text-[14px] text-text-muted">Miles expire after {months} months</p> : null}
                    </div>
                    <p className="shrink-0 text-right"><span className={cn("text-[18px] font-semibold tabular-nums", tone)}>{perPoint(row.effective_value_micro_per_source_pt)}</span> <span className="block text-[14px] text-text-muted">per point</span></p>
                  </li>
                );
              })}
            </ul>
          </div>
        );
      })}
    </section>
  );
}

