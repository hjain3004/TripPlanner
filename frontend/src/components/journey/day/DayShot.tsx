"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore, type CSSProperties, type MouseEvent, type PointerEvent } from "react";
import { useReducedMotion } from "../use-journey-mode";
import { CabinSound } from "../cabin/cabin-sound";
import { CABIN_ARRIVAL, CABIN_PICTURE } from "../cabin/cabin-picture";
import { placeFor } from "../cabin/cabin-place";
import { holdLastPicture } from "../opening/last-picture";
import { Inside } from "../inside/Inside";
import { useChosen } from "../inside/chosen";
import { roomsIn, roomsOf, titleOf, type Room } from "../inside/rooms";
import { withRooms, withSeat } from "@/lib/plan/linked-answers";
import seat from "../../../themes/cabin.module.css";
import { DAYS, HOME, dayAt, folderOf, titleAt, type Day } from "./days";
import { closestStop, lineAt, nextStop, OUT, secondAt } from "./day-path";
import type { DayScene, DayState } from "./day-scene";
import styles from "../../../themes/day.module.css";

/** Which of the three layouts the window has room for. */
const fitting = () => placeFor(innerWidth, innerHeight).fit;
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

/** The address while the visitor is inside a room, so that the browser's Back leads out of it. */
const INSIDE = "#inside";
/** A press moves less than this many pixels; more is a drag. */
const PRESS = 5;

/** The seats of the seat page, `/seats`. */
const SEATS: Record<string, string> = { economy: "Economy", premium: "Premium", business: "Business" };

/** One day over a city, flown from a plane seat with a rest at every sight. `clouds`: the visitor comes flying, from the seat page or the train, and begins outside. */
export function DayShot({ id, clouds = false, seat = "" }: { id: string; clouds?: boolean; seat?: string }) {
  // From city to city only the address changes, not the page, so the address says which city it is; `id` is the one it opened with.
  const path = usePathname();
  const day = dayAt(path) ?? DAYS.find((candidate) => candidate.id === id);
  const [failed, setFailed] = useState(false);
  const onFail = useCallback((reason: string) => {
    console.warn(`[journey] day: showing a picture instead (${reason})`);
    setFailed(true);
  }, []);
  if (!day) return null;
  return failed ? <Still day={day} cabin={SEATS[seat] ? seat : ""} /> : <Flight day={day} clouds={clouds} cabin={SEATS[seat] ? seat : ""} onFail={onFail} />;
}

/** Without 3D: the first sight, the words and the way to the planner. */
function Still({ day, cabin }: { day: Day; cabin: string }) {
  return (
    <section className={styles.still} aria-label={`A day in ${day.place}`}>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={`${folderOf(day.id)}/stop-1.webp`} alt={day.alt} />
      <div>
        <h1>{day.place}</h1>
        <p>{day.end.text}</p>
        <Link className={styles.next} href={withSeat(day.end.href, cabin)}>{day.end.action}</Link>
      </div>
    </section>
  );
}

type View = { inSeat: boolean; home: boolean; out: boolean; stop: number; next: number; near: boolean; moving: boolean; waiting: boolean; free: boolean; turned: boolean };
const FIRST: View = { inSeat: true, home: false, out: false, stop: 0, next: 0, near: false, moving: false, waiting: false, free: false, turned: false };

