"use client";

import Link from "next/link";
import { useState } from "react";
import { CheckIcon } from "lucide-react";
import { count, LABEL, Notice } from "@/components/product/advisor/advisor-parts";
import { CardFace } from "@/components/product/card-face";
import { CometCard } from "@/components/ui/comet-card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { sourceName } from "@/lib/advisor/names";
import type { AdvisorWallet } from "@/lib/advisor/use-advisor";
import { usePlanOptions } from "@/lib/plan/use-plan-options";
import { signInHref } from "@/lib/auth/safe-next";
import { cn } from "@/lib/utils";

const GRID = "grid gap-x-5 gap-y-8 sm:grid-cols-2 lg:grid-cols-4";
const LINK = "inline-flex min-h-11 items-center font-semibold text-primary underline underline-offset-4";

/** The cards every answer on the page is about: the saved ones, or a few picked here. */
export function YourCards({ wallet }: { wallet: AdvisorWallet }) {
  const options = usePlanOptions();
  const { saved, signedIn, held } = wallet;
  return (
    <section id="your-cards" aria-labelledby="your-cards-heading" className="scroll-mt-6">
      <div className="flex flex-wrap items-end justify-between gap-x-8 gap-y-2">
        <div>
          <h2 id="your-cards-heading" tabIndex={-1} className="text-h2 font-semibold tracking-[-0.02em] text-text outline-none">{saved || wallet.state !== "ready" ? "Your cards" : "Pick your cards"}</h2>
          {wallet.state === "ready" ? (
            <p className="mt-1.5 max-w-[60ch] text-[16px] leading-[1.6] text-text-muted">
              {saved ? "From your wallet. Points you change here are used on this page only."
                : signedIn ? "Your wallet is empty, so choose the cards you hold. They are used on this page only."
                : "Choose the cards you hold and type your points. Nothing is saved."}
            </p>
          ) : null}
        </div>
        {wallet.state === "ready" ? (
          <p className="text-[15px]">
            {signedIn ? <Link href="/wallet" className={LINK}>{saved ? "Change your wallet" : "Save cards in your wallet"}</Link>
              : <Link href={signInHref("/advisor")} className={LINK}>Sign in to use your saved cards</Link>}
          </p>
        ) : null}
      </div>

      <div className="mt-6">
        {wallet.state === "error" ? (
          <Notice alert>
            <p>We couldn&rsquo;t load your wallet, so answers would leave your cards out.</p>
            <Button variant="outline" className="mt-4" onClick={wallet.retry}>Try again</Button>
          </Notice>
        ) : wallet.state === "loading" || options.isPending ? (
          <div role="status" aria-label="Loading your cards" className={GRID}>
            <Skeleton className="aspect-[1.586] w-full" /><Skeleton className="aspect-[1.586] w-full" />
          </div>
        ) : saved ? (
          <ul data-testid="saved-cards" className={GRID}>
            {held.cards.map((id) => (
              <li key={id}>
                <CometCard><CardFace cardId={id}><CardWords name={sourceName(id, options.data)} points={held.points[id]} /></CardFace></CometCard>
                <PointsField id={id} name={sourceName(id, options.data)} points={held.points[id]} onCommit={(value) => wallet.setPoints(id, value)} />
              </li>
            ))}
          </ul>
        ) : options.isError ? (
          <Notice alert>
            <p>We couldn&rsquo;t load the list of cards.</p>
            <Button variant="outline" className="mt-4" onClick={() => void options.refetch()}>Try again</Button>
          </Notice>
        ) : (
          <ul data-testid="card-choices" className={GRID}>
            {options.data.cards.map(({ card_id: id }) => {
              const name = sourceName(id, options.data);
              const chosen = held.cards.includes(id);
              return (
                <li key={id}>
                  <label className="relative block cursor-pointer rounded-[16px] focus-within:outline-3 focus-within:outline-offset-3 focus-within:outline-primary">
                    <CometCard>
                    <input type="checkbox" className="absolute inset-0 z-10 size-full cursor-pointer opacity-0" checked={chosen} onChange={() => wallet.toggle(id)} aria-label={name} />
                    <CardFace cardId={id} className={cn("transition-shadow max-sm:aspect-auto max-sm:min-h-[112px]", chosen ? "ring-3 ring-primary ring-offset-3 ring-offset-bg" : "shadow-1")}>
                      <span className="flex items-start justify-between gap-3">
                        <span className="text-[18px] font-semibold leading-tight tracking-[-0.01em]">{name}</span>
                        <span aria-hidden="true" className={cn("grid size-7 shrink-0 place-items-center rounded-full border-2", chosen ? "border-on-deep bg-surface text-primary" : "border-on-deep")}>
                          {chosen ? <CheckIcon className="size-4" strokeWidth={3} /> : null}
                        </span>
                      </span>
                      <span className="text-[15px]">{chosen ? "Added" : "Add this card"}</span>
                    </CardFace>
                    </CometCard>
                  </label>
                  {chosen ? <PointsField id={id} name={name} points={held.points[id]} onCommit={(value) => wallet.setPoints(id, value)} /> : null}
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </section>
  );
}

function CardWords({ name, points }: { name: string; points: number | undefined }) {
  return (
    <>
      <h3 className="text-[18px] font-semibold leading-tight tracking-[-0.01em]">{name}</h3>
      <p className="text-[15px]">{points ? <><span className="text-[22px] font-semibold tabular-nums">{count(points)}</span> points</> : "No points added"}</p>
    </>
  );
}

/** Takes effect when the visitor leaves the box or presses Enter, so typing does not ask the server at every key. */
function PointsField({ id, name, points, onCommit }: { id: string; name: string; points: number | undefined; onCommit: (points: number) => void }) {
  const [text, setText] = useState<string | null>(null);
  const commit = () => {
    if (text === null) return;
    onCommit(Number(text.replace(/\D/g, "").slice(0, 9)));
    setText(null);
  };
  return (
    <div className="mt-4">
      <label htmlFor={`advisor-points-${id}`} className={LABEL}>{name} points</label>
      <Input
        id={`advisor-points-${id}`}
        inputMode="numeric"
        autoComplete="off"
        placeholder="For example 40,000"
        className="tabular-nums"
        value={text ?? (points ? count(points) : "")}
        onChange={(event) => setText(event.target.value)}
        onBlur={commit}
        onKeyDown={(event) => { if (event.key === "Enter") commit(); }}
      />
    </div>
  );
}
