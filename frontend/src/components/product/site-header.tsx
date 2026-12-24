"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";
import { MenuIcon } from "lucide-react";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { signInHref } from "@/lib/auth/safe-next";
import { useSession, useSignOut } from "@/lib/auth/use-session";
import { cn } from "@/lib/utils";

/** The dark bar runs straight into the cover below it. The lamp-amber line marks where you are.
 * Only pages that exist are listed: every page prefetches these links. The name is not prefetched: the globe is heavy. */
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
    <header className="on-deep relative bg-deep text-on-deep">
      <a href="#content" className="sr-only z-20 rounded-md bg-surface px-4 py-3 text-[15px] font-semibold text-text focus:not-sr-only focus:absolute focus:left-5 focus:top-3">Skip to content</a>
     <div className="mx-auto flex min-h-[68px] w-full max-w-[1240px] items-center justify-between gap-6 px-5 sm:px-8">
      <Link href="/" prefetch={false} className="inline-flex min-h-11 items-center text-[20px] font-bold leading-none tracking-[-0.03em]">
        TripWise<span className="text-accent-3">/</span>
      </Link>

      <nav aria-label="Main" className="flex gap-7 text-[15px] font-medium max-[960px]:hidden">
        {DESTINATIONS.map(({ href, label }) => {
          const current = isCurrent(pathname, href);
          return (
            <Link
              key={href}
              href={href}
              aria-current={current ? "page" : undefined}
              className={cn(
                "relative flex min-h-[68px] items-center transition-colors after:absolute after:inset-x-0 after:bottom-0 after:h-[3px] after:rounded-full after:transition-colors",
                current ? "text-on-deep after:bg-accent-3" : "text-on-deep-muted hover:text-on-deep",
              )}
            >
              {label}
            </Link>
          );
        })}
      </nav>

      <div className="flex min-h-11 items-center gap-[18px] text-[15px] font-medium">
        <div className="flex items-center gap-[18px] max-[960px]:hidden">
          {signedIn ? (
            <>
              <Link href="/profile" className="inline-flex min-h-11 items-center text-on-deep-muted transition-colors hover:text-on-deep">Preferences</Link>
              <Link href="/account" className="inline-flex min-h-11 items-center text-on-deep-muted transition-colors hover:text-on-deep">Account</Link>
              <button type="button" className="min-h-11 cursor-pointer text-on-deep-muted transition-colors hover:text-on-deep" disabled={signOut.isPending} onClick={leave}>
                Sign out
              </button>
            </>
          ) : status === "signed-out" || status === "unavailable" ? (
            <Link href={signInTarget} className="inline-flex min-h-10 items-center rounded-md bg-deep-raised px-4 text-on-deep transition-colors hover:bg-primary">Sign in</Link>
          ) : null}
        </div>

        <Sheet open={open} onOpenChange={setOpen}>
          <SheetTrigger className="inline-flex size-11 items-center justify-center rounded-md bg-deep-raised text-on-deep transition-colors hover:bg-primary min-[961px]:hidden">
            <MenuIcon aria-hidden="true" className="size-5" />
            <span className="sr-only">Open menu</span>
          </SheetTrigger>
          <SheetContent side="right" className="bg-surface">
            <SheetHeader>
              <SheetTitle>Menu</SheetTitle>
              <SheetDescription className="sr-only">Go to another part of TripWise</SheetDescription>
            </SheetHeader>
            <nav aria-label="Main" className="flex flex-col px-4 pb-6 text-[17px] font-semibold text-text">
              {DESTINATIONS.map(({ href, label }) => (
                <Link key={href} href={href} aria-current={isCurrent(pathname, href) ? "page" : undefined} onClick={() => setOpen(false)} className="flex min-h-12 items-center border-b border-border">
                  {label}
                </Link>
              ))}
              {signedIn ? (
                <>
                  <Link href="/profile" onClick={() => setOpen(false)} className="flex min-h-12 items-center border-b border-border">Preferences</Link>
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
     </div>
    </header>
  );
}
