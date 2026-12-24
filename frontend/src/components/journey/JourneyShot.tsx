"use client";

import {
  useCallback,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  useSyncExternalStore,
  type CSSProperties,
  type ReactNode,
} from "react";
import { flushSync } from "react-dom";
import { Pointer } from "lucide-react";
import { StopTicket } from "@/components/landing/ticket/StopTicket";
import { attachScroll, type SectionScroll } from "./journey-scroll";
import { CUE_WORLD, projectRoomPoint } from "./room-anchor";
import { lockAt, throughLock } from "./room-lock";
import { FILM_CUTS, PORTRAIT_UP_TO } from "./shot-film";
import { PLACES, TALL_WINDOW, type JourneyShotConfig } from "./stops";
import { GLOBE_START, OPENING_SCREENS, TURN_SCREENS, SHOT_SCREENS } from "./shot-timeline";
import type { ShotScene } from "./shot-scene";
import type { RoomScene } from "./room-scene";
import { isHeld, isTouchDevice, useFilmCut, useReducedMotion } from "./use-journey-mode";
import styles from "./journey.module.css";

/** Development-only opt-in preview for the isolated Three.js room foreground (Prompt 4B). */
const getRoom3DPreviewFlags = () => {
  if (process.env.NODE_ENV !== "development" || typeof window === "undefined") {
    return { enabled: false, showProxies: false };
  }
  const params = new URLSearchParams(window.location.search);
  return {
    enabled: params.get("room3d") === "1",
    showProxies: params.get("room3d_proxies") === "1",
  };
};

/** The preview flags come from the address bar and never change while the page is open. */
const subscribeNever = () => () => {};

/** Screens of scrolling after the camera stops, so the ticket can be read. */
const HOLD = 0.9;
const FLIGHT_ONLY = OPENING_SCREENS + SHOT_SCREENS;
const TOTAL = FLIGHT_ONLY + HOLD;
/** The camera is all but still, and the tea room fills the view. */
const TICKET_IN = 1 - 0.41 / SHOT_SCREENS;
/** The tray and the bill are fetched as the flight leaves the lake, long before the doors open. */
const ROOM_LOAD_AT = 0.04;

/**
 * One camera move from the globe to the tea room. Without 3D, or with reduced motion, the same journey is
 * two stills: the lake with its title, then the tea room with its ticket.
 */
