"use client";

import { useEffect, useRef, useState } from "react";
import { failureFrom } from "@/lib/api/failure";
import { freshClerkToken, loadClerk } from "@/lib/auth/clerk";
import { useClerkExchange } from "@/lib/auth/use-session";

/** Clerk's own sign-in and sign-up screen; once Clerk signs the person in, this site's session starts. */
export function ClerkSignIn({ publishableKey, onSignedIn }: { publishableKey: string; onSignedIn: () => void }) {
  const mount = useRef<HTMLDivElement>(null);
  const exchange = useClerkExchange();
  const [problem, setProblem] = useState("");
  const started = useRef(false);

  useEffect(() => {
    const node = mount.current;
    if (!node) return;
    let stop: (() => void) | undefined;
    let cancelled = false;

    async function trade() {
      if (started.current) return;
      started.current = true;
      const token = await freshClerkToken();
      if (!token) {
        started.current = false;
        return;
      }
      exchange.mutate(token, {
        onSuccess: onSignedIn,
        onError: (error) => {
          started.current = false;
          const failure = failureFrom(error);
          setProblem(failure.status === 409 ? "This email already belongs to another account." : failure.message);
        },
      });
    }

    loadClerk(publishableKey)
      .then((clerk) => {
        if (cancelled || !node) return;
        if (clerk.isSignedIn) return void trade();
        clerk.mountSignIn(node, { withSignUp: true });
        stop = clerk.addListener(({ session }) => {
          if (session) void trade();
        });
      })
      .catch(() => setProblem("The sign-in service didn’t load. Check your connection and reload the page."));

    return () => {
      cancelled = true;
      stop?.();
      window.Clerk?.unmountSignIn(node);
    };
    // The key is fixed for the page; the exchange object is stable.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [publishableKey]);

  return (
    <div className="mt-9 flex flex-col gap-4">
      <div ref={mount} />
      {exchange.isPending ? <p className="text-[15px] text-text-muted">Signing you in…</p> : null}
      {problem ? <p role="alert" className="rounded-lg border border-warning/50 bg-warning/10 px-4 py-3 text-[15px] text-text">{problem}</p> : null}
    </div>
  );
}
