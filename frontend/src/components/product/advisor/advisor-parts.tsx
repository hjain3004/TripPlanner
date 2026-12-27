import Link from "next/link";
import type { ReactNode } from "react";
import { TrustChip } from "@/components/product/trust-chip";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { failureFrom } from "@/lib/api/failure";
import { signInHref } from "@/lib/auth/safe-next";

export const LABEL = "mb-1.5 block text-[15px] font-semibold text-text";
export const count = (value: number) => value.toLocaleString("en-IN");

/** One panel for anything that stops an answer, with the way out of it. */
export function AdvisorProblem({ error, onRetry }: { error: unknown; onRetry: () => void }) {
  const { status, code, message } = failureFrom(error);
  if (status === 401) {
    return (
      <Notice alert>
        <p>Sign in to use the card advisor. Your saved cards will be filled in for you.</p>
        <Button asChild className="mt-4"><Link href={signInHref("/advisor")}>Sign in</Link></Button>
      </Notice>
    );
  }
  const text = status === 429
    ? "That was a lot of questions in a short time. Wait a few minutes, then try again."
    : code === "network" ? message : "We couldn’t work this out just now. Nothing was changed.";
  return (
    <Notice alert>
      <p>{text}</p>
      <Button variant="outline" className="mt-4" onClick={onRetry}>Try again</Button>
    </Notice>
  );
}

export function Notice({ children, alert = false }: { children: ReactNode; alert?: boolean }) {
  return alert
    ? <div role="alert" className="rounded-lg border border-warning/50 bg-warning/10 px-5 py-4 text-[16px] leading-[1.55] text-text">{children}</div>
    : <div className="rounded-lg bg-accent-2 px-5 py-4 text-[16px] leading-[1.55] text-text">{children}</div>;
}

export function Working({ label }: { label: string }) {
  return (
    <div role="status" aria-label={label} className="space-y-3">
      <Skeleton className="h-7 w-2/3 max-w-[360px]" />
      <Skeleton className="h-20 w-full" />
      <Skeleton className="h-20 w-full" />
    </div>
  );
}

/** Shown under every result whose rates or values nobody has checked against the source. */
export function Unverified({ children }: { children: ReactNode }) {
  return (
    <p className="flex flex-wrap items-center gap-x-3 gap-y-2 text-[14px] leading-[1.55] text-text-muted">
      <TrustChip variant="needs-verification" label="Not verified" />
      <span className="min-w-0 flex-1 basis-[260px]">{children}</span>
    </p>
  );
}
