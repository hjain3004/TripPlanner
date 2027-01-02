"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";
import { MenuIcon } from "lucide-react";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { signInHref } from "@/lib/auth/safe-next";
import { useSession, useSignOut } from "@/lib/auth/use-session";
import { cn } from "@/lib/utils";

/** The menu floats on the picture in the same light pieces the globe page uses. The dark one marks where you are.
 * Only pages that exist are listed: every page prefetches these links. The name is not prefetched: the globe is heavy. */
const DESTINATIONS = [
  { href: "/plan", label: "Plan a trip" },
  { href: "/trips", label: "Your trips" },
  { href: "/wallet", label: "Your wallet" },
  { href: "/advisor", label: "Card advisor" },
  { href: "/how-it-works", label: "How it works" },
] as const;

/** Nearly solid on purpose: the words must be readable over any picture. */
const PIECE = "min-h-12 rounded-full bg-surface/95 shadow-1 transition-colors";
const LINK = "inline-flex min-h-10 cursor-pointer items-center whitespace-nowrap rounded-full px-4 text-text transition-colors hover:bg-accent-1";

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
    <header className="site-header absolute inset-x-0 top-0 z-30 text-text">
      <a href="#content" className="sr-only z-20 rounded-md bg-surface px-4 py-3 text-[15px] font-semibold text-text focus:not-sr-only focus:absolute focus:left-5 focus:top-3">Skip to content</a>
     <div className="mx-auto flex w-full max-w-[1440px] items-center justify-between gap-4 px-4 pt-4 sm:px-8 sm:pt-5">
      <Link href="/" prefetch={false} className={cn(PIECE, "inline-flex items-center px-4 text-[19px] font-bold leading-none tracking-[-0.03em] hover:bg-surface")}>
        Cardinerary
      </Link>

      <nav aria-label="Main" className={cn(PIECE, "flex gap-1 p-1 text-[15px] font-medium max-[1119px]:hidden")}>
        {DESTINATIONS.map(({ href, label }) => {
          const current = isCurrent(pathname, href);
          return (
            <Link
              key={href}
              href={href}
              aria-current={current ? "page" : undefined}
              className={cn(
                "flex min-h-10 items-center whitespace-nowrap rounded-full px-4 transition-colors",
                current ? "nav-here bg-deep font-semibold text-on-deep" : "text-text hover:bg-accent-1",
              )}
            >
              {label}
            </Link>
          );
        })}
      </nav>

      <div className="flex min-h-11 items-center gap-[18px] text-[15px] font-medium">
        <div className="flex items-center gap-1 max-[1119px]:hidden">
          {signedIn ? (
            <div className={cn(PIECE, "flex p-1")}>
              <Link href="/profile" className={LINK}>Preferences</Link>
              <Link href="/account" className={LINK}>Account</Link>
              <button type="button" className={LINK} disabled={signOut.isPending} onClick={leave}>
                Sign out
              </button>
            </div>
          ) : status === "signed-out" || status === "unavailable" ? (
            <Link href={signInTarget} className={cn(PIECE, "inline-flex items-center px-5 font-semibold hover:bg-surface")}>Sign in</Link>
          ) : null}
        </div>

        <Sheet open={open} onOpenChange={setOpen}>
          <SheetTrigger className={cn(PIECE, "inline-flex w-12 cursor-pointer items-center justify-center hover:bg-surface min-[1120px]:hidden")}>
            <MenuIcon aria-hidden="true" className="size-5" />
            <span className="sr-only">Open menu</span>
          </SheetTrigger>
          <SheetContent side="right" className="bg-surface">
            <SheetHeader>
              <SheetTitle>Menu</SheetTitle>
              <SheetDescription className="sr-only">Go to another part of Cardinerary</SheetDescription>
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
