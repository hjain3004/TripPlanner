"use client";

import { useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { attachScroll, type SectionScroll } from "../journey-scroll";
import { PLACES } from "../stops";
import { isHeld, useFilmCut, useReducedMotion } from "../use-journey-mode";
import styles from "../journey.module.css";
import cards from "../../../themes/fuji.module.css";
import type { SingaporeScene } from "./sg-scene";
import { GLOBE_START, OPENING_SCREENS, SHOT_SCREENS, TURN_SCREENS } from "./sg-timeline";

/** Scrolling after the camera stops, so the card can be read. */
const REST = 0.5;
const TOTAL = OPENING_SCREENS + SHOT_SCREENS + REST;
const STILLS = [
  { src: "/journey/singapore/start.webp", alt: "Marina Bay in early sun: the Merlion, the ArtScience Museum and the three towers of Marina Bay Sands across the water." },
  { src: "/journey/singapore/end.webp", alt: "The raised walkway between the Supertrees at Gardens by the Bay, with ships on the sea behind." },
] as const;

/** Test page: the globe, a fall through the clouds, Marina Bay, and the flight to the Supertree walkway, as one shot. */
export function SingaporeShot({ header }: { header?: ReactNode }) {
  const router = useRouter();
  const sectionRef = useRef<HTMLElement>(null);
  const posterRef = useRef<HTMLImageElement>(null);
  const hostRef = useRef<HTMLDivElement>(null);
  const overlayRef = useRef<HTMLCanvasElement>(null);
  const pinsRef = useRef<HTMLDivElement>(null);
  const sceneRef = useRef<SingaporeScene | null>(null);
  const scrollRef = useRef<SectionScroll | null>(null);
  const progressRef = useRef(GLOBE_START);

  const reduced = useReducedMotion();
  const cut = useFilmCut();
  const [failed, setFailed] = useState(false);
  const [live, setLive] = useState(false);
  const [phase, setPhase] = useState<"globe" | "selected" | "moving" | "arrived">("globe");
  const orbit = phase === "globe";
  const mode = reduced ? "quiet" : failed ? "still" : "shot";

  useEffect(() => {
    const section = sectionRef.current;
    if (!section || mode !== "shot") return;
    let cancelled = false;
    const back = (event: KeyboardEvent) => {
      if (event.key === "Escape") scrollRef.current?.playTo(0, 2.6);
    };
    window.addEventListener("keydown", back);
    void attachScroll(section, (raw) => {
      progressRef.current = Math.min(1, (raw * TOTAL - OPENING_SCREENS) / SHOT_SCREENS);
      sceneRef.current?.setProgress(progressRef.current);
    }).then((scroll) => {
      if (cancelled) scroll.detach();
      else scrollRef.current = scroll;
    });
    return () => {
      cancelled = true;
      window.removeEventListener("keydown", back);
      scrollRef.current?.detach();
      scrollRef.current = null;
    };
  }, [mode]);

  useEffect(() => {
    const section = sectionRef.current, poster = posterRef.current, host = hostRef.current;
    const overlay = overlayRef.current, pins = pinsRef.current;
    if (!section || !poster || !host || !overlay || !pins || !cut || mode !== "shot") return;
    let cancelled = false;
    let scene: SingaporeScene | null = null;
    const fail = (reason: string) => {
      if (cancelled) return;
      console.warn(`[journey] singapore: showing the stills instead (${reason})`);
      setLive(false);
      setFailed(true);
    };
    const onScreen = new IntersectionObserver(([entry]) => scene?.setVisible(Boolean(entry?.isIntersecting)));
    const resizer = new ResizeObserver(() => scene?.resize());
    const start = async () => {
      try {
        await poster.decode().catch(() => {}); // the first still always comes first
        const { SingaporeScene: Scene } = await import("./sg-scene");
        if (cancelled) return;
        scene = new Scene(host, overlay, Array.from(pins.querySelectorAll("button")), {
          onReady: () => {
            if (!cancelled) setLive(true);
          },
          onMove: (progress) => {
            if (cancelled) return;
            const screens = progress * SHOT_SCREENS + OPENING_SCREENS;
            setPhase(
              progress === GLOBE_START ? "globe" : Math.abs(screens - TURN_SCREENS) < 0.09 ? "selected"
                : progress > 1 - 0.15 / SHOT_SCREENS ? "arrived" : "moving");
          },
          onFail: fail,
        }, cut, !isHeld());
        sceneRef.current = scene;
        scene.setProgress(progressRef.current);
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
      scene?.dispose();
      sceneRef.current = null;
      setLive(false);
    };
  }, [mode, cut]);

  const fly = () => scrollRef.current?.playTo(TURN_SCREENS / TOTAL, 1.8);
  const away = mode === "shot" && !orbit;

  return (
    <section
      ref={sectionRef}
      className={styles.shot}
      data-mode={mode}
      data-live={live}
      style={{ "--screens": TOTAL + 1 } as CSSProperties}
      data-testid="journey-singapore"
      aria-labelledby="singapore-title"
    >
      <div className={styles.stage}>
        {mode === "shot" ? (
          <>
            {/* eslint-disable-next-line @next/next/no-img-element -- local poster captured from the opening camera */}
            <img ref={posterRef} className={styles.globePoster} src="/journey/globe/orbit.webp" alt="" fetchPriority="high" />
            <div ref={hostRef} className={styles.canvas} data-live={live} data-orbit={orbit} />
            <canvas ref={overlayRef} className={styles.route} aria-hidden="true" />
            <div ref={pinsRef} className={styles.pins} inert={!live || !orbit} hidden={!live || !orbit}>
              {PLACES.map((place) => {
                const here = place.id === "singapore", ready = here || place.live;
                return (
                  <button
                    key={place.id}
                    type="button"
                    disabled={!ready}
                    onClick={here ? fly : () => router.push("/journey")}
                    aria-label={here ? "Fly to Singapore" : ready ? `${place.name}, opens its own page` : `${place.name}, ${place.sub}`}
                  >
                    <span>
                      {place.name}
                      <small>{here ? "Marina Bay and the Supertrees" : place.sub}</small>
                    </span>
                  </button>
                );
              })}
            </div>
            {phase === "selected" && <p className={styles.hint}>Scroll to descend ↓</p>}
            {!orbit && (
              <button type="button" className={styles.back} onClick={() => scrollRef.current?.playTo(0, 2.6)}>
                ← Back to globe
              </button>
            )}
            <div className={cards.plan} data-on={phase === "arrived"}>
              <h2>Ready to plan Singapore?</h2>
              <p>Add your dates and the cards you hold.</p>
              <Link href="/plan?quick=1&to=SIN" className={styles.cta}>Plan my trip</Link>
            </div>
          </>
        ) : (
          // eslint-disable-next-line @next/next/no-img-element
          <img className={styles.still} src={STILLS[0].src} alt={STILLS[0].alt} />
        )}
        {header}
        <div className={styles.intro} data-gone={away} inert={away}>
          <h1 id="singapore-title" className={styles.title}>{mode === "shot" ? "Where to next?" : "Singapore"}</h1>
          {mode === "shot" && (
            <>
              <p>Drag the globe to look around.</p>
              <button type="button" className={styles.button} onClick={fly} disabled={!live}>Fly to Singapore</button>
            </>
          )}
        </div>
      </div>
      {mode !== "shot" && (
        <div className={styles.stage}>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img className={styles.still} src={STILLS[1].src} alt={STILLS[1].alt} loading="lazy" />
        </div>
      )}
    </section>
  );
}
