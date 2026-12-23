"use client";

import Link from "next/link";
import { useEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { attachScroll, type SectionScroll } from "../journey-scroll";
import { PLACES } from "../stops";
import { isHeld, useFilmCut, useReducedMotion } from "../use-journey-mode";
import shared from "../journey.module.css";
import styles from "../fuji/fuji.module.css";
import own from "./opening.module.css";
import { TURN_SCREENS, totalScreens } from "./opening-path";
import type { OpeningScene } from "./opening-scene";
import { OPENINGS, globeStill } from "./openings";

/** Any destination in `OPENINGS`: the globe, a fall through the clouds, its film, and the way into the planner. */
export function OpeningShot({ id, header }: { id: string; header?: ReactNode }) {
  const opening = OPENINGS.find((candidate) => candidate.id === id);
  if (!opening) throw new Error(`No opening called ${id}`);
  const { cuts } = opening;
  const total = totalScreens(cuts && opening.screens);
  const sectionRef = useRef<HTMLElement>(null);
  const hostRef = useRef<HTMLDivElement>(null);
  const overlayRef = useRef<HTMLCanvasElement>(null);
  const pinsRef = useRef<HTMLDivElement>(null);
  const sceneRef = useRef<OpeningScene | null>(null);
  const scrollRef = useRef<SectionScroll | null>(null);
  const screensRef = useRef(0);
  const reduced = useReducedMotion();
  const wanted = useFilmCut();
  const cutName = wanted && (cuts?.[wanted] ? wanted : "full");
  const [failed, setFailed] = useState(false);
  const [live, setLive] = useState(false);
  const [held, setHeld] = useState(false);
  const [phase, setPhase] = useState<"globe" | "selected" | "moving" | "arrived">("globe");
  const quiet = reduced || failed;
  // The destination comes first. The other pins only show where else the globe could go.
  const places = useMemo(() => [
    { id: opening.id, name: opening.place, sub: opening.sub, lat: opening.lat, lon: opening.lon },
    ...PLACES.filter((place) => Math.hypot(place.lat - opening.lat, place.lon - opening.lon) > 3), // not two pins on one spot
  ], [opening]);

  useEffect(() => {
    const section = sectionRef.current, host = hostRef.current, overlay = overlayRef.current, pins = pinsRef.current;
    const cut = cutName && cuts?.[cutName];
    if (!section || !host || !overlay || !pins || !cutName || (cuts && !cut) || quiet) return;
    let cancelled = false, scene: OpeningScene | null = null;
    const fail = (reason: string) => {
      if (cancelled) return;
      console.warn(`[journey] ${opening.id}: showing the still instead (${reason})`);
      setFailed(true);
    };
    const onScreen = new IntersectionObserver(([entry]) => scene?.setVisible(Boolean(entry?.isIntersecting)));
    const resizer = new ResizeObserver(() => scene?.resize());
    void attachScroll(section, (progress) => {
      screensRef.current = progress * total;
      sceneRef.current?.setScreens(screensRef.current);
    }).then((scroll) => {
      if (cancelled) scroll.detach();
      else scrollRef.current = scroll;
    }, () => fail("scrolling unavailable"));
    const start = async () => {
      try {
        const { OpeningScene: Scene } = await import("./opening-scene");
        if (cancelled) return;
        scene = new Scene(host, overlay, Array.from(pins.querySelectorAll("button")), places, opening, cut || null, {
          onReady: () => { if (!cancelled) setLive(true); },
          onScreens: (screens) => setPhase(
            screens < 0.01 ? "globe" : Math.abs(screens - TURN_SCREENS) < 0.09 ? "selected" : screens > total - 0.6 ? "arrived" : "moving"),
          onHold: setHeld,
          onFail: fail,
        }, !isHeld());
        sceneRef.current = scene;
        scene.setScreens(screensRef.current);
        onScreen.observe(section);
        resizer.observe(host);
        await scene.load();
      } catch (error) {
        fail(error instanceof Error ? error.message : "3D unavailable");
      }
    };
    void start();
    return () => {
      cancelled = true;
      onScreen.disconnect();
      resizer.disconnect();
      scrollRef.current?.detach();
      scrollRef.current = null;
      scene?.dispose();
      sceneRef.current = null;
      setLive(false);
    };
  }, [cutName, cuts, opening, places, quiet, total]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") scrollRef.current?.playTo(0, 2.6);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const fly = () => scrollRef.current?.playTo(TURN_SCREENS / total, 1.8);
  const away = phase !== "globe";
  const hint = held ? `Loading ${opening.place}` : phase === "selected" ? "Scroll to descend ↓" : null;
  const titleId = `${opening.id}-title`;
  const plan = (
    <>
      {!cuts && <p className={own.label}>Film to come</p>}
      <h2>{opening.end.title}</h2>
      <p>{opening.end.text}</p>
      <Link href={opening.end.href} className={shared.cta}>{opening.end.action}</Link>
    </>
  );

  if (quiet)
    return (
      <section data-testid="journey-opening" data-mode="quiet" className={shared.shot} aria-labelledby={titleId}>
        <div className={cuts ? shared.stage : `${shared.stage} ${own.skyOnly}`}>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          {cuts && <img className={shared.still} src={cuts[cutName ?? "full"]?.poster} alt={opening.alt} />}
          {header}
          <div className={cuts ? shared.intro : `${shared.intro} ${own.onSky}`}><h1 id={titleId} className={shared.title}>{opening.place}</h1></div>
        </div>
        <div className={styles.quiet}><div className={styles.plan} data-on="true">{plan}</div></div>
      </section>
    );

  return (
    <section
      ref={sectionRef} className={shared.shot} data-mode="shot" data-live={live}
      style={{ "--screens": total + 1 } as CSSProperties} data-testid="journey-opening" aria-labelledby={titleId}
    >
      <div className={shared.stage}>
        {/* eslint-disable-next-line @next/next/no-img-element -- local poster captured from the opening camera */}
        <img className={shared.globePoster} src={globeStill(opening)} alt="" fetchPriority="high" />
        <div ref={hostRef} className={shared.canvas} data-live={live} data-orbit={!away} role="img" aria-label={away ? opening.alt : `A globe turned to ${opening.place}`} />
        <canvas ref={overlayRef} className={shared.route} aria-hidden="true" />
        <div ref={pinsRef} className={shared.pins} inert={!live || away} hidden={!live || away}>
          {places.map((place) => {
            const here = place.id === opening.id;
            return (
              <button key={place.id} type="button" disabled={!here} onClick={fly} aria-label={here ? `Fly to ${place.name}` : place.name}>
                <span>{place.name}{here && <small>{place.sub}</small>}</span>
              </button>
            );
          })}
        </div>
        {hint && <p className={shared.hint} role="status">{hint}</p>}
        {away && <button type="button" className={shared.back} onClick={() => scrollRef.current?.playTo(0, 2.6)}>← Back to globe</button>}
        <div className={styles.plan} data-on={phase === "arrived"}>{plan}</div>
        {header}
        <div className={opening.id === "singapore" ? shared.intro : `${shared.intro} ${own.shade}`} data-gone={away} inert={away}>
          <h1 id={titleId} className={shared.title}>Where to next?</h1>
          <p>Drag the globe to look around.</p>
          <button type="button" className={shared.button} onClick={fly} disabled={!live}>Fly to {opening.place}</button>
        </div>
      </div>
    </section>
  );
}
