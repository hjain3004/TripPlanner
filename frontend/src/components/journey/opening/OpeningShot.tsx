"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { flushSync } from "react-dom";
import { attachScroll, type SectionScroll } from "../journey-scroll";
import { ASIA, PLACES, TALL_WINDOW } from "../stops";
import { isHeld, useFilmCut, useReducedMotion } from "../use-journey-mode";
import shared from "../journey.module.css";
import styles from "../../../themes/fuji.module.css";
import own from "./opening.module.css";
import { holdLastPicture, lastPicture } from "./last-picture";
import { TURN_SCREENS, totalScreens } from "./opening-path";
import type { OpeningScene } from "./opening-scene";
import { EXPLORE, OPENINGS, globeStill, homeOf, type Opening } from "./openings";

const SCROLL_KEYS = new Set(["ArrowUp", "ArrowDown", "PageUp", "PageDown", "Home", "End", " "]);

const find = (id: string): Opening => {
  const opening = OPENINGS.find((candidate) => candidate.id === id);
  if (!opening) throw new Error(`No opening called ${id}`);
  return opening;
};
/** The globe stays behind while a place with a page of its own opens, on the same globe. Without it the screen turns white in between. */
const holdGlobe = () => holdLastPicture({ src: "/journey/globe/orbit.webp", objectPosition: "50% 50%" });
const lengthOf = ({ city, cuts, screens }: Opening) => totalScreens(city ? city.screens : cuts && screens);

/** Only for this site's own address; Google checks it. Without it every place shows its film. */
const CITY_KEY = process.env.NEXT_PUBLIC_GOOGLE_3D_KEY;
const withoutCity = (opening: Opening): Opening => (opening.city ? { ...opening, city: undefined } : opening);

/**
 * The globe, a fall through the clouds, a destination's film, and the way into the planner.
 * With an `id` it is about that one destination in `OPENINGS`; without one, the visitor chooses from `EXPLORE`.
 */
