"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { failureFrom } from "@/lib/api/failure";
import { safeNext } from "@/lib/auth/safe-next";
import { useSession, useSignIn } from "@/lib/auth/use-session";

const MIN_PASSWORD = 12;

type Mode = "sign-in" | "register";

function messageFor(mode: Mode, error: unknown): string {
  const failure = failureFrom(error);
  if (failure.code === "network" || failure.status === 429 || (failure.status ?? 0) >= 500) return failure.message;
  if (failure.status === 401) return "That email and password don’t match. After several wrong tries, sign-in pauses for a while.";
  if (mode === "register" && failure.status === 409) {
    return "We couldn’t create that account. If you already have one, sign in instead.";
  }
  if (failure.status === 422) return "Check that the email address is complete and the password has at least 12 characters.";
  return failure.message;
}

export function SignInForm() {
  const params = useSearchParams();
  const router = useRouter();
  const next = safeNext(params.get("next"));
  const [mode, setMode] = useState<Mode>(params.get("mode") === "register" ? "register" : "sign-in");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [visible, setVisible] = useState(false);
  const session = useSession();
  const signIn = useSignIn();
  const registering = mode === "register";

  useEffect(() => {
    if (session.status === "signed-in") router.replace(next);
  }, [session.status, next, router]);

  function switchTo(target: Mode) {
    setMode(target);
    signIn.reset();
  }

  return (
    <div className="border-2 border-border bg-surface px-7 py-8 max-[650px]:px-5">
      <h1 className="text-[28px] font-semibold text-text">{registering ? "Create your account" : "Sign in"}</h1>
      <p className="mt-2 text-[15px] text-text-muted">
        {registering
          ? "An account keeps your cards, points balances and trips together."
          : "Your cards, points balances and saved trips are waiting."}
      </p>

      <form
        className="mt-7 flex flex-col gap-5"
        onSubmit={(event) => {
          event.preventDefault();
          if (!signIn.isPending) signIn.mutate({ mode, email: email.trim(), password });
        }}
      >
        <div className="flex flex-col gap-2">
          <Label htmlFor="email">Email</Label>
          <Input id="email" type="email" autoComplete="email" required className="h-11" value={email} onChange={(event) => setEmail(event.target.value)} />
        </div>
        <div className="flex flex-col gap-2">
          <Label htmlFor="password">Password</Label>
          <Input
            id="password"
            type={visible ? "text" : "password"}
            autoComplete={registering ? "new-password" : "current-password"}
            minLength={registering ? MIN_PASSWORD : undefined}
            aria-describedby={registering ? "password-help" : undefined}
            required
            className="h-11"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
          {registering ? (
            <p id="password-help" className="text-[13px] text-text-muted">
              At least {MIN_PASSWORD} characters. A few unrelated words work well. There is no email reset yet, so keep it somewhere safe.
            </p>
          ) : null}
          <label className="flex min-h-11 w-fit items-center gap-2 text-[14px] text-text">
            <input type="checkbox" className="size-4 accent-primary" checked={visible} onChange={(event) => setVisible(event.target.checked)} />
            Show password
          </label>
        </div>

        {signIn.isError ? (
          <p role="alert" className="border-2 border-warning bg-accent-2 px-4 py-3 text-[14px] text-text">{messageFor(mode, signIn.error)}</p>
        ) : null}

        <Button type="submit" className="h-11 px-5 text-[15px]" disabled={signIn.isPending}>
          {signIn.isPending ? "One moment…" : registering ? "Create account" : "Sign in"}
        </Button>
      </form>

      <p className="mt-6 text-[14px] text-text-muted">
        {registering ? "Already have an account?" : "New here?"}{" "}
        <button type="button" className="min-h-11 border-b border-primary font-medium text-primary" onClick={() => switchTo(registering ? "sign-in" : "register")}>
          {registering ? "Sign in" : "Create an account"}
        </button>
      </p>
    </div>
  );
}
