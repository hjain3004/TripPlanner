import { TrustChip } from "./trust-chip";

interface AssumptionsFooterProps {
  assumptions: string[];
  disclaimers?: string[];
  minVerifiedDate?: string;
  footer?: string;
}

export function AssumptionsFooter({ assumptions, disclaimers, minVerifiedDate, footer }: AssumptionsFooterProps) {
  return (
    <div className="space-y-6 border-t border-border pt-8 text-[14px] leading-relaxed text-text-muted">
      <div className="grid gap-x-12 gap-y-6 md:grid-cols-2">
        {assumptions.length > 0 && (
          <div>
            <h3 className="text-[15px] font-semibold text-text">Assumptions</h3>
            <ul className="mt-2 list-disc space-y-1 pl-5">{assumptions.map((a, i) => <li key={i}>{a}</li>)}</ul>
          </div>
        )}
        {disclaimers && disclaimers.length > 0 && (
          <div>
            <h3 className="text-[15px] font-semibold text-text">Important notes</h3>
            <ul className="mt-2 space-y-2">
              {disclaimers.map((d, i) => (
                <li key={i} className="flex items-start gap-2.5">
                  <TrustChip variant="needs-verification" label="Note" />
                  <span>{d}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
      {minVerifiedDate && <p>Data last verified: {minVerifiedDate}</p>}
      {footer && <p>{footer}</p>}
    </div>
  );
}
