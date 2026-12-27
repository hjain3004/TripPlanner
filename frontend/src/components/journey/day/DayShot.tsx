"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore, type CSSProperties, type MouseEvent, type PointerEvent } from "react";
import { useReducedMotion } from "../use-journey-mode";
import { CabinSound } from "../cabin/cabin-sound";
import { CABIN_ARRIVAL, CABIN_PICTURE } from "../cabin/cabin-picture";
import { holdLastPicture } from "../opening/last-picture";
import seat from "../../../themes/cabin.module.css";
import { DAYS, folderOf, type Day } from "./days";
import { closestStop, lineAt, nextStop, secondAt } from "./day-path";
import type { DayScene, DayState } from "./day-scene";
import styles from "../../../themes/day.module.css";

/** The words need room beside the window. */
const roomy = () => innerWidth >= 1000 && innerWidth / innerHeight >= 1.35 && innerWidth / innerHeight <= 2.6;
const onResize = (notify: () => void) => {
  window.addEventListener("resize", notify);
  return () => window.removeEventListener("resize", notify);
};
/** A stop's words show from this many seconds before it to as many after. */
const NEAR = 0.9;
/** A wheel counts in pixels, lines or pages. */
const WHEEL_UNITS = [1, 33, 800];
const FORWARD = new Set(["ArrowDown", "ArrowRight", "PageDown", " "]);
const BACKWARD = new Set(["ArrowUp", "ArrowLeft", "PageUp"]);
/** With Shift the arrow keys turn the head: degrees across and up. */
const TURNS: Record<string, readonly [number, number]> = { ArrowLeft: [-12, 0], ArrowRight: [12, 0], ArrowUp: [0, 7], ArrowDown: [0, -7] };

/** One day over a city, flown from a plane seat with a rest at every sight. */
export function DayShot({ id }: { id: string }) {
  const day = DAYS.find((candidate) => candidate.id === id);
  const room = useSyncExternalStore(onResize, roomy, () => true);
  const [failed, setFailed] = useState(false);
  const onFail = useCallback((reason: string) => {
    console.warn(`[journey] day: showing a picture instead (${reason})`);
    setFailed(true);
  }, []);
  if (!day) return null;
  return failed || !room ? <Still day={day} /> : <Flight key={day.id} day={day} onFail={onFail} />;
}

/** Without 3D or without room: the first sight, the words and the way to the planner. */
function Still({ day }: { day: Day }) {
  return (
    <section className={styles.still} aria-label={`A day in ${day.place}`}>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={`${folderOf(day.id)}/stop-1.webp`} alt={day.alt} />
      <div>
        <h1>{day.place}</h1>
        <p>{day.end.text}</p>
        <Link className={styles.next} href={day.end.href}>{day.end.action}</Link>
      </div>
    </section>
  );
}

type View = { inSeat: boolean; home: boolean; out: boolean; stop: number; next: number; near: boolean; moving: boolean; waiting: boolean; free: boolean; turned: boolean };
const FIRST: View = { inSeat: true, home: false, out: false, stop: 0, next: 0, near: false, moving: false, waiting: false, free: false, turned: false };

