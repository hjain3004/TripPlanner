"use client";

import { useQueryClient } from "@tanstack/react-query";
import { ChevronRightIcon } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { ChangePasswordForm } from "@/components/product/account/change-password-form";
import { DeleteAccountDialog } from "@/components/product/account/delete-account-dialog";
import { DownloadData } from "@/components/product/account/download-data";
import { AppFrame } from "@/components/product/app-frame";
import { RequireSession } from "@/components/product/auth/require-session";
import { PageCover } from "@/components/product/city-cover";
import { Button } from "@/components/ui/button";
import { forgetVisitor } from "@/lib/auth/account";
import { useAuthConfig, useSession } from "@/lib/auth/use-session";

const ELSEWHERE = [
  { href: "/profile", label: "Preferences", about: "How you like to fly, stay and spend your days" },
  { href: "/wallet", label: "Your wallet", about: "Your cards and points balances" },
] as const;

export function AccountScreen() {
  const queryClient = useQueryClient();
  const [deleted, setDeleted] = useState(false);
  const headingRef = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    if (deleted) headingRef.current?.focus();
  }, [deleted]);

  if (deleted) {
    return (
      <AppFrame cover={<PageCover plain="lake" title="Your account is deleted" intro="Everything saved to it is erased, and you are signed out." headingRef={headingRef} />}>
        <p className="max-w-[56ch] text-[17px] leading-[1.6] text-text-muted">Thank you for trying Cardinerary. You can still look around, and you are welcome to make a new account at any time.</p>
        <Button asChild size="lg" className="mt-7"><Link href="/" prefetch={false}>Go to the home page</Link></Button>
      </AppFrame>
    );
  }
  return (
    <AppFrame cover={<PageCover plain="tearoom" title="Your account" intro="Take a copy of your data, change your password, or leave." />}>
      <RequireSession next="/account" reason="Your data, password and account settings are only shown to you.">
        <AccountSections
          onSignedOut={() => void forgetVisitor(queryClient)}
          onDeleted={() => {
            setDeleted(true);
            void forgetVisitor(queryClient);
          }}
        />
      </RequireSession>
    </AppFrame>
  );
}

function AccountSections({ onSignedOut, onDeleted }: { onSignedOut: () => void; onDeleted: () => void }) {
  const email = useSession().user?.email ?? "";
  // With Clerk, passwords live with Clerk, which has its own page for changing them.
  const clerk = useAuthConfig().data?.provider === "clerk";
  return (
    <div className="flex flex-col divide-y divide-border">
      <Section id="who" title="Signed in as" text={<span data-testid="account-email" className="text-[17px] font-medium wrap-anywhere text-text">{email}</span>}>
        <ul className="max-w-[560px] divide-y divide-border border-y border-border">
          {ELSEWHERE.map(({ href, label, about }) => (
            <li key={href}>
              <Link href={href} className="group flex min-h-[72px] items-center justify-between gap-4 py-3">
                <span>
                  <span className="block text-[17px] font-semibold text-text transition-colors group-hover:text-primary">{label}</span>
                  <span className="mt-0.5 block text-[15px] text-text-muted">{about}</span>
                </span>
                <ChevronRightIcon aria-hidden="true" className="size-5 shrink-0 text-text-muted transition-colors group-hover:text-primary" />
              </Link>
            </li>
          ))}
        </ul>
      </Section>
      <Section id="download" title="Download your data" text="One JSON file with everything saved to your account: cards, points, trips, preferences and sign-ins. Your password is not in it.">
        <DownloadData onSignedOut={onSignedOut} />
      </Section>
      {clerk ? null : (
        <Section id="password" title="Change your password" text="You stay signed in on this device. Every other device is signed out.">
          <ChangePasswordForm email={email} onSignedOut={onSignedOut} />
        </Section>
      )}
      <Section id="delete" title="Delete your account" text="Erases your account and everything saved to it. This can’t be undone, so download your data first if you want a copy.">
        <DeleteAccountDialog email={email} onDeleted={onDeleted} onSignedOut={onSignedOut} />
      </Section>
    </div>
  );
}

function Section({ id, title, text, children }: { id: string; title: string; text: ReactNode; children: ReactNode }) {
  return (
    <section aria-labelledby={`${id}-heading`} className="grid gap-x-16 gap-y-6 py-10 first:pt-0 last:pb-0 sm:py-12 lg:grid-cols-[minmax(0,400px)_minmax(0,1fr)]">
      <div>
        <h2 id={`${id}-heading`} className="text-h2 font-semibold tracking-[-0.02em] text-text">{title}</h2>
        <div className="mt-2 max-w-[46ch] text-[16px] leading-[1.6] text-text-muted">{text}</div>
      </div>
      <div className="min-w-0">{children}</div>
    </section>
  );
}
