"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import { StopTicket } from "@/components/landing/ticket/StopTicket";
import { attachScroll, type SectionScroll } from "./journey-scroll";
import { isHeld, isTouchDevice, useReducedMotion } from "./use-journey-mode";
import type { SplatScene } from "./splat-scene";
import type { SplatStopConfig } from "./stops";
import styles from "./journey.module.css";

/** Scroll progress over the section: rest on the still, fly, settle, then hold so the ticket can be read. */
const FLY_FROM = 0.04;
const FLY_TO = 0.8;
const INTRO_GONE = 0.12;
const TICKET_IN = 0.68;

/** "splat": 3D once loaded. "still": the picture with a gentle zoom. "quiet": reduced motion, nothing moves. */
type Mode = "splat" | "still" | "quiet";

function canRunSplat(): boolean {
  if (isTouchDevice()) return false;
  return typeof WebGL2RenderingContext !== "undefined";
}

const clamp01 = (v: number) => Math.min(1, Math.max(0, v));

export function SplatStop({ stop, header }: { stop: SplatStopConfig; header?: ReactNode }) {
  const sectionRef = useRef<HTMLElement>(null);
  const canvasRef = useRef<HTMLDivElement>(null);
  const pictureRef = useRef<HTMLImageElement>(null);
  const sceneRef = useRef<SplatScene | null>(null);
  const progressRef = useRef(0);
  const scrollRef = useRef<SectionScroll | null>(null);

  const reduced = useReducedMotion();
  const [failed, setFailed] = useState(false);
  const [unsupported, setUnsupported] = useState(false);
  const [live, setLive] = useState(false);
  const [introGone, setIntroGone] = useState(false);
  const [arrived, setArrived] = useState(false);

  const mode: Mode = reduced ? "quiet" : failed || unsupported ? "still" : "splat";
  const ticketShown = mode === "quiet" || arrived;

  // Scroll position -> progress.
  useEffect(() => {
    const section = sectionRef.current;
    if (!section || mode === "quiet") return;
    let cancelled = false;
    const apply = (raw: number) => {
      const fly = clamp01((raw - FLY_FROM) / (FLY_TO - FLY_FROM));
      progressRef.current = fly;
      sceneRef.current?.setProgress(fly);
      const picture = pictureRef.current;
      if (picture && mode === "still") picture.style.transform = `scale(${1 + fly * 0.12})`;
      setIntroGone(raw > INTRO_GONE);
      setArrived(raw > TICKET_IN);
    };
    void attachScroll(section, apply).then(scroll => {
      if (cancelled) scroll.detach(); else scrollRef.current = scroll;
    });
    return () => {
      cancelled = true;
      scrollRef.current?.detach();
      scrollRef.current = null;
    };
  }, [mode]);

  // The 3D scene. It starts loading once the still is on screen.
  useEffect(() => {
    const host = canvasRef.current;
    const section = sectionRef.current;
    const picture = pictureRef.current;
    if (!host || !section || !picture || mode !== "splat") return;
    let cancelled = false;
    let scene: SplatScene | null = null;
    let observer: IntersectionObserver | null = null;
    let resizer: ResizeObserver | null = null;

    const start = async () => {
      await picture.decode().catch(() => {});
      if (cancelled) return;
      if (!canRunSplat()) { setUnsupported(true); return; }
      try {
        const { SplatScene: Scene } = await import("./splat-scene");
        if (cancelled) return;
        scene = new Scene(host, stop, {
          onReady: () => { if (!cancelled) setLive(true); },
          onFail: reason => {
            if (cancelled) return;
            console.warn(`[journey] ${stop.id}: showing the still instead (${reason})`);
            setLive(false);
            setFailed(true);
          },
        }, !isHeld());
        sceneRef.current = scene;
        scene.setProgress(progressRef.current);
        observer = new IntersectionObserver(([entry]) => scene?.setVisible(Boolean(entry?.isIntersecting)));
        observer.observe(section);
        resizer = new ResizeObserver(() => scene?.resize());
        resizer.observe(host);
        await scene.load();
      } catch (error) {
        if (cancelled) return;
        console.warn(`[journey] ${stop.id}: 3D unavailable`, error);
        setFailed(true);
      }
    };
    void start();

    return () => {
      cancelled = true;
      observer?.disconnect();
      resizer?.disconnect();
      scene?.dispose();
      sceneRef.current = null;
      setLive(false);
    };
  }, [mode, stop]);

  return (
    <section ref={sectionRef} className={styles.section} data-mode={mode} data-short={unsupported} data-testid={`journey-${stop.id}`}
      data-live={live} data-arrived={arrived} aria-labelledby={`${stop.id}-title`}>
      <div className={styles.stage}>
        {/* A plain img: the canvas must match this exact file and crop. */}
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img ref={pictureRef} className={styles.still} src={stop.still.large}
          srcSet={`${stop.still.small} 1440w, ${stop.still.large} 2560w`} sizes="max(100vw, 178vh)"
          alt={stop.alt} fetchPriority="high" decoding="async" />
        <div ref={canvasRef} className={styles.canvas} data-live={live} />

        {header}

        <div className={styles.intro} data-gone={introGone && mode !== "quiet"} inert={introGone && mode !== "quiet"}>
          <h1 id={`${stop.id}-title`} className={styles.title}>{stop.place}</h1>
          {mode === "quiet" ? null : (
            <button type="button" className={styles.button} onClick={() => scrollRef.current?.playTo(0.86, 7)}>Fly in</button>
          )}
        </div>

        {stop.poiId ? (
          <div className={styles.ticket} data-shown={ticketShown} inert={!ticketShown}>
            <StopTicket poiId={stop.poiId} />
          </div>
        ) : null}
      </div>
    </section>
  );
}
