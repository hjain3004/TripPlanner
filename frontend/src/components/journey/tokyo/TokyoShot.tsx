"use client";

import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { attachScroll, type SectionScroll } from "../journey-scroll";
import { useReducedMotion } from "../use-journey-mode";
import shared from "../journey.module.css";
import styles from "./tokyo.module.css";
import { TOKYO_PLACES, TOTAL_SCREENS, TURN_SCREENS } from "./tokyo-path";
import type { TokyoScene } from "./tokyo-scene";

const KEY = process.env.NEXT_PUBLIC_GOOGLE_3D_KEY;

/** Test page: the globe, a fall through the clouds, and a flight over Shinjuku that ends in a free look around. */
export function TokyoShot({ header }: { header?: ReactNode }) {
  const sectionRef = useRef<HTMLElement>(null);
  const hostRef = useRef<HTMLDivElement>(null);
  const placesRef = useRef<HTMLUListElement>(null);
  const sceneRef = useRef<TokyoScene | null>(null);
  const scrollRef = useRef<SectionScroll | null>(null);
  const screensRef = useRef(0);
  const reduced = useReducedMotion();
  const [failed, setFailed] = useState(false);
  const [live, setLive] = useState(false);
  const [held, setHeld] = useState(false);
  const [credits, setCredits] = useState("");
  const [standIn, setStandIn] = useState(!KEY);
  const [phase, setPhase] = useState<"globe" | "selected" | "moving" | "arrived">("globe");
  const quiet = reduced || failed;

  useEffect(() => {
    const section = sectionRef.current, host = hostRef.current, places = placesRef.current;
    if (!section || !host || !places || quiet) return;
    let cancelled = false, scene: TokyoScene | null = null;
    const fail = (reason: string) => {
      if (cancelled) return;
      console.warn(`[journey] tokyo: showing the globe picture instead (${reason})`);
      setFailed(true);
    };
    const back = (event: KeyboardEvent) => { if (event.key === "Escape") scrollRef.current?.playTo(0, 2.6); };
    const onScreen = new IntersectionObserver(([entry]) => scene?.setVisible(Boolean(entry?.isIntersecting)));
    const resizer = new ResizeObserver(() => scene?.resize());
    window.addEventListener("keydown", back);
    void attachScroll(section, (progress) => {
      screensRef.current = progress * TOTAL_SCREENS;
      sceneRef.current?.setScreens(screensRef.current);
    }).then((scroll) => {
      if (cancelled) scroll.detach();
      else scrollRef.current = scroll;
    });
    const start = async () => {
      try {
        const { TokyoScene: Scene } = await import("./tokyo-scene");
        if (cancelled) return;
        scene = new Scene(host, Array.from(places.children) as HTMLElement[], KEY, {
          onReady: () => { if (!cancelled) setLive(true); },
          onScreens: (screens) => setPhase(
            screens < 0.01 ? "globe" : Math.abs(screens - TURN_SCREENS) < 0.09 ? "selected" : screens > TOTAL_SCREENS - 0.03 ? "arrived" : "moving",
          ),
          onHold: setHeld,
          onCredits: setCredits,
          onStandIn: (reason) => { console.warn(`[journey] tokyo: ${reason}`); setStandIn(true); },
          onFail: fail,
        });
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
      window.removeEventListener("keydown", back);
      onScreen.disconnect();
      resizer.disconnect();
      scrollRef.current?.detach();
      scrollRef.current = null;
      scene?.dispose();
      sceneRef.current = null;
      setLive(false);
    };
  }, [quiet]);

  const fly = () => scrollRef.current?.playTo(TURN_SCREENS / TOTAL_SCREENS, 1.8);
  const away = phase !== "globe";
  const hint = held ? "Loading the city" : phase === "selected" ? "Scroll to descend ↓" : phase === "arrived" ? "Drag to look around" : null;

  return (
    <section
      ref={sectionRef}
      className={shared.shot}
      data-mode={quiet ? "quiet" : "shot"}
      data-live={live}
      style={{ "--screens": TOTAL_SCREENS + 1 } as CSSProperties}
      data-testid="journey-tokyo"
      aria-labelledby="tokyo-title"
    >
      <div className={shared.stage}>
        {/* eslint-disable-next-line @next/next/no-img-element -- local poster captured from the opening camera */}
        <img className={shared.globePoster} src="/journey/globe/orbit.webp" alt="" fetchPriority="high" />
        {!quiet && (
          <>
            <div ref={hostRef} className={`${shared.canvas} ${styles.canvas}`} data-live={live} data-look={phase === "arrived"} />
            <ul ref={placesRef} className={styles.places} role="list">
              {TOKYO_PLACES.map((place) => (
                <li key={place.id} className={styles.place}><i className={styles.dot} /><span className={styles.label}>{place.name}<small>{place.sub}</small></span></li>
              ))}
            </ul>
            {hint && <p className={shared.hint} role="status">{hint}</p>}
            {away && (
              <button type="button" className={shared.back} onClick={() => scrollRef.current?.playTo(0, 2.6)}>← Back to globe</button>
            )}
            {away && (credits || standIn) && (
              <p className={styles.credits}>{credits ? <><b translate="no">Google Maps</b><br />{credits}</> : "Test shapes, not the real city"}</p>
            )}
          </>
        )}
        {header}
        <div className={shared.intro} data-gone={away} inert={away}>
          <h1 id="tokyo-title" className={shared.title}>{quiet ? "Tokyo" : "Where to next?"}</h1>
          {!quiet && <button type="button" className={shared.button} onClick={fly} disabled={!live}>Fly to Tokyo</button>}
        </div>
      </div>
    </section>
  );
}
