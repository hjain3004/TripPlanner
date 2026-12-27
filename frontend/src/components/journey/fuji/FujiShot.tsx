"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { attachScroll, type SectionScroll } from "../journey-scroll";
import { PLACES, TALL_WINDOW } from "../stops";
import { isHeld, useFilmCut, useReducedMotion } from "../use-journey-mode";
import shared from "../journey.module.css";
import styles from "../../../themes/fuji.module.css";
import { FUJI_PLACES, TOTAL_SCREENS, TURN_SCREENS } from "./fuji-path";
import type { FujiScene } from "./fuji-scene";

const ALT = "An illustrated spring morning above Fujiyoshida: a red five-storey pagoda among cherry trees in flower, the town and a tree-lined river below, and snow-capped Mount Fuji behind.";
const CARDS = {
  pagoda: { name: "Chureito Pagoda", text: "A five-storey pagoda on a hillside in Fujiyoshida, looking across the town to Mount Fuji.", action: "Add it to the Japan trip", href: "/journey/plan?place=chureito" },
  fuji: { name: "Mount Fuji", text: "Japan's highest mountain, 3,776 metres. The sample trip spends a day at Lake Kawaguchiko, at its foot.", action: "Open the Japan trip", href: "/journey/plan" },
} as const;

/** Test page: the globe, a fall through the clouds, and a glide past the pagoda to Mount Fuji, then on to the planner. */
export function FujiShot({ header }: { header?: ReactNode }) {
  const router = useRouter();
  const sectionRef = useRef<HTMLElement>(null);
  const hostRef = useRef<HTMLDivElement>(null);
  const overlayRef = useRef<HTMLCanvasElement>(null);
  const pinsRef = useRef<HTMLDivElement>(null);
  const placesRef = useRef<HTMLDivElement>(null);
  const cardRef = useRef<HTMLDivElement>(null);
  const openerRef = useRef<HTMLButtonElement | null>(null);
  const sceneRef = useRef<FujiScene | null>(null);
  const scrollRef = useRef<SectionScroll | null>(null);
  const screensRef = useRef(0);
  const reduced = useReducedMotion();
  const cut = useFilmCut();
  const [failed, setFailed] = useState(false);
  const [live, setLive] = useState(false);
  const [held, setHeld] = useState(false);
  const [open, setOpen] = useState<keyof typeof CARDS | null>(null);
  const [phase, setPhase] = useState<"globe" | "selected" | "moving" | "arrived">("globe");
  const quiet = reduced || failed;

  useEffect(() => {
    const section = sectionRef.current, host = hostRef.current, overlay = overlayRef.current, pins = pinsRef.current, places = placesRef.current;
    if (!section || !host || !overlay || !pins || !places || !cut || quiet) return;
    let cancelled = false, scene: FujiScene | null = null;
    const fail = (reason: string) => {
      if (cancelled) return;
      console.warn(`[journey] fuji: showing the still instead (${reason})`);
      setFailed(true);
    };
    const onScreen = new IntersectionObserver(([entry]) => scene?.setVisible(Boolean(entry?.isIntersecting)));
    const resizer = new ResizeObserver(() => scene?.resize());
    void attachScroll(section, (progress) => {
      screensRef.current = progress * TOTAL_SCREENS;
      sceneRef.current?.setScreens(screensRef.current);
    }).then((scroll) => {
      if (cancelled) scroll.detach();
      else scrollRef.current = scroll;
    });
    const start = async () => {
      try {
        const { FujiScene: Scene } = await import("./fuji-scene");
        if (cancelled) return;
        scene = new Scene(host, overlay, Array.from(pins.querySelectorAll("button")), Array.from(places.children) as HTMLElement[], {
          onReady: () => { if (!cancelled) setLive(true); },
          onScreens: (screens) => {
            const next = screens < 0.01 ? "globe" : Math.abs(screens - TURN_SCREENS) < 0.09 ? "selected" : screens > TOTAL_SCREENS - 0.6 ? "arrived" : "moving";
            setPhase(next);
            if (screens < TOTAL_SCREENS - 5) setOpen(null);
          },
          onHold: setHeld,
          onFail: fail,
        }, cut, !isHeld());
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
  }, [cut, quiet]);

  const close = useCallback(() => {
    setOpen(null);
    openerRef.current?.focus({ preventScroll: true });
  }, []);
  useEffect(() => { if (open) cardRef.current?.focus({ preventScroll: true }); }, [open]);
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      if (open) close();
      else scrollRef.current?.playTo(0, 2.6);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [close, open]);

  const fly = () => scrollRef.current?.playTo(TURN_SCREENS / TOTAL_SCREENS, 1.8);
  const away = phase !== "globe";
  const hint = held ? "Loading Mount Fuji" : phase === "selected" ? "Scroll to descend ↓" : null;
  const card = open ? CARDS[open] : null;
  const plan = (
    <>
      <h2>Ready to plan Japan?</h2>
      <p>Open a sample trip from Delhi, 4 to 8 April 2027, with the card to use for each booking. Blossom comes at a slightly different time each year.</p>
      <Link href="/journey/plan" className={shared.cta}>Plan this trip</Link>
    </>
  );

  if (quiet)
    return (
      <section data-testid="journey-fuji" data-mode="quiet" className={shared.shot} aria-labelledby="fuji-title">
        <div className={shared.stage}>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img className={shared.still} src="/journey/fuji/start.webp" alt={ALT} />
          {header}
          <div className={shared.intro}><h1 id="fuji-title" className={shared.title}>Mount Fuji</h1></div>
        </div>
        <div className={styles.quiet}><div className={styles.plan} data-on="true">{plan}</div></div>
      </section>
    );

  return (
    <section
      ref={sectionRef} className={shared.shot} data-mode="shot" data-live={live}
      style={{ "--screens": TOTAL_SCREENS + 1 } as CSSProperties} data-testid="journey-fuji" aria-labelledby="fuji-title"
    >
      <div className={shared.stage}>
        <picture>
          <source media={TALL_WINDOW} srcSet="/journey/globe/orbit-japan.webp" />
          <img className={shared.globePoster} src="/journey/globe/orbit.webp" alt="" fetchPriority="high" />
        </picture>
        <div ref={hostRef} className={shared.canvas} data-live={live} data-orbit={!away} role="img" aria-label={away ? ALT : "A globe turned to Asia"} />
        <canvas ref={overlayRef} className={shared.route} aria-hidden="true" />
        <div ref={pinsRef} className={shared.pins} inert={!live || away} hidden={!live || away}>
          {PLACES.map((place) => {
            const here = place.id === "japan", sub = here ? "Mount Fuji in cherry blossom" : place.sub;
            const elsewhere = place.id === "singapore" ? "/journey/singapore" : null;
            return (
              <button key={place.id} type="button" disabled={!here && !elsewhere} onClick={here ? fly : () => elsewhere && router.push(elsewhere)}
                aria-label={here ? "Fly to Japan" : elsewhere ? `${place.name}, opens its own page` : `${place.name}, ${place.sub}`}>
                <span>{place.name}<small>{elsewhere ? "Marina Bay and the Supertrees" : sub}</small></span>
              </button>
            );
          })}
        </div>
        <div ref={placesRef}>
          {FUJI_PLACES.map((place) => (
            <div key={place.id} className={styles.place}>
              <i className={styles.dot} />
              <button type="button" className={styles.name} aria-expanded={open === place.id}
                onClick={(event) => { openerRef.current = event.currentTarget; setOpen(place.id); }}>
                {CARDS[place.id].name}
              </button>
            </div>
          ))}
        </div>
        {hint && <p className={shared.hint} role="status">{hint}</p>}
        {away && <button type="button" className={shared.back} onClick={() => scrollRef.current?.playTo(0, 2.6)}>← Back to globe</button>}
        <div className={styles.plan} data-on={phase === "arrived" && !card}>{plan}</div>
        {card && (
          <div ref={cardRef} className={styles.card} role="dialog" aria-labelledby="fuji-card" tabIndex={-1}>
            <button type="button" className={styles.close} aria-label="Close" onClick={close}>×</button>
            <h2 id="fuji-card">{card.name}</h2>
            <p>{card.text}</p>
            <Link href={card.href} className={shared.cta}>{card.action}</Link>
          </div>
        )}
        {header}
        <div className={shared.intro} data-gone={away} inert={away}>
          <h1 id="fuji-title" className={shared.title}>Where to next?</h1>
          <p>Drag the globe to look around.</p>
          <button type="button" className={shared.button} onClick={fly} disabled={!live}>Fly to Japan</button>
        </div>
      </div>
    </section>
  );
}
