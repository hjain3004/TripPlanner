import type { ReactNode } from "react";
import { CoverImage } from "@/components/product/city-cover";
import { cn } from "@/lib/utils";

/**
 * A card drawn in our own colours, never the bank's artwork or logo. The tint is picked from the
 * product's id, so one card looks the same in the wallet, the form and a plan.
 */
const TINTS = ["bg-deep", "bg-primary", "bg-accent-4", "bg-savings-text", "bg-deep-raised", "bg-primary-hover"] as const;
const VIEWS = ["hkg", "sfo", "lon", "nyc", "tyo", "bom"] as const;

function pick(cardId: string): number {
  let sum = 0;
  for (const letter of cardId) sum = (sum * 31 + letter.charCodeAt(0)) >>> 0;
  return sum % TINTS.length;
}

/** The small one, beside a card's name. */
export function CardChip({ cardId, className }: { cardId: string; className?: string }) {
  return (
    <span aria-hidden="true" className={cn("relative inline-block h-7 w-11 shrink-0 overflow-hidden rounded-[5px]", TINTS[pick(cardId)], className)}>
      <span className="absolute left-1.5 top-2 h-2 w-2.5 rounded-[2px] bg-accent-3" />
      <span className="absolute bottom-1.5 left-1.5 h-0.5 w-6 rounded-full bg-on-deep/50" />
    </span>
  );
}

/** The large one. `children` is what the card says; the streets behind it are decoration. */
export function CardFace({ cardId, children, className }: { cardId: string; children: ReactNode; className?: string }) {
  const index = pick(cardId);
  return (
    <div className={cn("on-deep relative isolate flex aspect-[1.586] w-full flex-col justify-between overflow-hidden rounded-[16px] p-5 text-on-deep shadow-2", TINTS[index], className)}>
      <CoverImage view={VIEWS[index] ?? "hkg"} sizes="400px" className="-z-10 opacity-45 mix-blend-luminosity" />
      {children}
    </div>
  );
}
