"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore, type CSSProperties, type MouseEvent } from "react";
import { flushSync } from "react-dom";
import { JourneyBar } from "../JourneyBar";
import { attachScroll, type SectionScroll } from "../journey-scroll";
import { isHeld, useFilmCut, useReducedMotion } from "../use-journey-mode";
import { holdLastPicture } from "../opening/last-picture";
import { REST, windowScreens } from "../opening/opening-path";
import { OpeningShot } from "../opening/OpeningShot";
import type { CabinState, OpeningScene } from "../opening/opening-scene";
import { EXPLORE, OPENINGS, type Opening } from "../opening/openings";
import around from "../opening/opening.module.css";
import shared from "../journey.module.css";
import { LONDON_FROM_WINDOW } from "../city/london-window";
import { CabinSound } from "./cabin-sound";
import { CABIN_ARRIVAL, CABIN_PICTURE } from "./cabin-picture";
import styles from "../../../themes/cabin.module.css";

const CITY_KEY = process.env.NEXT_PUBLIC_GOOGLE_3D_KEY;
const ID = "london-live";
const SCROLL_KEYS = new Set(["ArrowUp", "ArrowDown", "PageUp", "PageDown", "Home", "End", " "]);

/** The list on the wall. Only London flies from this seat so far; the others open the page they have today. */
const CITIES = ["japan", "singapore-sunrise", "new-york", "san-francisco", "fuji-rise", "vienna", "milan", "lake-como", "lauterbrunnen", ID, "dubai", "munich"].flatMap((id) => {
  const place = EXPLORE.elsewhere.find((candidate) => candidate.id === id) ?? OPENINGS.find((candidate) => candidate.id === id);
  if (!place) return [];
  return [{ id, name: place.place, lat: place.lat, lon: place.lon, href: id === ID ? null : "href" in place ? place.href : `/journey/to/${id}` }];
});
const [LONDON_HERE] = CITIES.filter(({ id }) => id === ID);

/** The words need room beside the window. */
const roomy = () => innerWidth >= 1100 && innerWidth / innerHeight >= 1.4 && innerWidth / innerHeight <= 2.4;
const onResize = (notify: () => void) => {
  window.addEventListener("resize", notify);
  return () => window.removeEventListener("resize", notify);
};

/** London seen from a plane seat: out through the window, over the live city, and back into the seat. Without room or 3D, the opening as it was. */
export function WindowShot() {
  const room = useSyncExternalStore(onResize, roomy, () => true), cut = useFilmCut(), reduced = useReducedMotion();
  const [failed, setFailed] = useState(false);
  const onFail = useCallback((reason: string) => {
    console.warn(`[journey] cabin: showing the opening without it (${reason})`);
    setFailed(true);
  }, []);
  if (failed || reduced || !room || (cut !== null && cut !== "full")) return <OpeningShot id={ID} header={<JourneyBar />} />;
  return <Cabin onFail={onFail} />;
}

/** `framed`: the window is still in the view, and not only past its edges. `out`: nothing of it is left. */
type View = { home: boolean; inSeat: boolean; framed: boolean; out: boolean; climbing: boolean; roaming: boolean; loose: boolean; landed: boolean; over: boolean; chapter: string | null };
const FIRST: View = { home: false, inSeat: true, framed: true, out: false, climbing: false, roaming: false, loose: false, landed: false, over: false, chapter: null };

const lengthOf = ({ city, cuts, screens }: Opening) => windowScreens(city ? city.screens : cuts && screens);
const withoutCity = (opening: Opening): Opening => ({ ...opening, city: undefined });

