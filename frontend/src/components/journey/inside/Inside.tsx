"use client";

import { useCallback, useEffect, useRef, useState, type PointerEvent } from "react";
import { useReducedMotion } from "../use-journey-mode";
import cabin from "../../../themes/cabin.module.css";
import styles from "../../../themes/inside.module.css";
import { toggleRoom, useChosen } from "./chosen";
import { creditOf, roomFolder, titleOf, type Room } from "./rooms";
import { WALK, type WalkScene, type WalkState } from "./walk-scene";

const WHEEL_UNITS = [1, 33, 800];
const FORWARD = new Set(["ArrowDown", "ArrowRight", "PageDown", " "]);
const BACKWARD = new Set(["ArrowUp", "ArrowLeft", "PageUp"]);
/** With Shift the arrow keys turn the head: degrees across and up. */
const TURNS: Record<string, readonly [number, number]> = { ArrowLeft: [-12, 0], ArrowRight: [12, 0], ArrowUp: [0, 7], ArrowDown: [0, -7] };
/** As long as the new room takes to come in over the old one, in milliseconds. */
const OVER = 750;

type View = { door: boolean; there: boolean; moving: boolean; free: boolean; turned: boolean };
const AT_THE_DOOR: View = { door: true, there: false, moving: false, free: false, turned: false };

