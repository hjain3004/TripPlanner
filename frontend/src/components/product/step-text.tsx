const CHECK = /^VERIFY \(blocking\):\s*/;
const ADDRESS = /https:\/\/[^\s<>"']+[^\s<>"'.,;:)]/g;

const siteOf = (address: string) => {
  try { return new URL(address).hostname.replace(/^www\./, ""); } catch { return address; }
};

/** The server marks the check that must come first in capitals. The words after it stay as they are. */
export const plainStep = (step: string) => step.replace(CHECK, "Check this first: ").replace(ADDRESS, siteOf);

/** The web addresses named in a step, each once. */
export const sitesIn = (step: string) => [...new Set(step.match(ADDRESS) ?? [])];

export function SiteLink({ address, children }: { address: string; children?: string }) {
  return <a href={address} target="_blank" rel="noreferrer" className="font-medium text-primary underline underline-offset-4">{children ?? siteOf(address)}</a>;
}

/** One step of a plan: the first check stands out, and a long address becomes a short link. */
export function StepText({ step }: { step: string }) {
  const first = CHECK.test(step);
  const text = step.replace(CHECK, "");
  const sites = text.match(ADDRESS) ?? [];
  return (
    <>
      {first ? <><strong className="font-semibold text-warning-text">Check this first:</strong>{" "}</> : null}
      {text.split(ADDRESS).map((part, i) => <span key={i}>{part}{sites[i] ? <SiteLink address={sites[i]} /> : null}</span>)}
    </>
  );
}