function Cabin({ onFail }: { onFail: (reason: string) => void }) {
  const [opening, setOpening] = useState<Opening>(() => {
    const london = OPENINGS.find(({ id }) => id === ID);
    if (!london) throw new Error("No London");
    return CITY_KEY ? { ...london, city: LONDON_FROM_WINDOW } : withoutCity(london);
  });
  const router = useRouter();
  const tripRef = useRef(opening);
  const sectionRef = useRef<HTMLElement>(null);
  const outsideRef = useRef<HTMLDivElement>(null);
  const frameRef = useRef<HTMLDivElement>(null);
  const overlayRef = useRef<HTMLCanvasElement>(null);
  const wallRef = useRef<HTMLDivElement>(null);
  const storyRef = useRef<HTMLDivElement>(null);
  const namesRef = useRef<HTMLDivElement>(null);
  const countRef = useRef<HTMLParagraphElement>(null);
  const cardRef = useRef<HTMLDivElement>(null);
  const sceneRef = useRef<OpeningScene | null>(null);
  const scrollRef = useRef<SectionScroll | null>(null);
  const soundRef = useRef<CabinSound | null>(null);
  const leavingRef = useRef(false);
  const [live, setLive] = useState(false);
  const [open, setOpen] = useState(false);
  const [view, setView] = useState(FIRST);
  const [flying, setFlying] = useState(false);
  const [held, setHeld] = useState<number | null>(null);
  const [credits, setCredits] = useState("");
  const [pointed, setPointed] = useState(ID);
  const [sound, setSound] = useState(false);
  const { city, end, place, alt } = opening, chapters = city?.chapters ?? [];
  const seated = view.home && view.inSeat && !view.roaming, away = !view.inSeat, theirs = view.loose || (view.roaming && view.out);

  useEffect(() => {
    const section = sectionRef.current, outside = outsideRef.current, frame = frameRef.current, overlay = overlayRef.current;
    if (!section || !outside || !frame || !overlay) return;
    const first = tripRef.current;
    let cancelled = false, opened = false, scene: OpeningScene | null = null, seen = "";
    const fail = (reason: string) => { if (!cancelled) onFail(reason); };
    const onCabin = ({ wall, push, home, climb, flight, roaming, loose, landed }: CabinState) => {
      const words = wallRef.current?.style;
      if (words) {
        words.visibility = wall === null ? "hidden" : "visible";
        if (wall) words.transform = `translate(${wall.x.toFixed(2)}px, ${wall.y.toFixed(2)}px) scale(${wall.scale.toFixed(4)})`;
      }
      storyRef.current?.style.setProperty("--flight", String(flight ?? 0));
      soundRef.current?.set(push);
      const chapter = flight === null ? null : first.city?.chapters?.find(({ from, to }) => flight >= from && (flight < to || to > 0.9999))?.id ?? null;
      const next: View = { home, inSeat: push < 0.015, framed: push < 0.45, out: push > 0.99, climbing: climb > 0, roaming, loose, landed, over: flight !== null && !loose, chapter };
      const key = Object.values(next).join();
      if (key === seen) return;
      seen = key;
      setView(next);
    };
    // The number on the shade goes towards what has arrived and creeps on a little while it waits.
    let arrived = 0, shown = 0, counting = 0;
    const count = () => {
      shown += (Math.min(100, arrived + 14) - shown) * (arrived >= 100 ? 0.2 : 0.045);
      if (countRef.current) countRef.current.textContent = String(Math.min(100, Math.round(shown)));
      if (shown < 99.5) counting = requestAnimationFrame(count);
    };
    count();
    // Another window height makes the page longer or shorter, so the same scroll position would be another moment of the flight.
    let at = 0, settling = 0;
    const onResized = () => {
      clearTimeout(settling);
      settling = window.setTimeout(() => {
        const scroll = scrollRef.current;
        scroll?.refresh();
        settling = 0;
        scroll?.jumpTo(at / lengthOf(tripRef.current));
      }, 260);
    };
    window.addEventListener("resize", onResized);
    const onScreen = new IntersectionObserver(([entry]) => scene?.setVisible(Boolean(entry?.isIntersecting)));
    const resizer = new ResizeObserver(() => scene?.resize());
    void attachScroll(section, (progress) => {
      // Behind the closed shade nothing moves yet, wherever the browser has put the page.
      if (opened && !settling) sceneRef.current?.setScreens((at = progress * lengthOf(tripRef.current)));
    }).then((scroll) => {
      if (cancelled) scroll.detach();
      else scrollRef.current = scroll;
    }, () => fail("scrolling unavailable"));
    const start = async () => {
      try {
        const [{ CabinScene }, { OpeningScene: Scene }] = await Promise.all([import("./cabin-scene"), import("../opening/opening-scene")]);
        if (cancelled) return;
        const cabin = new CabinScene(frame, fail);
        scene = new Scene(outside, overlay, [], [], first, first.cuts && first.cuts.full, first, false, {
          onReady: () => {},
          onScreens: () => {},
          onHold: setHeld,
          onFlight: (screens, done) => {
            scrollRef.current?.jumpTo(screens / lengthOf(tripRef.current));
            if (done) setFlying(false);
          },
          onFail: fail,
          onCredits: setCredits,
          onCabin,
          onCityFail: (reason) => {
            const trip = tripRef.current;
            if (cancelled || !trip.city || !scene) return;
            console.warn(`[journey] ${trip.id}: showing the film instead (${reason})`);
            const film = (tripRef.current = withoutCity(trip));
            flushSync(() => setOpening(film));
            scrollRef.current?.refresh();
            scene.choose(film, film.cuts && film.cuts.full);
          },
        }, !isHeld(), CITY_KEY ? { key: CITY_KEY, names: () => Array.from(namesRef.current?.children ?? []) as HTMLElement[] } : null, cabin);
        sceneRef.current = scene;
        onScreen.observe(section);
        resizer.observe(outside);
        await Promise.all([cabin.load().then(() => { arrived += 35; }), scene.load().then(() => { arrived += 65; })]);
        if (cancelled) return;
        // Two frames, so that the cabin is drawn before its picture goes.
        await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
        if (cancelled) return;
        setLive(true);
        await new Promise((resolve) => setTimeout(resolve, 450)); // time to read the 100
        if (cancelled) return;
        scrollRef.current?.jumpTo(0);
        opened = true;
        setOpen(true);
        void scene.setShade(false);
      } catch (error) {
        fail(error instanceof Error ? error.message : "3D unavailable");
      }
    };
    void start();
    return () => {
      cancelled = true;
      cancelAnimationFrame(counting);
      clearTimeout(settling);
      window.removeEventListener("resize", onResized);
      onScreen.disconnect();
      resizer.disconnect();
      scrollRef.current?.detach();
      scrollRef.current = null;
      scene?.dispose();
      sceneRef.current = null;
    };
  }, [onFail]);

  useEffect(() => () => soundRef.current?.dispose(), []);

  const takeOver = useCallback(() => {
    sceneRef.current?.stopFlight();
    setFlying(false);
  }, []);

  /** From the city straight up to the seat; before the city shows, back to where the trip began. */
  const back = useCallback(() => {
    const scene = sceneRef.current, scroll = scrollRef.current;
    if (!scene || !scroll || (view.roaming ? !view.out : view.inSeat || view.climbing)) return;
    takeOver();
    if (scene.toSeat()) return;
    // A film has no way up to the seat but its own end.
    const film = tripRef.current.city ? null : tripRef.current;
    if (film && view.home) scroll.playTo((lengthOf(film) - REST) / lengthOf(film), 5);
    else scroll.playTo(0, 3);
  }, [takeOver, view]);

  const setOff = () => {
    const scene = sceneRef.current;
    if (!scene || !scrollRef.current) return;
    setFlying(true);
    scene.fly();
  };
  const toLondon = async () => {
    const scene = sceneRef.current;
    if (!scene || leavingRef.current || !LONDON_HERE) return;
    look(LONDON_HERE);
    if (!view.home) {
      setOff();
      return;
    }
    // Already there: the same trip once more, from the first seat. Nobody sees the change behind the closed shade.
    leavingRef.current = true;
    await scene.setShade(true);
    scene.restart();
    scrollRef.current?.jumpTo(0);
    await scene.setShade(false);
    leavingRef.current = false;
    setOff();
  };
  /** Shuts the shade, then opens the next page. */
  const leave = async (event: MouseEvent, href: string, hold: boolean) => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return; // a new tab
    event.preventDefault();
    const scene = sceneRef.current;
    if (leavingRef.current) return;
    leavingRef.current = true;
    await scene?.setShade(true);
    if (hold) holdLastPicture(CABIN_PICTURE);
    router.push(href);
  };
  const look = ({ id, lat, lon }: { id: string; lat: number; lon: number }) => {
    if (view.home) return;
    setPointed(id);
    sceneRef.current?.look({ lat, lon });
  };
  const toggleSound = () => {
    soundRef.current ??= new CabinSound();
    soundRef.current.setOn(!sound);
    setSound(!sound);
  };

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => { if (event.key === "Escape") back(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [back]);

  // Any scrolling by hand takes over from the flight, from the very spot it has reached.
  useEffect(() => {
    if (!flying) return;
    const listening = new AbortController(), options = { passive: true, signal: listening.signal };
    window.addEventListener("wheel", takeOver, options);
    window.addEventListener("pointerdown", (event) => { if (event.clientX >= document.documentElement.clientWidth) takeOver(); }, options);
    window.addEventListener("keydown", (event) => {
      if (SCROLL_KEYS.has(event.key) && !(event.target instanceof HTMLButtonElement)) takeOver();
    }, options);
    return () => listening.abort();
  }, [flying, takeOver]);

  // The button that started the flight is gone, so the keyboard goes on from the card.
  useEffect(() => {
    if (seated && document.activeElement === document.body) cardRef.current?.focus({ preventScroll: true });
  }, [seated]);

  const soundButton = (look: string | undefined) => <button type="button" className={look} aria-pressed={sound} onClick={toggleSound}>{sound ? "Sound off" : "Sound"}</button>;
  const planHref = end.href.replace(/([?&]from=)[\w-]+/, `$1${CABIN_ARRIVAL}`);
  const owners = <><b translate="no">Google Maps</b><span>{credits}. Sky, water and cabin drawn by Cardinerary.</span></>;

  return (
    <section ref={sectionRef} className={shared.shot} data-mode="shot" data-live={live} style={{ "--screens": lengthOf(opening) + 1 } as CSSProperties} data-testid="journey-window" aria-label="Fly to London from a plane window">
      <div className={`${shared.stage} ${styles.cabin}`}>
        <div ref={outsideRef} className={styles.outside} data-free={theirs || view.over} role="img" aria-label={away || view.home ? alt : "The Earth through a plane window"} />
        {/* The globe takes its size and sky from its label layer, which stays empty here. */}
        <canvas ref={overlayRef} className={styles.labels} aria-hidden="true" />
        <div ref={frameRef} className={styles.frame} />
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img className={styles.first} src={CABIN_PICTURE.src} alt="" fetchPriority="high" data-gone={live} />
        <p ref={countRef} className={styles.count} data-gone={open} aria-hidden="true">0</p>

        <div ref={wallRef} className={styles.wall} inert={away || view.roaming}>
          <header className={styles.header}>
            <Link href="/" prefetch={false}>Cardinerary</Link>
            <nav aria-label="Cardinerary">
              <Link href="/globe">All places</Link>
              <Link href="/how-it-works">How it works</Link>
              <Link href="/trips">Your trips</Link>
              <Link href="/plan">Plan a trip</Link>
            </nav>
          </header>
          {view.home ? (
            <div ref={cardRef} tabIndex={-1} className={styles.left}>
              <h1>{place}</h1>
              <h2>{end.title}</h2>
              <p>{end.text}</p>
              <Link className={styles.plan} href={planHref} onClick={(event) => void leave(event, planHref, true)}>{end.action}</Link>
              {city && <button type="button" className={styles.around} onClick={() => { takeOver(); sceneRef.current?.roam(); }}>Fly around {place}</button>}
            </div>
          ) : (
            <div className={styles.left}>
              <h1>Where to next?</h1>
              <p>The travel planner that knows your credit cards.</p>
            </div>
          )}
          <ul className={styles.list} aria-label="Places">
            {CITIES.map((to) => (
              <li key={to.id}>
                {to.href === null
                  ? <button type="button" aria-current={(view.home ? ID : pointed) === to.id} disabled={!open} onPointerEnter={() => look(to)} onFocus={() => look(to)} onClick={() => void toLondon()}>{to.name}</button>
                  : <Link href={to.href} prefetch={false} aria-current={!view.home && pointed === to.id} onPointerEnter={() => look(to)} onFocus={() => look(to)} onClick={(event) => void leave(event, to.href ?? "/", true)}>{to.name}</Link>}
              </li>
            ))}
          </ul>
          {soundButton(styles.sound)}
        </div>

        <div className={styles.air}>
          <div className={styles.controls} data-on={view.roaming ? view.out : !view.framed && !view.climbing}>
            <button type="button" className={styles.pill} onClick={back}>Back to your seat</button>
            {view.loose && !view.landed && <button type="button" className={styles.pill} onClick={() => { setFlying(true); sceneRef.current?.goOn(); }}>Continue the flight</button>}
            {soundButton(styles.pill)}
          </div>
          {held !== null && away && <p className={styles.waiting} role="status">Loading {place} {Math.round(held * 100)}%</p>}
          {chapters.length > 0 && (
            <div ref={storyRef} className={styles.story} data-on={view.over} inert={!view.over}>
              <div className={styles.chapters}>
                {chapters.map(({ id, line }) => (
                  <p key={id} className={styles.chapter} data-on={view.chapter === id} aria-hidden="true"><b>{nameOf(opening, id)}</b><span>{line}</span></p>
                ))}
              </div>
              <p className={styles.hint}>Drag to look around</p>
              <ol className={styles.stops} aria-label={`The flight over ${place}`}>
                {chapters.map(({ id, from }, i) => (
                  <li key={id}>
                    <button type="button" aria-current={view.chapter === id} style={{ "--from": from, "--long": (chapters[i + 1]?.from ?? 1) - from } as CSSProperties} onClick={() => { setFlying(true); sceneRef.current?.flyFrom(from); }}>{nameOf(opening, id)}</button>
                  </li>
                ))}
              </ol>
            </div>
          )}
        </div>
        {city && (
          <>
            <div ref={namesRef} className={around.names} aria-hidden="true" inert={!theirs}>
              {city.places.map((spot) => <button key={spot.id} type="button" tabIndex={-1} onClick={() => sceneRef.current?.visit(spot.id)}>{spot.name}<small>{spot.sub}</small></button>)}
            </div>
            <div className={around.around} data-on={theirs} inert={!theirs}>
              <p>{view.landed && view.loose ? `${place} is yours. ` : ""}Drag to look around. Scroll or use the arrow keys to fly.</p>
              <ul className={around.goTo} aria-label={`Fly on over ${place}`}>
                {city.places.map((spot) => <li key={spot.id}><button type="button" onClick={() => sceneRef.current?.visit(spot.id)}>{spot.name}</button></li>)}
              </ul>
            </div>
            {credits && <p className={`${styles.credits} ${styles.corner}`} data-on={!view.framed} aria-hidden={view.framed}>{owners}</p>}
            {credits && <p className={`${styles.credits} ${styles.pane}`} data-on={view.framed && view.home} aria-hidden={!view.framed}>{owners}</p>}
          </>
        )}
      </div>
    </section>
  );
}

const nameOf = ({ city }: Opening, id: string) => city?.places.find((spot) => spot.id === id)?.name ?? "";
