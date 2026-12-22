"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { signInHref } from "@/lib/auth/safe-next";
import { useSession } from "@/lib/auth/use-session";

/** Shows `children` only to a signed-in visitor; otherwise says why and how to continue. */
export function RequireSession({ next, reason, children }: { next: string; reason: string; children: ReactNode }) {
  const { status, retry } = useSession();
  if (status === "signed-in") return <>{children}</>;
  if (status === "loading") {
    return (
      <div role="status" aria-label="Checking your account" className="flex flex-col gap-3">
        <Skeleton className="h-6 w-48" />
        <Skeleton className="h-24 w-full" />
      </div>
    );
  }
  if (status === "unavailable") {
    return (
      <div role="alert" className="border-2 border-warning bg-accent-2 px-5 py-4 text-text">
        <p>We couldn&rsquo;t check your account. The server may be restarting.</p>
        <Button className="mt-4 min-h-11" variant="outline" onClick={retry}>Try again</Button>
      </div>
    );
  }
  return (
    <section data-testid="signed-out" className="border-2 border-border bg-surface px-6 py-8">
      <h2 className="text-[20px] font-semibold text-text">Sign in to continue</h2>
      <p className="mt-2 max-w-[52ch] text-[15px] text-text-muted">{reason}</p>
      <div className="mt-6 flex flex-wrap gap-4">
        <Button asChild className="min-h-11 px-5"><Link href={signInHref(next)}>Sign in</Link></Button>
        <Button asChild variant="outline" className="min-h-11 px-5">
          <Link href={`${signInHref(next)}&mode=register`}>Create an account</Link>
        </Button>
      </div>
    </section>
  );
}