export function OpeningShot({ id, header }: { id?: string; header?: ReactNode }) {
  const many = id === undefined;
  const wanted = useFilmCut();
  const [cityFailed, setCityFailed] = useState(false);
  // The live city downloads a lot and wants a good graphics card, so phones and slow lines get the film.
  const live3d = Boolean(CITY_KEY) && wanted === "full";
  const openings = useMemo(() => (id === undefined ? EXPLORE.ids : [id]).map(find).map((place) => (live3d ? place : withoutCity(place))), [id, live3d]);
  const [chosenId, setChosenId] = useState(id);
  const chosen = openings.find((candidate) => candidate.id === chosenId) ?? withoutCity(find(id ?? EXPLORE.ids[0] ?? ""));
  const opening = useMemo(() => (cityFailed ? withoutCity(chosen) : chosen), [chosen, cityFailed]);
  const { cuts } = opening;
  /** Null until a place is chosen: there is nothing to scroll to yet. */
  const tripRef = useRef<Opening | null>(id === undefined ? null : opening);
  const total = chosenId === undefined ? 0 : lengthOf(opening);
  const sectionRef = useRef<HTMLElement>(null);
  const hostRef = useRef<HTMLDivElement>(null);
  const overlayRef = useRef<HTMLCanvasElement>(null);
  const pinsRef = useRef<HTMLDivElement>(null);
  const namesRef = useRef<HTMLDivElement>(null);
  const cardRef = useRef<HTMLDivElement>(null);
  const flyRef = useRef<HTMLButtonElement>(null);
  const returningRef = useRef(false);
  const sceneRef = useRef<OpeningScene | null>(null);
  const scrollRef = useRef<SectionScroll | null>(null);
  const screensRef = useRef(0);
  const reduced = useReducedMotion();
  const cutName = wanted && (openings.some((candidate) => candidate.cuts?.[wanted]) ? wanted : "full");
  const [failed, setFailed] = useState(false);
  const [live, setLive] = useState(false);
  const [held, setHeld] = useState<number | null>(null);
  const [flying, setFlying] = useState(false);
  const [credits, setCredits] = useState("");
  const [phase, setPhase] = useState<"globe" | "selected" | "moving" | "arrived">("globe");
  const quiet = reduced || failed;
  // Destinations come first. Around a single one, the other pins only show where else the globe could go.
  const places = useMemo(() => [
    ...openings.map((place) => ({ ...place, name: place.place })),
    ...(many ? EXPLORE.elsewhere.map((place) => ({ ...place, name: place.place }))
      : PLACES.filter((place) => openings.every(({ lat, lon }) => Math.hypot(place.lat - lat, place.lon - lon) > 3))), // not two pins on one spot
  ], [many, openings]);

  useEffect(() => {
    const section = sectionRef.current, host = hostRef.current, overlay = overlayRef.current, pins = pinsRef.current;
    const first = tripRef.current && (openings.find((candidate) => candidate.id === tripRef.current?.id) ?? tripRef.current) || openings[0];
    if (tripRef.current && first) tripRef.current = first;
    if (!section || !host || !overlay || !pins || !cutName || !first || quiet) return;
    let cancelled = false, scene: OpeningScene | null = null;
    const fail = (reason: string) => {
      if (cancelled) return;
      console.warn(`[journey] ${(tripRef.current ?? first).id}: showing the still instead (${reason})`);
      setFailed(true);
    };
    const onScreen = new IntersectionObserver(([entry]) => scene?.setVisible(Boolean(entry?.isIntersecting)));
    const resizer = new ResizeObserver(() => scene?.resize());
    void attachScroll(section, (progress) => {
      screensRef.current = tripRef.current ? progress * lengthOf(tripRef.current) : 0;
      sceneRef.current?.setScreens(screensRef.current);
    }).then((scroll) => {
      if (cancelled) scroll.detach();
      else scrollRef.current = scroll;
    }, () => fail("scrolling unavailable"));
    const start = async () => {
      try {
        const { OpeningScene: Scene } = await import("./opening-scene");
        if (cancelled) return;
        const buttons = Array.from(pins.querySelectorAll<HTMLElement>("[data-pin]"));
        scene = new Scene(host, overlay, buttons, places, first, first.cuts && (first.cuts[cutName] ?? first.cuts.full), many && !window.matchMedia(TALL_WINDOW).matches ? ASIA : homeOf(many ? openings[0] ?? first : first), many, {
          onReady: () => { if (!cancelled) setLive(true); },
          onScreens: (screens) => setPhase(
            screens < 0.01 ? "globe" : Math.abs(screens - TURN_SCREENS) < 0.09 ? "selected"
              : screens > lengthOf(tripRef.current ?? first) - 0.6 ? "arrived" : "moving"),
          onHold: setHeld,
          onFlight: (screens, done) => {
            scrollRef.current?.jumpTo(screens / lengthOf(tripRef.current ?? first));
            if (done) setFlying(false);
          },
          onFail: fail,
          onCredits: setCredits,
          onCityFail: (reason) => {
            const trip = tripRef.current;
            if (cancelled || !trip?.city || !scene) return;
            console.warn(`[journey] ${trip.id}: showing the film instead (${reason})`);
            const film = (tripRef.current = withoutCity(trip));
            flushSync(() => setCityFailed(true));
            scrollRef.current?.refresh();
            scene.choose(film, film.cuts && (film.cuts[cutName] ?? film.cuts.full));
          },
        }, !isHeld(), CITY_KEY ? { key: CITY_KEY, names: () => Array.from(namesRef.current?.children ?? []) as HTMLElement[] } : null);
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
      setFlying(false);
      setHeld(null);
      setCredits("");
      setCityFailed(false);
    };
  }, [cutName, many, openings, places, quiet]);

  const takeOver = useCallback(() => {
    sceneRef.current?.stopFlight();
    setFlying(false);
  }, []);
  const back = useCallback(() => {
    takeOver();
    returningRef.current = true;
    sceneRef.current?.leave();
    scrollRef.current?.playTo(0, tripRef.current?.city ? 3.4 : 2.6);
  }, [takeOver]);
  const fly = (to: Opening) => {
    const scroll = scrollRef.current, scene = sceneRef.current;
    if (!scroll || !scene || !cutName) return;
    returningRef.current = false;
    if (to.id !== tripRef.current?.id) {
      tripRef.current = to;
      flushSync(() => { setChosenId(to.id); setCityFailed(false); setCredits(""); }); // each film has its own length, and so has the page
      scroll.refresh();
      scene.choose(to, to.cuts && (to.cuts[cutName] ?? to.cuts.full));
    }
    setFlying(true);
    scene.fly();
  };

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") back();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [back]);

  // Any scrolling by hand takes over from the flight, from the very spot it has reached.
  useEffect(() => {
    if (!flying) return;
    const listening = new AbortController(), options = { passive: true, signal: listening.signal };
    const onScrollbar = (event: PointerEvent) => {
      if (event.clientX >= document.documentElement.clientWidth) takeOver();
    };
    window.addEventListener("wheel", takeOver, options);
    window.addEventListener("touchstart", takeOver, options);
    window.addEventListener("pointerdown", onScrollbar, options);
    window.addEventListener("keydown", (event) => {
      if (SCROLL_KEYS.has(event.key)) takeOver();
    }, options);
    return () => listening.abort();
  }, [flying, takeOver]);

  // The button that started the flight is gone, so the keyboard goes on from the card as soon as it shows.
  useEffect(() => {
    if (flying && phase === "arrived" && document.activeElement === document.body) cardRef.current?.focus({ preventScroll: true });
  }, [flying, phase]);

  const away = phase !== "globe";
  // "Back to globe" is gone once the globe is there, so the keyboard goes on from the place just visited.
  useEffect(() => {
    if (away || !returningRef.current) return;
    returningRef.current = false;
    if (document.activeElement === document.body) flyRef.current?.focus({ preventScroll: true });
  }, [away]);

  const hint = held !== null ? `Loading ${opening.place}` : phase === "selected" && !flying ? "Scroll to descend ↓" : null;
  const last = cutName && !opening.city ? (cuts?.[cutName] ?? cuts?.full)?.last : undefined;
  const titleId = `${id ?? "explore"}-title`;
  const planFor = ({ city, cuts: film, end }: Opening) => (
    <>
      {!film && !city && <p className={own.label}>Film to come</p>}
      <h2>{end.title}</h2>
      <p>{end.text}</p>
      <Link href={end.href} className={shared.cta} onClick={() => cutName && !quiet && !city && holdLastPicture(lastPicture(opening, cutName))}>{end.action}</Link>
    </>
  );

  if (quiet && many)
    return (
      <section data-testid="journey-opening" data-mode="quiet" className={own.gallery} aria-labelledby={titleId}>
        {header}
        <h1 id={titleId} className={shared.title}>Where to next?</h1>
        <p>The travel planner that knows your credit cards.</p>
        <ul>
          {EXPLORE.elsewhere.map((place) => (
            <li key={place.id}>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={place.poster} alt={place.alt} loading="lazy" />
              <h2>{place.place}</h2>
              <p>{place.sub}</p>
              <Link href={place.href} className={shared.cta}>Open {place.place}</Link>
            </li>
          ))}
          {openings.map((place) => (
            <li key={place.id}>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={(place.cuts?.light ?? place.cuts?.full)?.poster} alt={place.alt} loading="lazy" />
              {planFor(place)}
            </li>
          ))}
        </ul>
      </section>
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
        <div className={styles.quiet}><div className={styles.plan} data-on="true">{planFor(opening)}</div></div>
      </section>
    );

  const globeLabel = many ? "A globe with pins for the places in the list" : `A globe turned to ${opening.place}`;
  return (
    <section
      ref={sectionRef} className={shared.shot} data-mode="shot" data-live={live}
      style={{ "--screens": total + 1 } as CSSProperties} data-testid="journey-opening" aria-labelledby={titleId}
    >
      <div className={`${shared.stage} ${own.fit}`}>
        <picture>
          {many && openings[0] && <source media={TALL_WINDOW} srcSet={globeStill(openings[0])} />}
          <img className={shared.globePoster} src={many ? "/journey/globe/orbit.webp" : globeStill(opening)} alt="" fetchPriority="high" />
        </picture>
        <div ref={hostRef} className={`${shared.canvas} ${own.layers}`} data-live={live} data-orbit={!away || (Boolean(opening.city) && phase === "arrived")} role="img" aria-label={away ? opening.alt : globeLabel} />
        <canvas ref={overlayRef} className={shared.route} aria-hidden="true" />
        {opening.city && (
          <>
            {/* The names in the picture are for the pointer; the list below them says the same. */}
            <div key={opening.id} ref={namesRef} className={own.names} aria-hidden="true">
              {opening.city.places.map((place) => <button key={place.id} type="button" tabIndex={-1} onClick={() => sceneRef.current?.visit(place.id)}>{place.name}<small>{place.sub}</small></button>)}
            </div>
            <div className={own.around} data-on={phase === "arrived"} inert={phase !== "arrived"}>
              <p>Drag to look around. Scroll or use the arrow keys to fly.</p>
              <ul className={own.goTo} aria-label={`Fly on over ${opening.place}`}>
                {opening.city.places.map((place) => <li key={place.id}><button type="button" onClick={() => sceneRef.current?.visit(place.id)}>{place.name}</button></li>)}
              </ul>
            </div>
            {away && credits && <p className={own.credits}><b translate="no">Google Maps</b><span>{credits}. Sky and water drawn by Cardinerary.</span></p>}
          </>
        )}
        {/* With many places the list says the same as the pins, so only the pointer needs them. */}
        <div ref={pinsRef} className={many ? `${shared.pins} ${own.manyPins}` : shared.pins} inert={!live || away} hidden={!live || away} aria-hidden={many || undefined}>
          {places.map((place) => {
            const to = openings.find((candidate) => candidate.id === place.id), href = "href" in place ? place.href : undefined;
            const label = <span>{place.name}{(to || href) && <small>{place.sub}</small>}</span>;
            return href
              ? <Link key={place.id} href={href} data-pin tabIndex={-1} prefetch={false} draggable={false} onClick={holdGlobe}>{label}</Link>
              : <button key={place.id} type="button" data-pin tabIndex={many ? -1 : undefined} disabled={!to} onClick={() => to && fly(to)} aria-label={to ? `Fly to ${place.name}` : place.name}>{label}</button>;
          })}
        </div>
        {hint && <p className={shared.hint} role="status">{hint}{held !== null && <span aria-hidden="true"> {Math.round(held * 100)}%</span>}</p>}
        {away && <button type="button" className={shared.back} onClick={back}>← Back to globe</button>}
        <div ref={cardRef} tabIndex={-1} className={`${styles.plan} ${own.card}`} data-on={phase === "arrived"}>
          {planFor(opening)}
          {/* Fetched on the way, so the planner can open on it. */}
          {/* eslint-disable-next-line @next/next/no-img-element */}
          {away && last && <img src={last} alt="" hidden />}
        </div>
        {header}
        <div className={opening.id === "singapore" ? shared.intro : `${shared.intro} ${own.shade} ${many ? own.wide : ""}`} data-gone={away} inert={away}>
          <h1 id={titleId} className={shared.title}>Where to next?</h1>
          <p>{many ? "The travel planner that knows your credit cards. Pick a place and fly there." : "Drag the globe to look around."}</p>
          {many ? (
            <ul className={own.list}>
              {EXPLORE.elsewhere.map((place) => <li key={place.id}><Link href={place.href} prefetch={false} onClick={holdGlobe} aria-label={`Open ${place.place}: ${place.sub}`}>{place.place}</Link></li>)}
              {openings.map((place) => (
                <li key={place.id}>
                  <button ref={place.id === chosenId ? flyRef : undefined} type="button" onClick={() => fly(place)} disabled={!live} aria-label={`Fly to ${place.place}: ${place.sub}`}>{place.place}</button>
                </li>
              ))}
            </ul>
          ) : <button ref={flyRef} type="button" className={shared.button} onClick={() => fly(opening)} disabled={!live}>Fly to {opening.place}</button>}
        </div>
      </div>
    </section>
  );
}
