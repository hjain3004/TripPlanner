import { TrustChip } from "@/components/product/trust-chip";

const PRICE_WARNING = /^(Today's limit on live price searches is reached|This sample hotel price covers one room only|Infant fares and hotel capacity are not confirmed|The flight is priced in economy|No live (\w+ )?(flight|hotel) price was found|No (flight|hotel) price we have can be used|We have no real daily costs for)/;

export const isPriceWarning = (note: string) => PRICE_WARNING.test(note);

/** Warnings that the total may be too low for this trip, shown with the first total on the page. */
export function PriceWarnings({ assumptions }: { assumptions: string[] }) {
  const notes = [...new Set(assumptions.filter(isPriceWarning))];
  if (notes.length === 0) return null;
  return (
    <ul className="max-w-[75ch] space-y-3 text-[16px] leading-relaxed text-text">
      {notes.map((note) => (
        <li key={note} className="flex items-start gap-2.5">
          <TrustChip variant="warning" label="Check" />
          <span>{note}</span>
        </li>
      ))}
    </ul>
  );
}