function Flight({ day, clouds, cabin, onFail }: { day: Day; clouds: boolean; cabin: string; onFail: (reason: string) => void }) {
  const router = useRouter(), path = usePathname(), reduced = useReducedMotion(), fit = useSyncExternalStore(onResize, fitting, () => "wide");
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
  /** The city the scene was last asked for. While it changes, scrolling waits and "Start the day" is remembered. */
  const askedRef = useRef(day);
  const changingRef = useRef(false);
  const startRef = useRef(false);
  const [live, setLive] = useState(false);
  const [open, setOpen] = useState(false);
  const [view, setView] = useState(clouds ? { ...FIRST, inSeat: false, out: true } : FIRST);
  const [begun, setBegun] = useState(false);
  /** The city behind the glass. It is behind the one in the words until the shade is down. */
  const [behind, setBehind] = useState(day.id);
  const [switched, setSwitched] = useState(false);
  const [late, setLate] = useState(false);
  const [covered, setCovered] = useState(false);
  const loadRef = useRef<{ arrived: number; count: () => void }>({ arrived: 0, count: () => {} });
  const [sound, setSound] = useState(false);
  const [looked, setLooked] = useState(false);
  const gripRef = useRef({ x: 0, y: 0 });
  /** What can be entered, and where the visitor is. The flight waits meanwhile. */
  const [inside, setInside] = useState<{ title: string; rooms: readonly Room[]; room: Room | null } | null>(null);
  const insideRef = useRef(false);
  const cameFromRef = useRef<Element | null>(null);
  const chosen = useChosen();
  const { stops, place, end } = day, last = stops.length - 1, sights = stops.slice(0, last);

  useEffect(() => {
    const outside = outsideRef.current, frame = frameRef.current;
    if (!outside || !frame) return;
    const begin = clouds ? OUT : 0;
    let cancelled = false, scene: DayScene | null = null, seen = "", shown = 0, counting = 0;
    const load = loadRef.current;
    const fail = (reason: string) => { if (!cancelled) onFail(reason); };
    const onState = ({ at, moving, waiting, push, home, wall, free, turned }: DayState) => {
      const seconds = (scene?.day ?? askedRef.current).stops.map((stop) => stop.at);
      atRef.current = at;
      if (Math.abs(at - begin) > 0.4) setBegun(true);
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
      shown += (load.arrived * 100 - shown) * 0.14;
      if (countRef.current) countRef.current.textContent = String(Math.min(100, Math.round(shown)));
      if (shown < 99.6) counting = requestAnimationFrame(count);
    };
    load.count = () => {
      cancelAnimationFrame(counting);
      shown = load.arrived = 0;
      count();
    };
    load.count();
    const resizer = new ResizeObserver(() => scene?.resize());
    const start = async () => {
      try {
        const { DayScene: Scene } = await import("./day-scene");
        if (cancelled) return;
        scene = new Scene(outside, frame, askedRef.current, reduced, begin, { state: onState, progress: (share) => { load.arrived = share; }, fail });
        sceneRef.current = scene;
        resizer.observe(outside);
        const { day: first } = scene;
        await scene.load();
        load.arrived = 1;
        // Two frames, so that the cabin is drawn before its picture goes; then time to read the 100.
        await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
        if (cancelled) return;
        setLive(true);
        await new Promise((resolve) => setTimeout(resolve, 450));
        if (cancelled || askedRef.current !== first) return; // another city was chosen meanwhile, and that one opens the shade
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
  }, [reduced, clouds, onFail]);

  // The page stays while its address changes, so its title has to be changed here.
  useEffect(() => { document.title = titleAt(path, day); }, [path, day]);

  // Another city, from the list or from the browser's Back: the cabin stays, and only the view outside changes.
  useEffect(() => {
    if (askedRef.current === day) return;
    askedRef.current = day;
    const scene = sceneRef.current, load = loadRef.current;
    if (!scene) return; // not built yet; it begins with this city
    let cancelled = false, waiting = 0;
    changingRef.current = true;
    startRef.current = false;
    const change = async () => {
      if (!scene.seated) {
        setCovered(true);
        await new Promise((resolve) => setTimeout(resolve, 420));
        if (cancelled) return;
      }
      await scene.change(day, () => {
        setBehind(day.id);
        setCovered(false);
        load.count();
        waiting = window.setTimeout(() => setLate(true), 350); // the number shows only when there is something to wait for
      });
      if (cancelled) return;
      load.arrived = 1;
      clearTimeout(waiting);
      setLate(false);
      setLive(true);
      setOpen(true);
      changingRef.current = false;
      await scene.setShade(false);
      if (!cancelled && startRef.current) scene.goTo(day.stops[0]?.at ?? 0);
    };
    void change();
    return () => {
      cancelled = true;
      clearTimeout(waiting);
      setLate(false);
    };
  }, [day]);

  useEffect(() => () => soundRef.current?.dispose(), []);

  const goTo = useCallback((second: number) => { if (!leavingRef.current && !changingRef.current) sceneRef.current?.goTo(second); }, []);
  /** One stop on or back. Asked again on the way, it goes on to the stop after that one; the other direction turns round. */
  const go = useCallback((direction: 1 | -1) => {
    const scene = sceneRef.current;
    if (!open || !scene) return;
    if (changingRef.current) { startRef.current = direction === 1; return; }
    const at = atRef.current, from = Math.sign(scene.heading - at) === direction ? scene.heading : at;
    goTo(nextStop(from, direction, day.stops.map((stop) => stop.at)));
  }, [day, goTo, open]);

  const stepIn = useCallback((title: string, rooms: readonly Room[]) => {
    if (!rooms.length || insideRef.current || leavingRef.current || changingRef.current) return;
    insideRef.current = true;
    cameFromRef.current = document.activeElement;
    window.history.pushState(null, "", `${location.pathname}${location.search}${INSIDE}`);
    setInside({ title, rooms, room: rooms.length === 1 ? rooms[0] ?? null : null });
  }, []);
  const stepOut = useCallback(() => { if (insideRef.current) window.history.back(); }, []);
  const onRoom = useCallback((room: Room | null) => setInside((now) => now && { ...now, room }), []);
  useEffect(() => {
    const onBack = () => {
      if (!insideRef.current || location.hash === INSIDE) return;
      insideRef.current = false;
      setInside(null);
      requestAnimationFrame(() => { if (cameFromRef.current instanceof HTMLElement) cameFromRef.current.focus({ preventScroll: true }); });
    };
    window.addEventListener("popstate", onBack);
    return () => window.removeEventListener("popstate", onBack);
  }, []);

  useEffect(() => {
    const listening = new AbortController(), { signal } = listening;
    window.addEventListener("keydown", (event) => {
      if (insideRef.current || event.metaKey || event.ctrlKey || event.altKey || event.repeat) return;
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
      if (insideRef.current || event.ctrlKey || !event.deltaY || !open || leavingRef.current || changingRef.current) return;
      clearTimeout(quiet);
      sceneRef.current?.roll(event.deltaY * (WHEEL_UNITS[event.deltaMode] ?? 1), quiet === 0);
      quiet = window.setTimeout(() => { quiet = 0; sceneRef.current?.settle(); }, 200);
    }, { passive: true, signal });
    return () => { clearTimeout(quiet); listening.abort(); };
  }, [go, goTo, open]);

  // The button that started the flight is out of reach, so the keyboard goes on from the card.
  const home = view.home && behind === day.id, landed = home && view.inSeat;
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

  const here = view.near && !view.moving && view.out ? stops[view.stop] : undefined, doors = roomsOf(here?.inside ?? []);
  const enter = () => stepIn(here?.name ?? place, doors);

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
    const pressed = Math.hypot(clientX - gripRef.current.x, clientY - gripRef.current.y) < PRESS;
    if (event.type === "pointerup" || event.type === "pointercancel") {
      sceneRef.current?.release();
      // The sight stands in the middle. Pressing it leads inside too, like the button.
      if (event.type === "pointerup" && pressed && !view.turned && Math.abs(clientX / pane.clientWidth - 0.5) < 0.3) enter();
    } else if (!pressed || view.turned) {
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
  /** Changes the address and stays on the page. A new tab still opens by itself. */
  const visit = (event: MouseEvent, other: string, href: string) => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    if (other === day.id || leavingRef.current) return;
    setSwitched(true);
    window.history.pushState(null, "", href);
  };
  /** The name leads to the first page, which is this same cabin: over its city the film only goes back to the morning. */
  const visitHome = (event: MouseEvent) => {
    if (day.id !== HOME.id) return visit(event, HOME.id, HOME.href);
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    if (leavingRef.current) return;
    if (path !== HOME.href) window.history.pushState(null, "", HOME.href);
    goTo(0);
  };
  const toggleSound = () => {
    soundRef.current ??= new CabinSound();
    soundRef.current.setOn(!sound);
    soundRef.current.set(view.out ? 1 : 0);
    setSound(!sound);
  };

  const soundButton = (look: string | undefined) => <button type="button" className={look} aria-pressed={sound} onClick={toggleSound}>{sound ? "Sound off" : "Sound"}</button>;
  const rooms = roomsIn(day.id), mine = rooms.filter(({ id }) => chosen.includes(id));
  const planHref = withRooms(withSeat(end.href.replace(/([?&]from=)[\w-]+/, `$1${CABIN_ARRIVAL}`), cabin), mine), planned = end.href.startsWith("/plan");
  const anyHref = withSeat(`/plan?quick=1&from=${CABIN_ARRIVAL}`, cabin); // a city the planner knows, for the visitor who ends in one it does not
  const following = stops[view.next], carry = cabin ? `?seat=${cabin}` : "", waits = clouds && open && !begun, ask = (view.near && !view.moving) || waits;

  return (
    <section className={`${seat.cabin} ${styles.fits}`} data-testid="journey-day" data-fit={fit} data-live={live} data-stop={view.moving ? "" : view.inSeat ? "seat" : view.near ? view.stop + 1 : "way"} aria-label={`A day over ${place} from a plane window`}>
      <div ref={outsideRef} className={seat.outside} role="img" aria-label={day.alt} />
      <div ref={frameRef} className={seat.frame} />
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img className={`${seat.first} ${styles.first}`} src={CABIN_PICTURE.src} alt="" fetchPriority="high" data-gone={live || clouds} />
      {clouds && <div className={styles.clouds} data-gone={open} aria-hidden={open} role="status"><b>{place}</b></div>}
      <p ref={countRef} className={`${seat.count} ${clouds ? styles.above : styles.number}`} data-gone={open && !late} aria-hidden="true">0</p>
      <div className={styles.cover} data-on={covered} aria-hidden="true" />

      <div ref={wallRef} className={`${seat.wall} ${styles.wall}`} inert={!view.inSeat || inside !== null}>
        <header className={`${seat.header} ${styles.top}`}>
          <Link href={HOME.href} prefetch={false} onClick={visitHome}>TripWise</Link>
          <nav aria-label="TripWise">
            <Link href="/globe">All places</Link>
            <Link href="/how-it-works">How it works</Link>
            <Link href="/trips">Your trips</Link>
            <Link href="/plan">Plan a trip</Link>
          </nav>
        </header>
        <div key={day.id} ref={cardRef} tabIndex={-1} className={`${seat.left} ${styles.words} ${switched ? styles.fresh : ""}`}>
          {!home && <p className={styles.tag}>The travel planner that knows your credit cards</p>}
          <h1>{place}</h1>
          {home ? (
            <>
              <h2>{end.title}</h2>
              {cabin && <p>Your window seat: {SEATS[cabin]}. <Link href="/seats" prefetch={false}>Change it</Link></p>}
              {mine.length > 0 && <p className={styles.mine}>In your trip:{mine.map((room) => <span key={room.id}>{titleOf(room)}</span>)}</p>}
              <p>{end.text}</p>
              <Link className={seat.plan} href={planHref} onClick={(event) => void leave(event, planHref, planned)}>{end.action}</Link>
              {!planned && <Link className={`${seat.around} ${styles.back}`} href={anyHref} onClick={(event) => void leave(event, anyHref, true)}>Plan another city</Link>}
              {rooms.length > 0 && <button type="button" className={`${seat.around} ${styles.back}`} onClick={() => stepIn(`Inside ${place}`, rooms)}>{mine.length > 0 ? "Change your rooms and places" : "Choose where to stay"}</button>}
              <button type="button" className={`${seat.around} ${styles.back}`} onClick={() => goTo(0)}>Back to the morning</button>
            </>
          ) : (
            <>
              <p>{day.promise}</p>
              <button type="button" className={`${seat.plan} ${styles.start} ${styles.begin}`} disabled={!open} onClick={() => go(1)}>Start the day</button>
              <Link className={`${seat.around} ${styles.back}`} href="/seats" prefetch={false}>{cabin ? "Change your seat" : "Choose your seat"}</Link>
              <p className={styles.scroll}>Or scroll to fly at your own pace.</p>
            </>
          )}
        </div>
        <ul className={`${seat.list} ${styles.places}`} aria-label="Places">
          {DAYS.map((other) => (
            <li key={other.id}>
              <Link href={`${folderOf(other.id)}${carry}`} prefetch={false} aria-current={other.id === day.id} onClick={(event) => visit(event, other.id, `${folderOf(other.id)}${carry}`)}>{other.place}</Link>
            </li>
          ))}
        </ul>
        {soundButton(`${seat.sound} ${styles.noise}`)}
      </div>

      <div className={`${seat.air} ${styles.over}`} data-away={inside !== null} inert={inside !== null}>
        <div className={styles.look} data-testid="journey-look" data-on={view.free} aria-hidden="true" onPointerDown={look} onPointerMove={look} onPointerUp={look} onPointerCancel={look} />
        <p className={styles.hint} data-on={view.free && !looked} aria-hidden={!view.free || looked}>Drag to look around</p>
        {clouds && <p className={styles.hint} data-on={waits} aria-hidden={!waits}>Scroll to fly through the day</p>}
        <button type="button" className={`${seat.pill} ${styles.ahead}`} data-on={view.turned && !view.moving} inert={!view.turned || view.moving} onClick={() => sceneRef.current?.lookAhead()}>Look ahead</button>
        <div className={seat.controls} data-on={view.out}>
          <button type="button" className={seat.pill} onClick={() => goTo(0)}>Back to your seat</button>
          {rooms.length > 0 && <button type="button" className={seat.pill} onClick={() => stepIn(`Inside ${place}`, rooms)}>Hotels and places</button>}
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
          <div className={styles.onward} data-on={ask} inert={!ask}>
            {doors.length > 0 && <button type="button" className={styles.next} onClick={enter}>Step inside</button>}
            {following && <button type="button" className={doors.length > 0 ? seat.pill : styles.next} onClick={() => goTo(following.at)}>{view.next === last ? "Back to your seat for the night" : `Next: ${following.name}`}</button>}
          </div>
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
      {inside && <Inside {...inside} way={view.inSeat ? "Back to your seat" : "Back to the flight"} onRoom={onRoom} onClose={stepOut} />}
    </section>
  );
}

