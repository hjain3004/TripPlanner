"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";
import { MenuIcon } from "lucide-react";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { signInHref } from "@/lib/auth/safe-next";
import { useSession, useSignOut } from "@/lib/auth/use-session";
import { cn } from "@/lib/utils";

/**
 * Topbar from the approved Phase 0 composition
 * (design/refs/palette/celadon-mangrove-forward.html, .topbar).
 *
 * The wordmark is the UI face, not the display face: a logotype/lockup is not a
 * "heading context" under CONTRACT.md §2's allowed-contexts rule. The slash is the
 * one deliberate accent-4 use in this composition, well inside the <2% surface budget.
 */
const DESTINATIONS = [
  { href: "/plan", label: "Plan a trip" },
  { href: "/trips", label: "Your trips" },
  { href: "/wallet", label: "Your wallet" },
  { href: "/advisor", label: "Card advisor" },
  { href: "/how-it-works", label: "How it works" },
] as const;

function isCurrent(pathname: string, href: string): boolean {
  return pathname === href || pathname.startsWith(`${href}/`);
}

export function SiteHeader() {
  const pathname = usePathname() ?? "/";
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const { status } = useSession();
  const signOut = useSignOut();
  const signedIn = status === "signed-in";
  const signInTarget = signInHref(pathname === "/" || pathname === "/sign-in" ? "/trips" : pathname);
  const leave = () => signOut.mutate(undefined, { onSuccess: () => { setOpen(false); router.push("/"); } });

  return (
    <header className="flex items-center justify-between gap-6 min-h-[76px] px-[38px] border-b border-border max-[650px]:min-h-[64px] max-[650px]:px-[18px]">
      <Link href="/" className="text-[20px] font-semibold leading-none tracking-[-0.01em] text-text">
        TripPlanner<span className="text-accent-4">/</span>
      </Link>

      <nav aria-label="Main" className="flex gap-[28px] text-[13px] font-semibold max-[960px]:hidden">
        {DESTINATIONS.map(({ href, label }) => {
          const current = isCurrent(pathname, href);
          return (
            <Link
              key={href}
              href={href}
              aria-current={current ? "page" : undefined}
              className={cn(
                "flex min-h-11 items-center border-b-2 transition-colors",
                current ? "border-primary text-text" : "border-transparent text-text-muted hover:text-text",
              )}
            >
              {label}
            </Link>
          );
        })}
      </nav>

      <div className="flex min-h-11 items-center gap-[18px] text-[13px] font-semibold">
        <div className="flex items-center gap-[18px] max-[960px]:hidden">
          {signedIn ? (
            <>
              <Link href="/account" className="text-text-muted transition-colors hover:text-text">Account</Link>
              <button type="button" className="min-h-11 text-text-muted transition-colors hover:text-text" disabled={signOut.isPending} onClick={leave}>
                Sign out
              </button>
            </>
          ) : status === "signed-out" || status === "unavailable" ? (
            <Link href={signInTarget} className="border-b border-primary text-primary">Sign in</Link>
          ) : null}
        </div>

        <Sheet open={open} onOpenChange={setOpen}>
          <SheetTrigger className="inline-flex size-11 items-center justify-center border-2 border-border bg-surface text-text min-[961px]:hidden">
            <MenuIcon aria-hidden="true" className="size-5" />
            <span className="sr-only">Open menu</span>
          </SheetTrigger>
          <SheetContent side="right" className="bg-surface">
            <SheetHeader>
              <SheetTitle>Menu</SheetTitle>
              <SheetDescription className="sr-only">Go to another part of TripPlanner</SheetDescription>
            </SheetHeader>
            <nav aria-label="Main" className="flex flex-col px-4 pb-6 text-[17px] font-semibold text-text">
              {DESTINATIONS.map(({ href, label }) => (
                <Link key={href} href={href} aria-current={isCurrent(pathname, href) ? "page" : undefined} onClick={() => setOpen(false)} className="flex min-h-12 items-center border-b border-border">
                  {label}
                </Link>
              ))}
              {signedIn ? (
                <>
                  <Link href="/account" onClick={() => setOpen(false)} className="flex min-h-12 items-center border-b border-border">Account</Link>
                  <button type="button" className="min-h-12 text-left" disabled={signOut.isPending} onClick={leave}>Sign out</button>
                </>
              ) : (
                <Link href={signInTarget} onClick={() => setOpen(false)} className="flex min-h-12 items-center">Sign in</Link>
              )}
            </nav>
          </SheetContent>
        </Sheet>
      </div>
    </header>
  );
}
