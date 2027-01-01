"use client";

import { useRef, useState } from "react";
import { AccountName, PasswordField } from "@/components/product/account/password-field";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogTitle, DialogTrigger } from "@/components/ui/dialog";
import { accountProblem, deleteAccount } from "@/lib/auth/account";
import { freshClerkToken, signOutOfClerk } from "@/lib/auth/clerk";
import { useAuthConfig } from "@/lib/auth/use-session";

/** Says exactly what goes, asks for the password, then erases the account for good. */
export function DeleteAccountDialog({ email, onDeleted, onSignedOut }: {
  email: string;
  onDeleted: () => void;
  onSignedOut: () => void;
}) {
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [failure, setFailure] = useState("");
  const [pending, setPending] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const clerk = useAuthConfig().data?.provider === "clerk";

  function refuse(message: string) {
    setPassword("");
    setError(message);
    inputRef.current?.focus();
  }

  async function confirm() {
    if (pending) return;
    setFailure("");
    if (!clerk && password === "") return refuse("Enter your password to delete the account.");
    setError("");
    setPending(true);
    try {
      if (clerk) {
        const token = await freshClerkToken();
        if (!token) return onSignedOut();
        await deleteAccount({ clerkToken: token });
        await signOutOfClerk();
      } else {
        await deleteAccount({ password });
      }
      setPassword("");
      onDeleted();
    } catch (cause) {
      const problem = accountProblem(cause);
      if (problem.kind === "signed-out") return onSignedOut();
      if (problem.kind === "password") refuse(problem.message);
      else setFailure(`${problem.refused ? "Your account was not deleted." : "We can’t tell whether your account was deleted."} ${problem.message}`);
    } finally {
      setPending(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={(next) => {
      if (pending) return;
      setPassword("");
      setError("");
      setFailure("");
      setOpen(next);
    }}>
      <DialogTrigger asChild>
        <Button variant="destructive" size="lg" className="w-full sm:w-fit">Delete my account</Button>
      </DialogTrigger>
      <DialogContent role="alertdialog" showCloseButton={false} className="max-h-[calc(100dvh-2rem)] overflow-y-auto sm:max-w-lg">
        <DialogTitle className="text-[22px] leading-tight font-semibold tracking-[-0.01em] text-text">Delete your account?</DialogTitle>
        <DialogDescription asChild className="flex flex-col gap-3 text-[15px] leading-[1.55] text-text">
          <div>
            <p>This erases everything saved for <b className="font-semibold wrap-anywhere">{email}</b>:</p>
            <ul className="flex list-disc flex-col gap-1 pl-5">
              <li>your cards and points balances</li>
              <li>your saved trips and every version of them</li>
              <li>your preferences and planning answers</li>
              <li>your email address, password and sign-in history</li>
            </ul>
            <p><b className="font-semibold">This can&rsquo;t be undone.</b> A plan still being made is stopped too. If this site keeps safety backups, copies there are cleared later.</p>
          </div>
        </DialogDescription>
        <form
          noValidate
          className="mt-2 flex flex-col gap-5"
          onSubmit={(event) => {
            event.preventDefault();
            void confirm();
          }}
        >
          <AccountName email={email} />
          {clerk ? null : <PasswordField id="delete-password" label="Your password" autoComplete="current-password" inputRef={inputRef} value={password} onChange={(value) => { setPassword(value); setError(""); }} error={error} />}
          {failure ? <p role="alert" className="rounded-lg border border-warning/50 bg-warning/10 px-4 py-3 text-[15px] text-text">{failure}</p> : null}
          <div className="flex flex-wrap gap-4">
            <Button type="submit" variant="destructive" className="px-5 max-sm:w-full" disabled={pending}>{pending ? "Deleting…" : "Delete for good"}</Button>
            <Button type="button" variant="outline" className="px-5 max-sm:w-full" disabled={pending} onClick={() => { setPassword(""); setOpen(false); }}>Keep my account</Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}