function Flight({ day, onFail }: { day: Day; onFail: (reason: string) => void }) {
  const router = useRouter(), reduced = useReducedMotion();
  const outsideRef = useRef<HTMLDivElement>(null);
  const frameRef = useRef<HTMLDivElement>(null);
  const wallRef = useRef<HTMLDivElement>(null);
  const storyRef = useRef<HTMLDivElement>(null);
  const countRef = useRef<HTMLParagraphElement>(null);
  const cardRef = useRef<HTMLDivElement>(null);
  const sceneRef = useRef<DayScene | null>(null);
  const soundRef = useRef<CabinSound | null>(null);
  const atRef = useRef(0);
  const leavingRef = useRef(false);
  const [live, setLive] = useState(false);
  const [open, setOpen] = useState(false);
  const [view, setView] = useState(FIRST);
  const [sound, setSound] = useState(false);
  const [looked, setLooked] = useState(false);
  const gripRef = useRef({ x: 0, y: 0 });
  const { stops, place, end } = day, last = stops.length - 1, sights = stops.slice(0, last);

  useEffect(() => {
    const outside = outsideRef.current, frame = frameRef.current;
    if (!outside || !frame) return;
    const seconds = day.stops.map(({ at }) => at);
    let cancelled = false, scene: DayScene | null = null, seen = "", arrived = 0, shown = 0, counting = 0;
    const fail = (reason: string) => { if (!cancelled) onFail(reason); };
    const onState = ({ at, moving, waiting, push, home, wall, free, turned }: DayState) => {
      atRef.current = at;
      const words = wallRef.current?.style;
      if (words) {
        words.visibility = wall === null ? "hidden" : "visible";
        if (wall) words.transform = `translate(${wall.x.toFixed(2)}px, ${wall.y.toFixed(2)}px) scale(${wall.scale.toFixed(4)})`;
      }
      storyRef.current?.style.setProperty("--line", lineAt(at, seconds).toFixed(5));
      soundRef.current?.set(push);
      const stop = closestStop(at, seconds);
      const next: View = { inSeat: push < 0.015, home, out: push > 0.97, stop, next: seconds.findIndex((second) => second > at + 0.05), near: Math.abs((seconds[stop] ?? 0) - at) < NEAR, moving, waiting, free, turned };
      const key = Object.values(next).join();
      if (key === seen) return;
      seen = key;
      setView(next);
    };
    // The number on the shade goes towards what has arrived.
    const count = () => {
      shown += (arrived * 100 - shown) * 0.14;
      if (countRef.current) countRef.current.textContent = String(Math.min(100, Math.round(shown)));
      if (shown < 99.6) counting = requestAnimationFrame(count);
    };
    count();
    const resizer = new ResizeObserver(() => scene?.resize());
    const start = async () => {
      try {
        const { DayScene: Scene } = await import("./day-scene");
        if (cancelled) return;
        scene = new Scene(outside, frame, day, reduced, { state: onState, progress: (share) => { arrived = share; }, fail });
        sceneRef.current = scene;
        resizer.observe(outside);
        await scene.load();
        arrived = 1;
        // Two frames, so that the cabin is drawn before its picture goes; then time to read the 100.
        await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
        if (cancelled) return;
        setLive(true);
        await new Promise((resolve) => setTimeout(resolve, 450));
        if (cancelled) return;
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
      resizer.disconnect();
      scene?.dispose();
      sceneRef.current = null;
    };
  }, [day, reduced, onFail]);

  useEffect(() => () => soundRef.current?.dispose(), []);

  const goTo = useCallback((second: number) => { if (!leavingRef.current) sceneRef.current?.goTo(second); }, []);
  /** One stop on or back. Asked again on the way, it goes on to the stop after that one; the other direction turns round. */
  const go = useCallback((direction: 1 | -1) => {
    const scene = sceneRef.current;
    if (!open || !scene) return;
    const at = atRef.current, from = Math.sign(scene.heading - at) === direction ? scene.heading : at;
    goTo(nextStop(from, direction, day.stops.map((stop) => stop.at)));
  }, [day, goTo, open]);

  useEffect(() => {
    const listening = new AbortController(), { signal } = listening;
    window.addEventListener("keydown", (event) => {
      if (event.metaKey || event.ctrlKey || event.altKey || event.repeat) return;
      const onControl = event.target instanceof HTMLElement && event.target.closest("a, button") !== null;
      const head = event.shiftKey ? TURNS[event.key] : undefined;
      if (head) { event.preventDefault(); sceneRef.current?.nudge(...head); }
      else if (event.key === "Escape") goTo(0);
      else if (FORWARD.has(event.key) && !(event.key === " " && onControl)) { event.preventDefault(); go(1); }
      else if (BACKWARD.has(event.key)) { event.preventDefault(); go(-1); }
    }, { signal });
    // The film moves with the wheel and rests when it does. A trackpad goes on rolling for a while, softer and softer.
    let quiet = 0;
    window.addEventListener("wheel", (event) => {
      if (event.ctrlKey || !event.deltaY || !open || leavingRef.current) return;
      clearTimeout(quiet);
      sceneRef.current?.roll(event.deltaY * (WHEEL_UNITS[event.deltaMode] ?? 1), quiet === 0);
      quiet = window.setTimeout(() => { quiet = 0; sceneRef.current?.settle(); }, 200);
    }, { passive: true, signal });
    return () => { clearTimeout(quiet); listening.abort(); };
  }, [go, goTo, open]);

  // The button that started the flight is out of reach, so the keyboard goes on from the card.
  const landed = view.home && view.inSeat;
  useEffect(() => {
    if (landed && (document.activeElement === document.body || !document.activeElement?.checkVisibility?.())) cardRef.current?.focus({ preventScroll: true });
  }, [landed]);

  /** The sun on the line follows the hand; let go, it rests at the closest stop. */
  const drag = (event: PointerEvent<HTMLDivElement>) => {
    const { currentTarget: line, pointerId } = event;
    if (event.type === "pointerdown") line.setPointerCapture(pointerId);
    if (!line.hasPointerCapture(pointerId)) return;
    const { left, width } = line.getBoundingClientRect(), seconds = stops.map(({ at }) => at);
    const second = secondAt((event.clientX - left) / width, seconds);
    if (event.type === "pointerup" || event.type === "pointercancel") goTo(seconds[closestStop(second, seconds)] ?? 0);
    else sceneRef.current?.drag(second);
  };

  /** At a stop the picture itself can be dragged, to look around. */
  const look = (event: PointerEvent<HTMLDivElement>) => {
    const { currentTarget: pane, pointerId, clientX, clientY } = event;
    if (event.type === "pointerdown") {
      if (event.button !== 0 || !sceneRef.current?.take()) return;
      pane.setPointerCapture(pointerId);
      gripRef.current = { x: clientX, y: clientY };
      return;
    }
    if (!pane.hasPointerCapture(pointerId)) return;
    if (event.type === "pointerup" || event.type === "pointercancel") sceneRef.current?.release();
    else {
      sceneRef.current?.look((clientX - gripRef.current.x) / pane.clientWidth, (clientY - gripRef.current.y) / pane.clientHeight);
      setLooked(true);
    }
  };

  /** Shuts the shade, then opens the next page. */
  const leave = async (event: MouseEvent, href: string, hold: boolean) => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return; // a new tab
    event.preventDefault();
    if (leavingRef.current) return;
    leavingRef.current = true;
    await sceneRef.current?.setShade(true);
    if (hold) holdLastPicture(CABIN_PICTURE);
    router.push(href);
  };
  const toggleSound = () => {
    soundRef.current ??= new CabinSound();
    soundRef.current.setOn(!sound);
    soundRef.current.set(view.out ? 1 : 0);
    setSound(!sound);
  };

  const soundButton = (look: string | undefined) => <button type="button" className={look} aria-pressed={sound} onClick={toggleSound}>{sound ? "Sound off" : "Sound"}</button>;
  const planHref = end.href.replace(/([?&]from=)[\w-]+/, `$1${CABIN_ARRIVAL}`), planned = end.href.startsWith("/plan");
  const following = stops[view.next];

  return (
    <section className={seat.cabin} data-testid="journey-day" data-live={live} data-stop={view.moving ? "" : view.inSeat ? "seat" : view.near ? view.stop + 1 : "way"} aria-label={`A day over ${place} from a plane window`}>
      <div ref={outsideRef} className={seat.outside} role="img" aria-label={day.alt} />
      <div ref={frameRef} className={seat.frame} />
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img className={seat.first} src={CABIN_PICTURE.src} alt="" fetchPriority="high" data-gone={live} />
      <p ref={countRef} className={seat.count} data-gone={open} aria-hidden="true">0</p>

      <div ref={wallRef} className={seat.wall} inert={!view.inSeat}>
        <header className={seat.header}>
          <Link href="/">TripWise</Link>
          <nav aria-label="TripWise">
            <Link href="/how-it-works">How it works</Link>
            <Link href="/trips">Your trips</Link>
            <Link href="/plan">Plan a trip</Link>
          </nav>
        </header>
        <div ref={cardRef} tabIndex={-1} className={seat.left}>
          <h1>{place}</h1>
          {view.home ? (
            <>
              <h2>{end.title}</h2>
              <p>{end.text}</p>
              <Link className={seat.plan} href={planHref} onClick={(event) => void leave(event, planHref, planned)}>{end.action}</Link>
              <button type="button" className={seat.around} onClick={() => goTo(0)}>Back to the morning</button>
            </>
          ) : (
            <>
              <p>{day.promise}</p>
              <button type="button" className={`${seat.plan} ${styles.start}`} disabled={!open} onClick={() => go(1)}>Start the day</button>
              <p className={styles.scroll}>Or scroll to fly at your own pace.</p>
            </>
          )}
        </div>
        <ul className={seat.list} aria-label="Places">
          {DAYS.map((other) => (
            <li key={other.id}>
              <Link href={`/journey/day/${other.id}`} prefetch={false} aria-current={other.id === day.id} onClick={(event) => (other.id === day.id ? event.preventDefault() : void leave(event, `/journey/day/${other.id}`, false))}>{other.place}</Link>
            </li>
          ))}
        </ul>
        {soundButton(seat.sound)}
      </div>

      <div className={seat.air}>
        <div className={styles.look} data-testid="journey-look" data-on={view.free} aria-hidden="true" onPointerDown={look} onPointerMove={look} onPointerUp={look} onPointerCancel={look} />
        <p className={styles.hint} data-on={view.free && !looked} aria-hidden={!view.free || looked}>Drag to look around</p>
        <button type="button" className={`${seat.pill} ${styles.ahead}`} data-on={view.turned && !view.moving} inert={!view.turned || view.moving} onClick={() => sceneRef.current?.lookAhead()}>Look ahead</button>
        <div className={seat.controls} data-on={view.out}>
          <button type="button" className={seat.pill} onClick={() => goTo(0)}>Back to your seat</button>
          {soundButton(seat.pill)}
        </div>
        {view.waiting && <p className={seat.waiting} role="status">Loading the next sight</p>}
        <div ref={storyRef} className={`${seat.story} ${styles.story}`} data-turned={view.turned} data-on={view.out} inert={!view.out}>
          <div className={seat.chapters} aria-live="polite">
            {sights.map(({ name, line, aside }, i) => (
              <div key={name} className={`${seat.chapter} ${styles.chapter}`} data-on={view.near && view.stop === i} data-aside={aside} data-quiet={view.turned} aria-hidden={!(view.near && view.stop === i)}>
                <b aria-label={name}>{[...name].map((letter, n) => <i key={n} aria-hidden="true" style={{ "--n": n } as CSSProperties}>{letter}</i>)}</b><span>{line}</span>
              </div>
            ))}
          </div>
          {following && <button type="button" className={`${styles.next} ${styles.onward}`} data-on={view.near && !view.moving} inert={!view.near || view.moving} onClick={() => goTo(following.at)}>{view.next === last ? "Back to your seat for the night" : `Next: ${following.name}`}</button>}
          <div className={styles.sun} aria-hidden="true" onPointerDown={drag} onPointerMove={drag} onPointerUp={drag} onPointerCancel={drag} />
          <ol className={styles.line} aria-label={`The day over ${place}`}>
            {stops.map(({ time, name, at }, i) => (
              <li key={time}>
                <button type="button" aria-current={view.near && view.stop === i} onClick={() => goTo(at)}><small>{time}</small>{name}</button>
              </li>
            ))}
          </ol>
          <p className={styles.credit}>{day.credit}</p>
        </div>
      </div>
    </section>
  );
}

