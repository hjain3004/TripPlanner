import type { ReactNode } from "react";
import { CoverImage } from "@/components/product/city-cover";
import { SiteFooter } from "@/components/product/site-footer";
import { SiteHeader } from "@/components/product/site-header";
import { cn } from "@/lib/utils";

/** A browsing or reading page: header, a full-width cover, then the content on one set of edges. */
export function AppFrame({ cover, children, className }: { cover?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <div className="flex min-h-screen flex-col bg-bg font-ui text-text">
      <SiteHeader />
      <main id="content" className="flex flex-1 flex-col">
        {cover}
        <div className={cn("mx-auto w-full max-w-[1240px] flex-1 px-5 py-10 sm:px-8 sm:py-14", className)}>{children}</div>
      </main>
      <SiteFooter />
    </div>
  );
}

/**
 * A page with one job (a form, a question, a wait): the job on the left, a city at dusk on the right.
 * `aside` is what the picture side says, usually the trip as it stands so far.
 */
export function SplitFrame({ view, aside, children }: { view: string; aside?: ReactNode; children: ReactNode }) {
  return (
    <div className="flex min-h-screen flex-col bg-surface font-ui text-text">
      <SiteHeader />
      <main id="content" className="flex flex-1 flex-col lg:grid lg:grid-cols-[minmax(0,1fr)_minmax(360px,42%)]">
        <div className="order-2 flex flex-col lg:order-1">
          <div className="w-full flex-1 px-5 py-9 sm:px-8 lg:max-w-none lg:py-14 lg:pl-[max(2rem,calc((100vw-1240px)/2+2rem))] lg:pr-16 xl:pr-20">{children}</div>
        </div>
        <div className="on-deep relative order-1 lg:order-2">
          <div data-view={view} className="relative isolate flex h-44 flex-col justify-end overflow-hidden bg-deep text-on-deep sm:h-56 lg:sticky lg:top-0 lg:h-[calc(100dvh-68px)] lg:max-h-[1100px]">
            {/* A new city fades in over the old one, so choosing a destination changes the view. */}
            <div key={view} className="absolute inset-0 -z-20 animate-in fade-in-0 dur-slow motion-reduce:animate-none">
              <CoverImage view={view} eager sizes="(min-width: 1024px) 1600px, 100vw" />
            </div>
            <div aria-hidden="true" className="cover-shade-foot absolute inset-0 -z-10" />
            {aside ? <div className="px-5 pb-6 sm:px-8 lg:px-10 lg:pb-10">{aside}</div> : null}
          </div>
        </div>
      </main>
      <SiteFooter />
    </div>
  );
}
