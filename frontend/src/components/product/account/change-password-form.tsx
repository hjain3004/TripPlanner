"use client";

import { useRef, useState } from "react";
import { flushSync } from "react-dom";
import { AccountName, PasswordField } from "@/components/product/account/password-field";
import { Button } from "@/components/ui/button";
import { MIN_PASSWORD, accountProblem, changePassword, passwordErrors, type PasswordErrors, type PasswordFields } from "@/lib/auth/account";

const EMPTY: PasswordFields = { current: "", next: "", repeat: "" };
const FIELD_IDS = [["current", "current-password"], ["next", "new-password"], ["repeat", "repeat-password"]] as const;

export function ChangePasswordForm({ email, onSignedOut }: { email: string; onSignedOut: () => void }) {
  const [fields, setFields] = useState(EMPTY);
  const [errors, setErrors] = useState<PasswordErrors>({});
  const [failure, setFailure] = useState("");
  const [visible, setVisible] = useState(false);
  const [pending, setPending] = useState(false);
  const [done, setDone] = useState(false);
  const doneRef = useRef<HTMLParagraphElement>(null);

  function set(name: keyof PasswordFields, value: string) {
    setFields((now) => ({ ...now, [name]: value }));
    setErrors((now) => ({ ...now, [name]: undefined }));
    setDone(false);
  }

  function show(found: PasswordErrors) {
    setErrors(found);
    const first = FIELD_IDS.find(([name]) => found[name]);
    if (first) document.getElementById(first[1])?.focus();
  }

  async function submit() {
    if (pending) return;
    setFailure("");
    setDone(false);
    const found = passwordErrors(fields);
    if (Object.keys(found).length > 0) return show(found);
    setErrors({});
    setPending(true);
    try {
      await changePassword(fields.current, fields.next);
      flushSync(() => {
        setFields(EMPTY);
        setVisible(false);
        setDone(true);
      });
      doneRef.current?.focus();
    } catch (error) {
      const problem = accountProblem(error);
      if (problem.kind === "signed-out") return onSignedOut();
      if (problem.kind === "password") {
        // The new password stays typed in; only the one that was refused has to be typed again.
        setFields((now) => ({ ...now, current: "" }));
        show({ current: problem.message });
      } else {
        setFailure(`${problem.refused ? "Your password was not changed." : "We can’t tell whether your password was changed."} ${problem.message}`);
      }
    } finally {
      setPending(false);
    }
  }

  return (
    <form
      noValidate
      aria-labelledby="password-heading"
      className="flex max-w-[440px] flex-col gap-6"
      onSubmit={(event) => {
        event.preventDefault();
        void submit();
      }}
    >
      <p ref={doneRef} tabIndex={-1} role="status" className={done ? "rounded-lg bg-accent-2 px-5 py-4 text-[15px] leading-[1.55] text-text outline-none" : "sr-only"}>
        {done ? "Your password is changed. You are still signed in here, and signed out everywhere else." : ""}
      </p>
      <AccountName email={email} />
      <PasswordField id="current-password" label="Current password" autoComplete="current-password" visible={visible} value={fields.current} onChange={(value) => set("current", value)} error={errors.current} />
      <PasswordField
        id="new-password"
        label="New password"
        autoComplete="new-password"
        visible={visible}
        value={fields.next}
        onChange={(value) => set("next", value)}
        error={errors.next}
        help={`At least ${MIN_PASSWORD} characters. A few unrelated words work well. There is no email reset yet, so keep it somewhere safe.`}
      />
      <PasswordField id="repeat-password" label="New password again" autoComplete="new-password" visible={visible} value={fields.repeat} onChange={(value) => set("repeat", value)} error={errors.repeat} />
      <label className="-my-2 flex min-h-11 w-fit items-center gap-2 text-[14px] text-text">
        <input type="checkbox" className="size-4 accent-primary" checked={visible} onChange={(event) => setVisible(event.target.checked)} />
        Show passwords
      </label>
      {failure ? <p role="alert" className="rounded-lg border border-warning/50 bg-warning/10 px-4 py-3 text-[15px] text-text">{failure}</p> : null}
      <Button type="submit" size="lg" className="w-full sm:w-fit" disabled={pending}>{pending ? "Changing…" : "Change password"}</Button>
    </form>
  );
}
