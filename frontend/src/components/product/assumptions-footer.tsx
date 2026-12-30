import { Fold } from "@/components/ui/fold";
import { formatDay } from "@/lib/plan/dates";
import { isPriceWarning } from "./plan/price-warnings";
import { TrustChip } from "./trust-chip";

interface AssumptionsFooterProps {
  assumptions: string[];
  disclaimers?: string[];
  footer?: string;
}

const UNKNOWN_HOURS = /^Hours for (.+) on (\d{4}-\d{2}-\d{2}) are unknown\./;

export function AssumptionsFooter({ assumptions, disclaimers, footer }: AssumptionsFooterProps) {
  // One line per place would bury the other notes, so those go together in a list of their own.
  const hours = (disclaimers ?? []).flatMap((note) => { const [, place, day] = UNKNOWN_HOURS.exec(note) ?? []; return place && day ? [{ place, day }] : []; });
  const notes = (disclaimers ?? []).filter((note) => !UNKNOWN_HOURS.test(note));
  // Warnings that change the total are shown at the top of the plan, not in this closed list.
  const quiet = assumptions.filter((note) => !isPriceWarning(note));
  return (
    <div className="space-y-6 border-t border-border pt-8 text-[14px] leading-relaxed text-text-muted">
      <div className="space-y-6">
        {notes.length > 0 && (
          <div>
            <h3 className="text-[15px] font-semibold text-text">Important notes</h3>
            <ul className="mt-3 grid gap-x-12 gap-y-3 md:grid-cols-2">
              {notes.map((d, i) => (
                <li key={i} className="flex items-start gap-2.5">
                  <TrustChip variant="needs-verification" label="Note" />
                  <span>{d}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
        {hours.length > 0 && (
          <Fold summary="Opening hours to check before you go" className="border-b">
            <ul className="list-disc space-y-1 pl-5">{hours.map(({ place, day }) => <li key={`${place} ${day}`}>{place}, {formatDay(day)}</li>)}</ul>
          </Fold>
        )}
        {quiet.length > 0 && (
          <Fold summary="What this plan assumes" className="border-b">
            <ul className="list-disc space-y-1 pl-5">{quiet.map((a, i) => <li key={i}>{a}</li>)}</ul>
          </Fold>
        )}
      </div>
      {footer && <p>{footer}</p>}
    </div>
  );
}
