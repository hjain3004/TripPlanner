"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { failureFrom } from "@/lib/api/failure";
import { signInHref } from "@/lib/auth/safe-next";

/** One panel for anything that stops a trips screen from loading, with the way out of it. */
export function TripsProblem({ error, what, next, onRetry }: {
  error: unknown;
  /** What could not be loaded, as a sentence start: "Your saved trips". */
  what: string;
  next: string;
  onRetry: () => void;
}) {
  const { status, message } = failureFrom(error);
  if (status === 401) {
    return (
      <Notice>
        <p>Your sign-in has expired. Sign in again to carry on.</p>
        <Button asChild className="mt-4 min-h-11 px-5"><Link href={signInHref(next)}>Sign in</Link></Button>
      </Notice>
    );
  }
  return (
    <Notice>
      <p>{what} could not be loaded. {message}</p>
      <Button variant="outline" className="mt-4 min-h-11 px-5" onClick={onRetry}>Try again</Button>
    </Notice>
  );
}

export function Notice({ children, testId }: { children: ReactNode; testId?: string }) {
  return <div role="alert" data-testid={testId} className="rounded-lg border border-warning/50 bg-warning/10 px-5 py-4 text-[15px] text-text">{children}</div>;
}