/** The picture of one room. It comes in over what is on screen as soon as its first pictures are there, so nothing goes blank. */
function Walk({ room, front, reduced, onScene, onReady, onView }: {
  room: Room; front: boolean; reduced: boolean; onScene: (scene: WalkScene | null) => void; onReady: (room: Room) => void; onView: (room: Room, view: View) => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [ready, setReady] = useState(false);
  const [still, setStill] = useState(false);
  useEffect(() => {
    const parent = ref.current;
    if (!parent) return;
    let cancelled = false, scene: WalkScene | null = null, seen = "";
    const fail = (reason: string) => {
      if (cancelled) return;
      console.warn(`[journey] ${room.id}: showing a picture instead (${reason})`);
      setStill(true);
      setReady(true);
      onScene(null);
      onReady(room);
      onView(room, { ...AT_THE_DOOR, door: false, there: true });
    };
    const onState = ({ at, moving, free, turned }: WalkState) => {
      const view: View = { door: at === 0, there: at === WALK, moving, free, turned }, key = Object.values(view).join();
      if (key === seen) return;
      seen = key;
      onView(room, view);
    };
    const resizer = new ResizeObserver(() => scene?.resize());
    const start = async () => {
      try {
        const { WalkScene: Scene } = await import("./walk-scene");
        if (cancelled) return;
        scene = new Scene(parent, room, reduced, { state: onState, fail });
        resizer.observe(parent);
        await scene.load();
        if (cancelled) return;
        onScene(scene);
        setReady(true);
        onReady(room);
        scene.goTo(WALK);
      } catch (error) {
        fail(error instanceof Error ? error.message : "3D unavailable");
      }
    };
    void start();
    return () => {
      cancelled = true;
      resizer.disconnect();
      scene?.dispose();
    };
  }, [room, reduced, onScene, onReady, onView]);
  return (
    <div ref={ref} className={styles.picture} role="img" aria-label={room.alt} aria-hidden={!front} data-on={ready}>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      {still && <img src={`${roomFolder(room.id)}/last.webp`} alt="" />}
    </div>
  );
}

/**
 * Inside the hotels and sights of a city, over the flight, which waits where it is. `rooms` can be chosen from their pictures;
 * `room` is the one the visitor is in, or null while choosing. `way` is what the button out says.
 */
export function Inside({ title, way, rooms, room, onRoom, onClose }: { title: string; way: string; rooms: readonly Room[]; room: Room | null; onRoom: (room: Room | null) => void; onClose: () => void }) {
  const reduced = useReducedMotion(), chosen = useChosen();
  const paneRef = useRef<HTMLDivElement>(null);
  const sceneRef = useRef<WalkScene | null>(null);
  const gripRef = useRef({ x: 0, y: 0 });
  /** The rooms on screen, the newest on top. The old one goes once the new one covers it. */
  const [layers, setLayers] = useState<readonly Room[]>(room ? [room] : []);
  const [ready, setReady] = useState<Room | null>(null);
  const [view, setView] = useState(AT_THE_DOOR);
  const [looked, setLooked] = useState(false);
  const opening = room !== null && ready !== room, choosing = room === null || (opening && rooms.length > 1);

  const front = layers[layers.length - 1];
  if (room && front !== room) {
    setLayers([...layers.filter((other) => other !== room), room]);
    setReady(null);
    setView(AT_THE_DOOR);
  }
  const roomRef = useRef(room);
  useEffect(() => { roomRef.current = room; }, [room]);
  const onScene = useCallback((scene: WalkScene | null) => { sceneRef.current = scene; }, []);
  const onReady = useCallback((next: Room) => {
    setReady(next);
    setTimeout(() => setLayers((all) => (all[all.length - 1] === next ? [next] : all)), OVER);
  }, []);
  const onView = useCallback((from: Room, next: View) => { if (roomRef.current === from) setView(next); }, []);

  const back = useCallback(() => { if (room && rooms.length > 1) onRoom(null); else onClose(); }, [room, rooms, onRoom, onClose]);

  useEffect(() => { paneRef.current?.focus({ preventScroll: true }); }, [choosing]);
  useEffect(() => {
    const listening = new AbortController(), { signal } = listening, inRoom = room !== null && !opening;
    window.addEventListener("keydown", (event) => {
      if (event.metaKey || event.ctrlKey || event.altKey || event.repeat) return;
      if (event.key === "Escape") { event.preventDefault(); return back(); }
      if (!inRoom) return;
      const onControl = event.target instanceof HTMLElement && event.target.closest("a, button") !== null, head = event.shiftKey ? TURNS[event.key] : undefined;
      if (head) { event.preventDefault(); sceneRef.current?.nudge(...head); }
      else if (FORWARD.has(event.key) && !(event.key === " " && onControl)) { event.preventDefault(); sceneRef.current?.goTo(WALK); }
      else if (BACKWARD.has(event.key)) { event.preventDefault(); sceneRef.current?.goTo(0); }
    }, { signal });
    let quiet = 0;
    window.addEventListener("wheel", (event) => {
      if (!inRoom || event.ctrlKey || !event.deltaY) return;
      clearTimeout(quiet);
      sceneRef.current?.roll(event.deltaY * (WHEEL_UNITS[event.deltaMode] ?? 1), quiet === 0);
      quiet = window.setTimeout(() => { quiet = 0; sceneRef.current?.settle(); }, 200);
    }, { passive: true, signal });
    return () => { clearTimeout(quiet); listening.abort(); };
  }, [room, opening, back]);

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

  const told = room !== null && !opening;
  // The words of the room just left stay while they fade.
  const named = room ?? front, inTrip = named !== undefined && chosen.includes(named.id);
  return (
    <div ref={paneRef} tabIndex={-1} role="dialog" aria-modal="true" aria-label={room ? titleOf(room) : title} className={styles.inside} data-testid="journey-inside" data-room={room?.id ?? ""} data-there={told && view.there}>
      {layers.map((layer) => <Walk key={layer.id} room={layer} front={layer === room} reduced={reduced} onScene={onScene} onReady={onReady} onView={onView} />)}

      <div className={styles.choose} data-on={choosing} inert={!choosing}>
        <h2>{title}</h2>
        <ul data-many={rooms.length > 3}>
          {rooms.map((other) => (
            <li key={other.id}>
              <button type="button" disabled={opening} onClick={() => onRoom(other)}>
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={`${roomFolder(other.id)}/last.webp`} alt="" draggable={false} />
                <span className={styles.name}><small>{other.place}</small>{other.name}</span>
                {opening && room === other ? <span className={styles.mark} role="status">Opening</span> : chosen.includes(other.id) && <span className={styles.mark}>In your trip</span>}
              </button>
            </li>
          ))}
        </ul>
        <button type="button" className={cabin.pill} onClick={onClose}>{way}</button>
      </div>
      {opening && !choosing && <p className={styles.opening} role="status">Opening the door</p>}

      <div className={styles.room} data-on={told} inert={!told}>
        <div className={styles.look} data-testid="inside-look" data-on={view.free} aria-hidden="true" onPointerDown={look} onPointerMove={look} onPointerUp={look} onPointerCancel={look} />
        <div className={styles.top}>
          <button type="button" className={cabin.pill} onClick={onClose}>{way}</button>
          {rooms.length > 1 && <button type="button" className={cabin.pill} onClick={() => onRoom(null)}>{rooms.every(({ kind }) => kind === "stay") ? "See another room" : "See another place"}</button>}
        </div>
        <p className={styles.hint} data-on={view.free && !looked} aria-hidden={!view.free || looked}>Drag to look around</p>
        <button type="button" className={`${cabin.pill} ${styles.ahead}`} data-on={view.turned && !view.moving} inert={!view.turned || view.moving} onClick={() => sceneRef.current?.lookAhead()}>Look ahead</button>
        {named && (
          <div className={styles.words} data-turned={view.turned}>
            <div>
              <small>{named.place}</small>
              <h2>{named.name}</h2>
              <p>{named.line}</p>
              {named.pay && <p className={styles.pay}>{named.pay}</p>}
            </div>
            <div className={styles.asks}>
              <p role="status">{inTrip ? (named.kind === "stay" ? "This is your room now." : "It’s on your list.") : ""}</p>
              {view.door && !view.moving && <button type="button" className={cabin.pill} onClick={() => sceneRef.current?.goTo(WALK)}>Walk in</button>}
              <button type="button" className={inTrip ? cabin.pill : styles.add} aria-pressed={inTrip} onClick={() => toggleRoom(named)}>{inTrip ? "Take it out of my trip" : "Add to my trip"}</button>
            </div>
          </div>
        )}
        <p className={styles.credit}>{named && creditOf(named)}</p>
      </div>
    </div>
  );
}
