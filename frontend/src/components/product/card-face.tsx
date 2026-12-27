import type { ReactNode } from "react";
import { CoverImage } from "@/components/product/city-cover";
import type { SceneName } from "@/lib/scenes/scenes";
import { cn } from "@/lib/utils";

/**
 * A card drawn with one of our own photographs, never the bank's artwork or logo. The picture is picked from the
 * product's id, so one card looks the same in the wallet, the form and a plan.
 */
const TINTS = ["bg-deep", "bg-primary", "bg-accent-4", "bg-savings-text", "bg-deep-raised", "bg-primary-hover"] as const;
const VIEWS = ["marina", "fuji", "bridge", "supertrees", "manhattan", "sunrise"] as const satisfies readonly SceneName[];

function pick(cardId: string): number {
  let sum = 0;
  for (const letter of cardId) sum = (sum * 21 + letter.charCodeAt(0)) >>> 0;
  return sum % TINTS.length;
}

/** The small one, beside a card's name. */
export function CardChip({ cardId, large = false, className }: { cardId: string; large?: boolean; className?: string }) {
  const index = pick(cardId);
  return (
    <span aria-hidden="true" className={cn("cover relative isolate block shrink-0 overflow-hidden", large ? "h-16 w-[101px] rounded-md" : "h-7 w-11 rounded-[5px]", TINTS[index], className)}>
      <CoverImage view={VIEWS[index]!} sizes={large ? "200px" : "90px"} className="-z-10" />
      {large ? <span className="absolute left-2.5 top-3 h-3.5 w-4.5 rounded-[2px] bg-accent-3" /> : null}
    </span>
  );
}

/** The large one: a place under the card's words. `children` is what the card says. */
export function CardFace({ cardId, children, className }: { cardId: string; children: ReactNode; className?: string }) {
  const index = pick(cardId);
  return (
    <div className={cn("cover on-deep relative isolate flex aspect-[1.586] w-full flex-col justify-between overflow-hidden rounded-[16px] p-5 text-on-deep shadow-2", TINTS[index], className)}>
      <CoverImage view={VIEWS[index]!} sizes="440px" className="-z-20" />
      <span aria-hidden="true" className="card-shade absolute inset-0 -z-10" />
      {children}
    </div>
  );
}
