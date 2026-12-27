import type { ReactNode } from "react";
import { SceneBackdrop } from "@/components/product/scene-backdrop";
import { SiteFooter } from "@/components/product/site-footer";
import { SiteHeader } from "@/components/product/site-header";
import { cn } from "@/lib/utils";

/** A browsing or reading page: a place across the top, and the content on a sheet that slides up over it. */
export function AppFrame({ cover, children, className }: { cover?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <div className="relative flex min-h-screen flex-col overflow-x-clip font-ui text-text">
      <SiteHeader />
      <main id="content" className="flex min-h-svh flex-1 flex-col">
        {cover}
        <div className={cn("relative z-10 flex-1 bg-bg", cover ? "-mt-8 rounded-t-[32px]" : "pt-24")}>
          <div className={cn("mx-auto w-full max-w-[1240px] px-5 py-12 sm:px-8 sm:py-16", className)}>{children}</div>
        </div>
      </main>
      <SiteFooter />
    </div>
  );
}

/**
 * A page with one job (a form, a question, a wait): the place fills the window and the job lies on a sheet in front of it.
 * `aside` is written on the picture itself, usually the trip as it stands so far.
 */
export function SplitFrame({ view, aside, narrow = false, children }: { view: string; aside?: ReactNode; narrow?: boolean; children: ReactNode }) {
  return (
    <div className="relative isolate flex min-h-screen flex-col font-ui text-text">
      <SceneBackdrop view={view}>
      <SiteHeader />
      <main id="content" className={cn("flex flex-1 flex-col lg:grid lg:items-start lg:gap-10 lg:px-8 lg:pb-8 lg:pt-[96px] xl:pl-[max(2rem,calc((100vw-1440px)/2+2rem))]", narrow ? "lg:grid-cols-[minmax(0,520px)_minmax(0,1fr)]" : "lg:grid-cols-[minmax(0,660px)_minmax(0,1fr)]")}>
        <div className="on-deep order-1 flex h-[38svh] min-h-60 flex-col justify-end px-5 pb-8 text-on-deep sm:px-8 lg:sticky lg:top-[96px] lg:order-2 lg:h-[calc(100svh-128px)] lg:px-4 lg:pb-6">
          {aside}
        </div>
        <div data-sheet="" className="order-2 flex-1 rounded-t-[28px] bg-surface px-5 py-9 shadow-3 sm:px-10 sm:py-11 lg:order-1 lg:min-h-[calc(100svh-128px)] lg:rounded-[28px]">{children}</div>
      </main>
      <SiteFooter />
      </SceneBackdrop>
    </div>
  );
}