export function JourneyShot({ shot, header }: { shot: JourneyShotConfig; header?: ReactNode }) {
  const sectionRef = useRef<HTMLElement>(null);
  const canvasRef = useRef<HTMLDivElement>(null);
  const room3dRef = useRef<HTMLDivElement>(null);
  const pictureRef = useRef<HTMLImageElement>(null);
  const roomRef = useRef<HTMLDivElement>(null);
  const sceneRef = useRef<ShotScene | null>(null);
  const roomSceneRef = useRef<RoomScene | null>(null);
  const scrollRef = useRef<SectionScroll | null>(null);
  const progressRef = useRef(GLOBE_START);
  const flownRef = useRef(false);
  const overlayRef = useRef<HTMLCanvasElement>(null);
  const pinsRef = useRef<HTMLDivElement>(null);
  const cueRef = useRef<HTMLDivElement>(null);
  const cueButtonRef = useRef<HTMLButtonElement>(null);
  const ticketPanelRef = useRef<HTMLDivElement>(null);
  const ticketId = useId();
  /** What the Escape handler needs to know without re-registering: is the bill open, and how to close it. */
  const billRef = useRef<{ open: boolean; close: (restoreFocus: boolean) => void }>({ open: false, close: () => {} });

  const reduced = useReducedMotion();
  const cut = useFilmCut();
  const [failed, setFailed] = useState(false);
  const [live, setLive] = useState(false);
  const [phase, setPhase] = useState<"globe" | "selected" | "moving" | "room">("globe");
  const orbit = phase === "globe";
  const arrived = phase === "room";
  const mode = reduced ? "quiet" : failed ? "still" : "shot";

  // Development preview (?room3d=1): the guest opens the ticket by clicking the physical bill.
  const preview = useSyncExternalStore(subscribeNever, () => getRoom3DPreviewFlags().enabled, () => false);
  const [roomUnavailable, setRoomUnavailable] = useState(false);
  const [billOpen, setBillOpen] = useState(false);
  const [billSeen, setBillSeen] = useState(false);
  /** The paper has reached the ticket's place, so the readable ticket takes over. */
  const [landed, setLanded] = useState(false);
  const [meshHover, setMeshHover] = useState(false);
  const [buttonHover, setButtonHover] = useState(false);
  const [buttonFocus, setButtonFocus] = useState(false);
  /** Plain /journey, reduced motion, the stills and every failure of the foreground keep the automatic ticket. */
  const billMode = preview && !roomUnavailable && mode === "shot";
  const ticketShown = billMode ? landed : arrived;
  /** The room is the end of the page until the bill has been opened, or the guest skips to planning. */
  const [unlocked, setUnlocked] = useState(false);
  const locked = billMode && !unlocked;
  const total = locked ? FLIGHT_ONLY : TOTAL;
  const totalRef = useRef(total);
  /** Scrolling on against the end of the page tips the bill, so the guest sees what to do next. */
  const [nudged, setNudged] = useState(false);
  const hot = meshHover || buttonHover || buttonFocus || nudged;

  // The page only ever grows below the visitor, so the picture must not move: measure again before painting.
  useLayoutEffect(() => {
    totalRef.current = total;
    scrollRef.current?.refresh();
  }, [total]);

  useEffect(() => {
    if (!locked) return;
    let timer = 0;
    const onWheel = (event: WheelEvent) => {
      if (event.deltaY <= 0 || progressRef.current < 0.999 || cueRef.current?.dataset.on !== "true") return;
      setNudged(true);
      window.clearTimeout(timer);
      timer = window.setTimeout(() => setNudged(false), 900);
    };
    window.addEventListener("wheel", onWheel, { passive: true });
    return () => {
      window.removeEventListener("wheel", onWheel);
      window.clearTimeout(timer);
      setNudged(false);
    };
  }, [locked]);

  useEffect(() => {
    billRef.current.open = billOpen;
    billRef.current.close = (restoreFocus: boolean) => {
      billRef.current.open = false;
      setBillOpen(false);
      const room = roomSceneRef.current;
      if (room?.usable) room.setOpen(false);
      else setLanded(false);
      if (restoreFocus) cueButtonRef.current?.focus({ preventScroll: true });
    };
  }, [billOpen]);

  // Opening moves focus into the ticket so a keyboard or screen-reader guest lands on what they asked for.
  useEffect(() => {
    if (billOpen && landed) ticketPanelRef.current?.focus({ preventScroll: true });
  }, [billOpen, landed]);

  useEffect(() => {
    roomSceneRef.current?.setLift(hot);
  }, [hot]);

  /** Keeps the words beside the tray, also while the camera is still taking its last few centimetres. */
  const placeCue = useCallback((progress: number) => {
    const cue = cueRef.current;
    const stage = room3dRef.current;
    if (!cue || !stage) return;
    const { clientWidth: w, clientHeight: h } = stage;
    const lock = lockAt(progress, w, h);
    if (!lock) return;
    const rest = projectRoomPoint(CUE_WORLD, w, h);
    const p = throughLock(lock, rest.x, rest.y, w, h);
    cue.style.setProperty("--bill-x", `${p.x.toFixed(2)}px`);
    cue.style.setProperty("--bill-y", `${p.y.toFixed(2)}px`);
  }, []);

  /** One action for the mesh, the button, Enter and Space. */
  const openBill = useCallback(() => {
    if (cueRef.current?.dataset.on !== "true") return;
    billRef.current.open = true;
    setBillOpen(true);
    setBillSeen(true);
    setUnlocked(true);
    const room = roomSceneRef.current;
    if (room?.usable) room.setOpen(true);
    else setLanded(true); // the paper has not arrived yet: open the ticket plainly
  }, []);

  const showCue = useCallback((on: boolean) => {
    const cue = cueRef.current;
    if (cue) cue.dataset.on = on ? "true" : "false";
    if (on) return;
    // Departure: the words go at once, and an open bill flies home by itself.
    billRef.current.open = false;
    setBillOpen(false);
    if (!roomSceneRef.current?.usable) setLanded(false);
    setMeshHover(false);
    setButtonHover(false);
    setButtonFocus(false);
  }, []);

  const markRoomUnavailable = useCallback(() => {
    setRoomUnavailable(true);
    showCue(false);
  }, [showCue]);

  useEffect(() => {
    const section = sectionRef.current;
    if (!section || mode !== "shot") return;
    let cancelled = false;
    let swallowRepeat = false;
    const apply = (raw: number) => {
      const progress = Math.min(1, (raw * totalRef.current - OPENING_SCREENS) / SHOT_SCREENS);
      progressRef.current = progress;
      sceneRef.current?.setProgress(progress);
    };
    const back = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || section.getBoundingClientRect().bottom <= 0) return;
      // First Escape closes an open bill and returns focus to it. The next one flies back to the globe.
      // A held key must not do both, so repeats of the press that closed it are ignored.
      if (billRef.current.open) {
        event.preventDefault();
        if (event.repeat) return;
        swallowRepeat = true;
        billRef.current.close(true);
        return;
      }
      if (event.repeat && swallowRepeat) return;
      scrollRef.current?.playTo(0, 2.6);
    };
    const release = (event: KeyboardEvent) => {
      if (event.key === "Escape") swallowRepeat = false;
    };
    window.addEventListener("keydown", back);
    window.addEventListener("keyup", release);
    void attachScroll(section, apply).then((scroll) => {
      if (cancelled) scroll.detach();
      else scrollRef.current = scroll;
    });
    return () => {
      cancelled = true;
      window.removeEventListener("keydown", back);
      window.removeEventListener("keyup", release);
      scrollRef.current?.detach();
      scrollRef.current = null;
    };
  }, [mode]);

  // If the 3D stops halfway, the long section becomes two stills. Keep the visitor at the matching one.
  useEffect(() => {
    if (failed && progressRef.current > 0.3) roomRef.current?.scrollIntoView({ behavior: "instant" });
  }, [failed]);

  useEffect(() => {
    const host = canvasRef.current;
    const section = sectionRef.current;
    const picture = pictureRef.current;
    const overlay = overlayRef.current;
    const pins = pinsRef.current;
    if (!host || !section || !overlay || !pins || !picture || !cut || mode !== "shot") return;
    let cancelled = false;
    let scene: ShotScene | null = null;
    const fail = (reason: string) => {
      if (cancelled) return;
      console.warn(`[journey] ${shot.id}: showing the stills instead (${reason})`);
      setLive(false);
      setFailed(true);
    };
    const onScreen = new IntersectionObserver(([entry]) => {
      const visible = Boolean(entry?.isIntersecting);
      scene?.setVisible(visible);
      roomSceneRef.current?.setVisible(visible);
    });
    const resizer = new ResizeObserver(() => {
      scene?.resize();
      if (roomFlags.enabled && !Number.isNaN(previous)) syncRoom3D(previous);
    });

    let previous = NaN;
    let roomNear = false;
    let roomLoading = false;
    const roomFlags = getRoom3DPreviewFlags();

    const loadRoom3D = async () => {
      roomLoading = true;
      try {
        const { RoomScene: Room3D } = await import("./room-scene");
        const roomHost = room3dRef.current;
        if (cancelled || !roomHost) return;
        const room = new Room3D(roomHost, {
          showProxies: roomFlags.showProxies,
          adaptiveGuard: !isHeld(),
          // Same sharpness as the film behind it.
          getPixelRatio: () => {
            const flight = host.querySelector("canvas");
            return flight && flight.clientWidth > 0 ? flight.width / flight.clientWidth : 0;
          },
          getTicketRect: () => {
            const card = ticketPanelRef.current?.querySelector("article")?.getBoundingClientRect();
            const stage = host.getBoundingClientRect();
            return card && card.width > 0
              ? { x: card.left - stage.left, y: card.top - stage.top, w: card.width, h: card.height }
              : null;
          },
          onHover: setMeshHover,
          onActivate: openBill,
          onLanded: setLanded,
          onUnavailable: markRoomUnavailable,
        });
        roomSceneRef.current = room;
        await room.load();
        if (!cancelled && !Number.isNaN(previous)) syncRoom3D(previous);
      } catch (error) {
        console.warn(`[journey:room3d] foreground unavailable (${error instanceof Error ? error.message : "error"})`);
        if (!cancelled) markRoomUnavailable();
      }
    };

    /** Everything in the room follows the camera's displayed position, in both directions. */
    const syncRoom3D = (progress: number) => {
      if (!roomFlags.enabled || cancelled) return;
      if (!roomLoading && progress > ROOM_LOAD_AT) void loadRoom3D();
      const stage = room3dRef.current;
      if (stage) {
        roomSceneRef.current?.setLock(progress > 0 ? lockAt(progress, stage.clientWidth, stage.clientHeight) : null);
      }
      const near = progress > TICKET_IN;
      if (near) placeCue(progress);
      roomSceneRef.current?.setNear(near);
      if (near !== roomNear) {
        roomNear = near;
        showCue(near);
      }
    };

    const start = async () => {
      try {
        await picture.decode().catch(() => {}); // the first still always comes first
        const { ShotScene: Scene } = await import("./shot-scene");
        if (cancelled) return;
        scene = new Scene(
          host,
          overlay,
          Array.from(pins.querySelectorAll("button")),
          { ...shot.assets, ...shot.cuts[cut] },
          shot.life,
          {
            onReady: () => {
              if (!cancelled) setLive(true);
            },
            onMove: (progress) => {
              if (cancelled || progress === previous) return;
              previous = progress;
              syncRoom3D(progress);
              const screens = progress * SHOT_SCREENS + OPENING_SCREENS;
              if (progress === GLOBE_START) setPhase("globe");
              else if (Math.abs(screens - TURN_SCREENS) < 0.09) setPhase("selected");
              else if (progress > TICKET_IN) setPhase("room");
              else setPhase("moving");
            },
            onFail: fail,
          },
          FILM_CUTS[cut],
          isTouchDevice(),
          !isHeld(),
        );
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
      roomSceneRef.current?.dispose();
      roomSceneRef.current = null;
      scene?.dispose();
      sceneRef.current = null;
      // The button is rendered by React and may come and go, so the live node is wanted here, not one from setup.
      // eslint-disable-next-line react-hooks/exhaustive-deps
      if (cueRef.current) cueRef.current.dataset.on = "false";
      setLive(false);
    };
  }, [mode, shot, cut, showCue, openBill, placeCue, markRoomUnavailable]);

  const titleHidden = mode === "shot" && !orbit;
  const fly = () => scrollRef.current?.playTo(TURN_SCREENS / totalRef.current, 1.8);
  // A visitor who chose Japan on the home page's globe has already said "fly" (?fly=1). Once, and only from the globe.
  useEffect(() => {
    if (!live || flownRef.current || !new URLSearchParams(window.location.search).has("fly")) return;
    flownRef.current = true;
    if (progressRef.current === GLOBE_START) scrollRef.current?.playTo(TURN_SCREENS / totalRef.current, 1.8);
  }, [live]);
  const ticket = (shown: boolean) => (
    <div
      ref={billMode ? ticketPanelRef : undefined}
      id={billMode ? ticketId : undefined}
      className={styles.ticket}
      data-shown={shown}
      data-origin={billMode ? "bill" : undefined}
      inert={!shown}
      {...(billMode ? { role: "region", "aria-label": "Dinner bill", tabIndex: -1 } : {})}
    >
      {billMode ? (
        <button type="button" className={styles.billClose} onClick={() => billRef.current.close(true)}>
          Close bill
        </button>
      ) : null}
      <StopTicket poiId={shot.poiId} />
    </div>
  );

  return (
    <section
      ref={sectionRef}
      className={styles.shot}
      data-mode={mode}
      data-live={live}
      data-arrived={arrived}
      data-locked={locked}
      style={{ "--screens": total + 1 } as CSSProperties}
      onClickCapture={(event) => {
        // The planning section must exist before the browser follows the link to it.
        if (locked && (event.target as Element).closest('a[href="#plan"]')) flushSync(() => setUnlocked(true));
      }}
      data-testid={`journey-${shot.id}`}
      aria-labelledby={`${shot.id}-title`}
    >
      <div className={styles.stage}>
        {mode === "shot" ? (
          <>
            <picture>
              <source media={TALL_WINDOW} srcSet="/journey/globe/orbit-japan.webp" />
              <img ref={pictureRef} className={styles.globePoster} src="/journey/globe/orbit.webp" alt="" fetchPriority="high" />
            </picture>
            <div ref={canvasRef} className={styles.canvas} data-live={live} data-orbit={orbit} />
            <canvas hidden={arrived} ref={overlayRef} className={styles.route} aria-hidden="true" />
            <div ref={room3dRef} className={styles.room3d} aria-hidden="true" />
            {billMode ? (
              <div ref={cueRef} className={styles.billCue} data-opened={billSeen} data-hot={hot} data-open={billOpen}>
                <button
                  ref={cueButtonRef}
                  type="button"
                  className={styles.billButton}
                  aria-expanded={billOpen}
                  aria-controls={ticketId}
                  onClick={openBill}
                  onPointerEnter={(event) => setButtonHover(event.pointerType !== "touch")}
                  onPointerLeave={() => setButtonHover(false)}
                  onFocus={(event) => setButtonFocus(event.currentTarget.matches(":focus-visible"))}
                  onBlur={() => setButtonFocus(false)}
                >
                  <Pointer size={16} strokeWidth={2} aria-hidden="true" />
                  <span>Open the bill</span>
                </button>
              </div>
            ) : null}
            <div ref={pinsRef} className={styles.pins} inert={!live || !orbit} hidden={!live || !orbit}>
              {PLACES.map((place) => (
                <button
                  key={place.id}
                  type="button"
                  disabled={!place.live}
                  onClick={fly}
                  aria-label={place.live ? "Fly to Japan" : place.name + ", " + place.sub}
                >
                  <span>
                    {place.name}
                    <small>{place.sub}</small>
                  </span>
                </button>
              ))}
            </div>
            {phase === "selected" && <p className={styles.hint}>Scroll to descend ↓</p>}
            {!orbit && (
              <button type="button" className={styles.back} onClick={() => scrollRef.current?.playTo(0, 2.6)}>
                ← Back to globe
              </button>
            )}
          </>
        ) : (
          <picture>
            <source media={`(max-aspect-ratio: ${PORTRAIT_UP_TO * 100}/100)`} srcSet={shot.still.portrait} />
            <img
              className={styles.still}
              src={shot.still.large}
              srcSet={`${shot.still.small} 1440w, ${shot.still.large} 2560w`}
              sizes="max(100vw, 178vh)"
              alt={shot.alt}
              fetchPriority="high"
              decoding="async"
            />
          </picture>
        )}
        {header}
        <div className={styles.intro} data-gone={titleHidden} inert={titleHidden}>
          <h1 id={`${shot.id}-title`} className={styles.title}>
            {mode === "shot" ? "Where to next?" : shot.place}
          </h1>
          {mode === "shot" && (
            <>
              <p>Drag the globe to look around.</p>
              <button type="button" className={styles.button} onClick={fly} disabled={!live}>
                Fly to Japan
              </button>
            </>
          )}
        </div>
        {mode === "shot" ? ticket(ticketShown) : null}
      </div>

      {mode === "shot" ? null : (
        <div ref={roomRef} className={styles.stage}>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            className={styles.still}
            src={shot.assets.room}
            alt={shot.roomAlt}
            loading="lazy"
            decoding="async"
          />
          {ticket(true)}
        </div>
      )}
    </section>
  );
}
