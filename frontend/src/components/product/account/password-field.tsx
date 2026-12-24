import type { Ref } from "react";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

/** Has no `name`, so a password can never be sent by the browser's own form handling. */
export function PasswordField({ id, label, autoComplete, value, onChange, visible = false, help, error, inputRef }: {
  id: string;
  label: string;
  autoComplete: "current-password" | "new-password";
  value: string;
  onChange: (value: string) => void;
  visible?: boolean;
  help?: string;
  error?: string;
  inputRef?: Ref<HTMLInputElement>;
}) {
  const described = [help ? `${id}-help` : null, error ? `${id}-error` : null].filter(Boolean).join(" ");
  return (
    <div className="flex flex-col gap-2">
      <Label htmlFor={id}>{label}</Label>
      <Input
        ref={inputRef}
        id={id}
        type={visible ? "text" : "password"}
        autoComplete={autoComplete}
        autoCapitalize="none"
        spellCheck={false}
        required
        aria-invalid={error ? true : undefined}
        aria-describedby={described || undefined}
        value={value}
        onChange={(event) => onChange(event.target.value)}
      />
      {help ? <p id={`${id}-help`} className="text-[14px] leading-[1.5] text-text-muted">{help}</p> : null}
      {error ? <p id={`${id}-error`} className="text-[14px] font-medium leading-[1.5] text-destructive">{error}</p> : null}
    </div>
  );
}

/** Lets a password manager file the password under the right account. Never shown. */
export function AccountName({ email }: { email: string }) {
  return <input type="text" autoComplete="username" value={email} readOnly hidden />;
}
