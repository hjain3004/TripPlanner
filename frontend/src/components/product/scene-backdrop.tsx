"use client";

import { createContext, useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { CoverImage } from "@/components/product/city-cover";
import { cn } from "@/lib/utils";

/** Shows another place behind the page for as long as it is pointed at in a list; null puts the page's own back. */
export const ScenePreview = createContext<((view: string | null) => void) | null>(null);

const SETTLE_MS = 130;

/** The place to show, and the function that previews another. A pointer crossing a list does not flash every city. */
export function useScenePreview(view: string) {
  const [preview, setPreview] = useState<string | null>(null);
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const show = useCallback((next: string | null) => {
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setPreview(next), SETTLE_MS);
  }, []);
  return [preview ?? view, show] as const;
}

/** A place filling its box. A new one is drawn across the old one, which stays until it is covered. */
export function ScenePicture({ view, still = false }: { view: string; still?: boolean }) {
  const [shown, setShown] = useState<{ now: string; before: string | null }>({ now: view, before: null });
  if (shown.now !== view) setShown({ now: view, before: shown.now });
  return [shown.before, shown.now].map((name, index) => name === null ? null : (
    <div key={name} className={cn("absolute inset-0 overflow-hidden", shown.before && (index === 0 ? "scene-leave" : "scene-arrive"))}>
      <CoverImage view={name} eager className={shown.before || still ? undefined : "cover-settle"} />
    </div>
  ));
}

/** A place filling the window behind a page. */
export function SceneBackdrop({ view, children }: { view: string; children?: ReactNode }) {
  const [shown, preview] = useScenePreview(view);
  return (
    <ScenePreview value={preview}>
      <div data-view={shown} data-place="" aria-hidden="true" className="place fixed inset-0 -z-10 overflow-hidden bg-deep">
        <ScenePicture view={shown} />
        <div className="scene-shade absolute inset-0" />
      </div>
      {children}
    </ScenePreview>
  );
}
