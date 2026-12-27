"use client";

import { useState, type ReactNode } from "react";
import { ScenePicture, ScenePreview, useScenePreview } from "@/components/product/scene-backdrop";
import { SCENES, coverFor, sceneFor, standIn, type SceneName } from "@/lib/scenes/scenes";
import { cn } from "@/lib/utils";

export type PlainView = SceneName;

/** The picture alone. It is decoration: the page says the city's name in words. */
export function CoverImage({ view, sizes = "100vw", eager = false, pan = false, className }: {
  view: string; sizes?: string; eager?: boolean; className?: string;
  /** In a card: the view shifts a little inside its frame as the card crosses the window. */
  pan?: boolean;
}) {
  const scene = sceneFor(view);
  // A copy of the site without the photographs falls back to the drawing of the same place.
  const [missing, setMissing] = useState<string | null>(null);
  const photo = scene !== null && missing !== scene ? scene : null;
  const drawn = scene ? SCENES[scene].drawn : view;
  const [small, large, src] = photo
    ? [`/journey/scenes/${photo}-800.webp 800w`, `/journey/scenes/${photo}-1920.webp 1920w`, `/journey/scenes/${photo}-1920.webp`]
    : [`/img/covers/${drawn}-720.webp 720w`, `/img/covers/${drawn}-1600.webp 1600w`, `/img/covers/${drawn}-1600.webp`];
  const focus = photo ? SCENES[photo].focus : "50% 50%";
  return (
    <span
      data-picture=""
      className={cn("absolute inset-0 block overflow-hidden bg-cover", className)}
      style={photo ? { backgroundImage: `url(${standIn(photo)})`, backgroundPosition: focus } : undefined}
    >
      {/* eslint-disable-next-line @next/next/no-img-element -- two fixed widths, already compressed; no image server needed */}
      <img
        key={src}
        // The picture can fail before React is listening, so look once on arrival too.
        ref={(image) => { if (photo && image?.complete && image.naturalWidth === 0) setMissing(photo); }}
        onError={() => { if (photo) setMissing(photo); }}
        src={src}
        srcSet={`${small}, ${large}`}
        sizes={sizes}
        alt=""
        decoding="async"
        loading={eager ? "eager" : "lazy"}
        fetchPriority={eager ? "high" : undefined}
        style={{ objectPosition: focus }}
        className={cn("absolute inset-0 size-full object-cover", pan && "tile-pan")}
      />
    </span>
  );
}

/** The opening of every browsing page: a place filling the screen's width, the page's name, and what to do first. */
export function PageCover({ place, plain, title, intro, children, tall = false, still = false, headingRef, titleProps }: {
  place?: string | null;
  plain?: PlainView;
  title: ReactNode;
  intro?: ReactNode;
  children?: ReactNode;
  tall?: boolean;
  /** True when the picture was already on screen, on the card that opened this page. */
  still?: boolean;
  headingRef?: React.Ref<HTMLHeadingElement>;
  titleProps?: React.ComponentProps<"h1">;
}) {
  const [view, preview] = useScenePreview(coverFor(place, plain));
  return (
    <ScenePreview value={preview}>
    <div data-page-cover="" className="on-deep relative isolate overflow-hidden text-on-deep">
      <div data-place="" data-view={view} className="place absolute inset-0 -z-20 overflow-hidden bg-deep"><div className="cover-drift absolute inset-0"><ScenePicture view={view} still={still} /></div></div>
      <div aria-hidden="true" className="cover-shade absolute inset-0 -z-10" />
      <div className={cn("mx-auto flex w-full max-w-[1240px] flex-col justify-end px-5 pb-20 pt-36 sm:px-8 sm:pb-24", tall ? "min-h-[min(80svh,780px)]" : "min-h-[min(56svh,540px)]")}>
        <h1 ref={headingRef} tabIndex={headingRef ? -1 : undefined} {...titleProps} className="max-w-[16ch] font-display display-hero text-hero leading-[1.0] outline-none">{title}</h1>
        {intro ? <div className="mt-4 max-w-[52ch] text-[18px] leading-[1.55] text-on-deep">{intro}</div> : null}
        {children}
      </div>
    </div>
    </ScenePreview>
  );
}
