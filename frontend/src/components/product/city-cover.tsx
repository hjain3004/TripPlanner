import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

/**
 * Dusk views of real cities, drawn from open street data (see public/img/covers/MANIFEST.md).
 * The first six are the places the planner knows; the rest open pages that are about no one city.
 */
const VIEWS = { SIN: "sin", BOM: "bom", DXB: "dxb", NYC: "nyc", LON: "lon", PAR: "par" } as const;
const PLAIN = { harbour: "hkg", bay: "tyo", coast: "sfo" } as const;

export type PlainView = keyof typeof PLAIN;

export function coverFor(place: string | null | undefined, plain: PlainView = "harbour"): string {
  return VIEWS[(place ?? "").toUpperCase() as keyof typeof VIEWS] ?? PLAIN[plain];
}

/** Whether we have drawn this city itself, rather than falling back to a plain view. */
export function hasOwnCover(place: string | null | undefined): boolean {
  return (place ?? "").toUpperCase() in VIEWS;
}

/** The picture alone. It is decoration: the page says the city's name in words. */
export function CoverImage({ view, sizes = "100vw", eager = false, className }: {
  view: string; sizes?: string; eager?: boolean; className?: string;
}) {
  return (
    // eslint-disable-next-line @next/next/no-img-element -- two fixed widths, already compressed; no image server needed
    <img
      src={`/img/covers/${view}-1600.webp`}
      srcSet={`/img/covers/${view}-720.webp 720w, /img/covers/${view}-1600.webp 1600w`}
      sizes={sizes}
      alt=""
      decoding="async"
      loading={eager ? "eager" : "lazy"}
      fetchPriority={eager ? "high" : undefined}
      className={cn("absolute inset-0 size-full object-cover", className)}
    />
  );
}

/** The band every browsing page opens with: a city at dusk, the page's name, and what to do first. */
export function PageCover({ place, plain, title, intro, children, tall = false, headingRef, titleProps }: {
  place?: string | null;
  plain?: PlainView;
  title: ReactNode;
  intro?: ReactNode;
  children?: ReactNode;
  tall?: boolean;
  headingRef?: React.Ref<HTMLHeadingElement>;
  titleProps?: React.ComponentProps<"h1">;
}) {
  return (
    <div className="on-deep relative isolate overflow-hidden bg-deep text-on-deep">
      <CoverImage view={coverFor(place, plain)} eager className="-z-20" />
      <div aria-hidden="true" className="cover-shade absolute inset-0 -z-10" />
      <div className={cn("mx-auto flex w-full max-w-[1240px] flex-col justify-end px-5 pb-9 pt-24 sm:px-8 sm:pb-11", tall ? "min-h-[440px] sm:min-h-[500px]" : "min-h-[264px] sm:min-h-[312px]")}>
        <h1 ref={headingRef} tabIndex={headingRef ? -1 : undefined} {...titleProps} className="max-w-[20ch] font-display display-hero text-h1 leading-[1.06] outline-none">{title}</h1>
        {intro ? <div className="mt-3 max-w-[56ch] text-[17px] leading-[1.55] text-on-deep">{intro}</div> : null}
        {children}
      </div>
    </div>
  );
}
