"use client";

import { usePathname } from "next/navigation";
import { ViewTransition, type ReactNode } from "react";

/**
 * One screen giving way to the next. The browser holds a picture of the old one, so it can leave
 * while the new one arrives, and neither is mounted twice. The place at the back of the page is
 * named `place` in base.css: it moves from where it was to where it goes instead of fading.
 * On a link marked `carry` the place was a card on the old page, so it has to grow in front of that page.
 * A browser without view transitions simply changes page.
 */
export function Turn({ children }: { children: ReactNode }) {
  return <ViewTransition default="none" enter="page" exit={{ carry: "page-under", default: "page" }}>{children}</ViewTransition>;
}

export function PageTransition({ children }: { children: ReactNode }) {
  return <Turn key={usePathname()}>{children}</Turn>;
}
