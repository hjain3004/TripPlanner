"use client";

import dynamic from "next/dynamic";
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { gsap } from "gsap";
import { Observer } from "gsap/Observer";
import type { GlideSnapshot, GlobeTarget } from "@/lib/motion/globe-glide-controller";
import { OPTION_A_PRESET, type LandingTuningConfig } from "@/themes/landing-japan-presets";
import type { GlobeCanvasHandle } from "./GlobeCanvas";
import { StopTicket } from "./ticket/StopTicket";
import { LandingSections } from "./sections/LandingSections";
import stopsData from "../../../public/landing/japan/stops.json";
import "./cinematic-stage.css";

const Globe = dynamic(() => import("./GlobeCanvas"), { ssr: false });
const TuningPanel = process.env.NODE_ENV === "development"
  ? dynamic(() => import("./GlobeTuningPanel"), { ssr: false }) : null;

type Chapter = "train" | "globe" | "map:tokyo" | "map:kawaguchiko" | "end" | `stop:${string}`;
type Direction = 1 | -1;
type Move = { from: Chapter; to: Chapter; direction: Direction; bridge: Chapter | null };
type Viewport = { width: number; height: number; dpr: number };
type Timing = { window: number; dissolve: number; dive: number; settle: number };
const INITIAL_TIMING: Timing = { window: 1.6, dissolve: 1.4, dive: 1.2, settle: 0.8 };
const JOURNEY: Chapter[] = ["train", "globe", "stop:japan-flight", "map:tokyo",
  "stop:tokyo-stay", "stop:tokyo-dining", "stop:kawaguchiko-transit",
  "stop:kawaguchiko-lakeshore", "stop:kawaguchiko-dining", "stop:tokyo-final-walk",
  "stop:japan-return", "end"];
const INITIAL_SNAPSHOT: GlideSnapshot = { progress: 0, velocity: 0, target: 0,
  isMoving: false, settledAt: 0, phaseLabel: "invitation", activeSpace: "globe" };
const stopFor = (chapter: Chapter) => stopsData.stops.find(s => chapter === `stop:${s.poi_id}`);
const mapFor = (chapter: Chapter): "tokyo" | "kawaguchiko" | null => {
  if (chapter === "map:tokyo") return "tokyo";
  if (chapter === "map:kawaguchiko") return "kawaguchiko";
  const stop = stopFor(chapter);
  return stop?.map === "tokyo" || stop?.map === "kawaguchiko" ? stop.map : null;
};
const titleFor = (id: string) => ({
  "japan-flight": "Arrive in Japan", "tokyo-stay": "Your Tokyo stay", "tokyo-dining": "Dinner in Tokyo",
  "kawaguchiko-transit": "The train to Kawaguchiko", "kawaguchiko-lakeshore": "A walk by the lake",
  "kawaguchiko-dining": "Dinner near the lake", "tokyo-final-walk": "One last Tokyo walk",
  "japan-return": "The journey home", "go-to-kawaguchiko-map": "Lake Kawaguchiko",
} as Record<string, string>)[id] ?? id;
const imageFor = (chapter: Chapter, large: boolean) => {
  if (chapter === "train") return `/landing/train-window-poster-${large ? 2560 : 1600}.webp`;
  if (chapter === "globe") return "/globe/japan-globe-desktop.webp";
  // The supplied dinner still contains spring blossoms; reuse the Tokyo model until a seasonal replacement exists.
  if (chapter === "stop:tokyo-dining") return stopsData.maps.tokyo.image;
  if (chapter === "map:tokyo") return stopsData.maps.tokyo.image;
  if (chapter === "map:kawaguchiko") return stopsData.maps.kawaguchiko.image;
  return stopFor(chapter)?.scene ?? "";
};
function coverPoint(view: Viewport, x: number, y: number) {
  const scale = Math.max(view.width / 16, view.height / 9);
  return { x: (view.width - 16 * scale) / 2 + 16 * scale * x,
    y: (view.height - 9 * scale) / 2 + 9 * scale * y };
}
function ticketPosition(view: Viewport, area: number[]) {
  const a = coverPoint(view, area[0] ?? 0.04, area[1] ?? 0.06);
  const b = coverPoint(view, area[2] ?? 0.44, area[3] ?? 0.4);
  const left = Math.max(16, Math.min(view.width - 180, a.x));
  return { left, top: Math.max(60, a.y), width: Math.max(170, Math.min(view.width - left - 16, b.x - a.x)) };
}
async function decodeImage(src: string) {
  if (!src) return;
  const image = new Image();
  image.src = src;
  if (image.decode) await image.decode();
  else await new Promise<void>((resolve, reject) => { image.onload = () => resolve(); image.onerror = () => reject(); });
}

interface SceneProps {
  chapter: Chapter; view: Viewport; reduced: boolean; resting: boolean; tuning: LandingTuningConfig;
  onHotspot: (id: string) => void; onGlobe: (handle: GlobeCanvasHandle) => void;
  onSnapshot: (snapshot: GlideSnapshot) => void; onFallback: (reason: string) => void;
  globeReady: boolean; fallback: boolean; videoRef: React.RefObject<HTMLVideoElement | null>;
}
function Scene({ chapter, view, reduced, resting, tuning, onHotspot, onGlobe, onSnapshot, onFallback,
  globeReady, fallback, videoRef }: SceneProps) {
  const large = view.width * view.dpr > 1600;
  const image = imageFor(chapter, large);
  const stop = stopFor(chapter);
  const map = mapFor(chapter);
  const isMap = chapter.startsWith("map:") && map !== null;
  const points: Record<string, number[]> = isMap ? stopsData.maps[map].hotspots : {};
  const mapRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!isMap || reduced || !resting || !mapRef.current) return;
    const ctx = gsap.context(() => { gsap.fromTo(mapRef.current, { scale: 1 }, { scale: 1.03, duration: 14, ease: "sine.inOut", repeat: -1, yoyo: true }); }, mapRef);
    return () => ctx.revert();
  }, [isMap, reduced, resting, chapter]);
  return <>
    {chapter === "train" ? (reduced
      ? <img className="cinema-photo" src={image} alt="A train window looking over a sunflower field" />
      : <video ref={videoRef} className="cinema-cover" src={`/landing/train-window-loop-${large ? 2560 : 1600}.mp4`}
          poster={image} autoPlay loop muted playsInline preload="metadata" aria-label="A moving view through a train window" />)
      : chapter === "globe" ? <div className="cinema-globe">
          <img className="cinema-photo cinema-globe-fallback" src={image} alt="A globe showing Japan" style={{ opacity: globeReady && !fallback && !reduced ? 0 : 1 }} />
          <button type="button" className="cinema-button cinema-select-japan" onClick={() => onHotspot("japan-flight")}>Explore Japan</button>
          {!reduced && !fallback ? <div className="cinema-globe-canvas" style={{ opacity: globeReady ? 1 : 0 }}><Globe tuning={tuning} initialTarget={0} onReady={onGlobe}
            onSnapshot={onSnapshot} onFallback={onFallback} /></div> : null}
        </div>
      : image ? <div ref={mapRef} className={isMap ? "cinema-map" : "cinema-photo"}>
          <img className="cinema-photo" src={image} alt={isMap ? `${map === "tokyo" ? "Tokyo" : "Kawaguchiko"} miniature` : titleFor(stop?.poi_id ?? "Japan")} />
          {isMap && Object.entries(points).map(([id, xy]) => {
            const p = coverPoint(view, xy[0] ?? 0, xy[1] ?? 0);
            return <button key={id} type="button" className="cinema-hotspot" style={{ left: p.x, top: p.y }}
              data-testid={view.width > 640 ? `hotspot-${id}` : undefined} onClick={() => onHotspot(id)} aria-label={titleFor(id)}>
              <span className="cinema-hotspot-dot" aria-hidden="true" />
              <span className="cinema-hotspot-label">{titleFor(id)}</span>
            </button>;
          })}
          {isMap && view.width <= 640 ? <div className="cinema-map-list" data-native-scroll="true" aria-label="Places on this map">
            {Object.keys(points).map(id => <button key={id} type="button" data-testid={`hotspot-${id}`} onClick={() => onHotspot(id)}>{titleFor(id)}</button>)}
          </div> : null}
        </div> : null}
    {stop ? <div className="cinema-ticket" data-ticket data-native-scroll="true"
      style={ticketPosition(view, stop.ticket_area)}>
        <StopTicket poiId={stop.poi_id} />
      </div> : null}
  </>;
}

export function JapanLandingClient({ fontClasses }: { fontClasses: string }) {
  const stageRef = useRef<HTMLDivElement>(null);
  const fromRef = useRef<HTMLDivElement>(null);
  const toRef = useRef<HTMLDivElement>(null);
  const bridgeRef = useRef<HTMLDivElement>(null);
  const hazeRef = useRef<HTMLDivElement>(null);
  const videoRef = useRef<HTMLVideoElement>(null);
  const globeRef = useRef<GlobeCanvasHandle | null>(null);
  const timelineRef = useRef<gsap.core.Timeline | null>(null);
  const chapterRef = useRef<Chapter>("train");
  const movingRef = useRef(false);
  const prepareToken = useRef(0);
  const directionRef = useRef<Direction>(1);
  const mapReturnRef = useRef<Chapter>("stop:tokyo-stay");
  const scrollObserver = useRef<Observer | null>(null);
  const [chapter, setChapter] = useState<Chapter>("train");
  const [move, setMove] = useState<Move | null>(null);
  const [moving, setMoving] = useState(false);
  const [view, setView] = useState<Viewport>({ width: 1512, height: 982, dpr: 1 });
  const [reduced, setReduced] = useState(false);
  const [globeReady, setGlobeReady] = useState(false);
  const [fallback, setFallback] = useState(false);
  const [error, setError] = useState("");
  const [tuning, setTuning] = useState(OPTION_A_PRESET);
  const [timing, setTiming] = useState(INITIAL_TIMING);
  const [snapshot, setSnapshot] = useState(INITIAL_SNAPSHOT);

  useEffect(() => {
    const media = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => { setView({ width: window.innerWidth, height: window.innerHeight, dpr: window.devicePixelRatio || 1 }); setReduced(media.matches); };
    update(); window.addEventListener("resize", update); media.addEventListener("change", update);
    return () => { window.removeEventListener("resize", update); media.removeEventListener("change", update); };
  }, []);

  const nextChapter = useCallback((current: Chapter, direction: Direction): Chapter => {
    if (current === "map:kawaguchiko") return direction > 0 ? mapReturnRef.current : "map:tokyo";
    if (current === "map:tokyo" && direction > 0 && mapReturnRef.current !== "stop:tokyo-stay") {
      const target = mapReturnRef.current; mapReturnRef.current = "stop:tokyo-stay"; return target;
    }
    const index = JOURNEY.indexOf(current);
    return JOURNEY[Math.max(0, Math.min(JOURNEY.length - 1, index + direction))] ?? current;
  }, []);

  const navigate = useCallback((target: Chapter, direction: Direction) => {
    const running = timelineRef.current;
    if (movingRef.current) {
      if (running && direction !== directionRef.current) {
        directionRef.current = direction;
        if (running.reversed()) running.play(); else running.reverse();
      } else if (!running && direction !== directionRef.current) {
        prepareToken.current++; movingRef.current = false; setMoving(false);
      }
      return;
    }
    const from = chapterRef.current;
    if (target === "globe" && from !== "globe") setGlobeReady(false);
    if (target === from) return;
    if (from === "end") window.scrollTo({ top: 0, behavior: "instant" });
    const fromMap = mapFor(from), targetMap = mapFor(target);
    const bridge: Chapter | null = from.startsWith("stop:") && target.startsWith("stop:") &&
      fromMap && targetMap && fromMap !== targetMap ? `map:${targetMap}` : null;
    movingRef.current = true; directionRef.current = direction; setMoving(true); setError("");
    const token = ++prepareToken.current;
    const large = view.width * view.dpr > 1600;
    Promise.all([decodeImage(imageFor(target, large)), bridge ? decodeImage(imageFor(bridge, large)) : Promise.resolve()])
      .then(() => { if (token === prepareToken.current) setMove({ from, to: target, direction, bridge }); })
      .catch(() => { if (token === prepareToken.current) { movingRef.current = false; setMoving(false); setError("This scene could not be loaded. Please try again."); } });
  }, [view]);
  const step = useCallback((direction: Direction) => {
    navigate(nextChapter(chapterRef.current, direction), direction);
  }, [navigate, nextChapter]);
  const stepRef = useRef(step); useEffect(() => { stepRef.current = step; }, [step]);

  useEffect(() => {
    gsap.registerPlugin(Observer);
    let lastGesture = 0;
    const observer = Observer.create({ target: window, type: "wheel,touch", tolerance: 24,
      preventDefault: true, allowClicks: true, ignore: "[data-native-scroll]",
      onChangeY(self) {
        const direction: Direction = (self.event?.type.startsWith("touch") ? self.deltaY < 0 : self.deltaY > 0) ? 1 : -1;
        const now = performance.now();
        if (now - lastGesture < 800 && (!movingRef.current || direction === directionRef.current)) return;
        lastGesture = now; stepRef.current(direction);
      },
    });
    scrollObserver.current = observer;
    const onKey = (event: KeyboardEvent) => {
      if (chapterRef.current === "end" || event.defaultPrevented || event.altKey || event.metaKey || event.ctrlKey) return;
      const target = event.target as HTMLElement | null;
      if (target?.closest("input, textarea, select, [contenteditable], [data-native-scroll]")) return;
      if (["ArrowDown", "ArrowRight", "PageDown"].includes(event.key)) { event.preventDefault(); stepRef.current(1); }
      if (["ArrowUp", "ArrowLeft", "PageUp"].includes(event.key)) { event.preventDefault(); stepRef.current(-1); }
    };
    window.addEventListener("keydown", onKey);
    return () => { observer.kill(); scrollObserver.current = null; window.removeEventListener("keydown", onKey); timelineRef.current?.kill(); };
  }, []);

  useEffect(() => {
    if (chapter === "end") scrollObserver.current?.disable(); else scrollObserver.current?.enable();
    if (chapter === "train" && !reduced) void videoRef.current?.play().catch(() => {});
    else videoRef.current?.pause();
  }, [chapter, reduced]);

  useEffect(() => {
    if (chapter !== "end" || reduced) return;
    let active = true; let raf = 0; let dispose = () => {};
    void import("lenis").then(({ default: Lenis }) => {
      if (!active) return;
      const lenis = new Lenis();
      const tick = (time: number) => { lenis.raf(time); raf = requestAnimationFrame(tick); };
      raf = requestAnimationFrame(tick);
      dispose = () => { cancelAnimationFrame(raf); lenis.destroy(); };
    });
    return () => { active = false; dispose(); };
  }, [chapter, reduced]);

  useEffect(() => {
    if (moving || chapter === "end") return;
    const next = nextChapter(chapter, 1);
    void decodeImage(imageFor(next, view.width * view.dpr > 1600)).catch(() => {});
  }, [chapter, moving, nextChapter, view]);

  useLayoutEffect(() => {
    if (!move || !fromRef.current || !toRef.current || !hazeRef.current) return;
    const from = fromRef.current, to = toRef.current, haze = hazeRef.current, bridge = bridgeRef.current;
    const incomingTicket = to.querySelector<HTMLElement>("[data-ticket]");
    const outgoingTicket = from.querySelector<HTMLElement>("[data-ticket]");
    const ctx = gsap.context(() => {
      const finish = (destination: Chapter) => {
        timelineRef.current = null; movingRef.current = false; chapterRef.current = destination;
        if (destination === "globe") setGlobeReady(false);
        setChapter(destination); setMove(null); setMoving(false);
        if (destination === "end") requestAnimationFrame(() => document.getElementById("landing-sections")?.scrollIntoView());
      };
      const tl = gsap.timeline({ paused: true, defaults: { ease: "power2.inOut" },
        onComplete: () => finish(move.to), onReverseComplete: () => finish(move.from) });
      timelineRef.current = tl;
      tl.set(to, { autoAlpha: 0, scale: 1 }).set(haze, { autoAlpha: 0 });
      if (incomingTicket) tl.set(incomingTicket, { autoAlpha: 0, y: reduced ? 0 : 16 });
      if (outgoingTicket) tl.to(outgoingTicket, { autoAlpha: 0, duration: reduced ? 0.01 : 0.25 }, 0);
      const start = outgoingTicket ? 0.25 : 0;
      if (move.from === "train" && move.to === "globe" && !reduced) {
        const origin = coverPoint(view, (0.1265 + 0.8743) / 2, (0.1094 + 0.8620) / 2);
        tl.set(from, { transformOrigin: `${origin.x}px ${origin.y}px` }, start)
          .to(from, { scale: 1.48, duration: timing.window }, start)
          .to(haze, { autoAlpha: 0.8, duration: 0.7 }, start + 0.9)
          .to(to, { autoAlpha: 1, duration: 0.8 }, start + 1.15)
          .to(haze, { autoAlpha: 0, duration: 0.8 }, start + 1.45);
      } else if (move.from === "globe" && move.to === "train" && !reduced) {
        const origin = coverPoint(view, (0.1265 + 0.8743) / 2, (0.1094 + 0.8620) / 2);
        tl.set(to, { scale: 1.48, transformOrigin: `${origin.x}px ${origin.y}px` }, start)
          .to(haze, { autoAlpha: 0.8, duration: 0.6 }, start)
          .to(to, { autoAlpha: 1, duration: 0.8 }, start + 0.3)
          .to(haze, { autoAlpha: 0, duration: 0.8 }, start + 0.75)
          .to(to, { scale: 1, duration: timing.window }, start + 0.5);
      } else if (move.from === "globe" && move.to.startsWith("stop:") && !reduced) {
        const cursor = { progress: 0 };
        tl.to(cursor, { progress: 1, duration: 1.8, onUpdate: () => globeRef.current?.snapToProgress(cursor.progress) }, start)
          .to(haze, { autoAlpha: 0.95, duration: timing.dissolve / 2 }, start + 1.1)
          .to(to, { autoAlpha: 1, duration: 0.6 }, start + 1.5)
          .to(haze, { autoAlpha: 0, duration: timing.dissolve / 2 }, start + 1.8);
      } else if (move.to === "globe" && move.from.startsWith("stop:") && !reduced) {
        const cursor = { progress: 1 };
        tl.to(haze, { autoAlpha: 0.95, duration: timing.dissolve / 2 }, start)
          .to(to, { autoAlpha: 1, duration: 0.6 }, start + 0.4)
          .to(haze, { autoAlpha: 0, duration: timing.dissolve / 2 }, start + 0.7)
          .to(cursor, { progress: 0, duration: 1.8, onUpdate: () => globeRef.current?.snapToProgress(cursor.progress) }, start + 0.4);
      } else if (bridge && !reduced) {
        const nextHotspot = bridge.querySelector<HTMLElement>(`[data-testid="hotspot-${move.to.slice(5)}"] .cinema-hotspot-dot`);
        if (nextHotspot) tl.fromTo(nextHotspot, { scale: 1 }, { scale: 1.35, duration: 0.35, repeat: 1, yoyo: true }, start + 0.7);
        tl.set(bridge, { autoAlpha: 0 }).to(haze, { autoAlpha: 0.85, duration: 0.45 }, start)
          .to(bridge, { autoAlpha: 1, duration: 0.4 }, start + 0.3)
          .to(haze, { autoAlpha: 0, duration: 0.4 }, start + 0.6)
          .to(bridge, { scale: 1.08, duration: 1.2 }, start + 0.6)
          .to(haze, { autoAlpha: 0.85, duration: 0.4 }, start + 1.65)
          .to(to, { autoAlpha: 1, duration: 0.4 }, start + 1.85)
          .to(haze, { autoAlpha: 0, duration: 0.5 }, start + 2.1);
      } else {
        const duration = reduced ? 0.2 : timing.dissolve;
        const fromMap = mapFor(move.from);
        const stop = stopFor(move.to);
        const hotspotId = stop?.poi_id ?? (move.from === "map:tokyo" && move.to === "map:kawaguchiko" ? "go-to-kawaguchiko-map" : undefined);
        const hotspot = fromMap && hotspotId ? (stopsData.maps[fromMap].hotspots as Record<string, number[]>)[hotspotId] : null;
        if (hotspot && !reduced) {
          const p = coverPoint(view, hotspot[0] ?? 0.5, hotspot[1] ?? 0.5);
          tl.set(from, { transformOrigin: `${p.x}px ${p.y}px` }, start)
            .to(from, { scale: 1.6, duration: timing.dive }, start)
            .to(haze, { autoAlpha: 0.9, duration: 0.6 }, start + timing.dive * 0.55)
            .set(to, { scale: 1.04 }, start)
            .to(to, { autoAlpha: 1, scale: 1, duration: timing.settle }, start + timing.dive * 0.85)
            .to(haze, { autoAlpha: 0, duration: 0.6 }, start + timing.dive);
        } else {
          tl.to(haze, { autoAlpha: reduced ? 0 : 0.55, duration: duration / 2 }, start)
            .to(to, { autoAlpha: 1, duration }, start)
            .to(haze, { autoAlpha: 0, duration: duration / 2 }, start + duration / 2);
        }
      }
      if (incomingTicket) tl.to(incomingTicket, { autoAlpha: 1, y: 0, duration: reduced ? 0.01 : 0.5 }, ">+=0.3");
      tl.play();
    }, stageRef);
    return () => { ctx.revert(); timelineRef.current = null; };
  }, [move, reduced, timing, view]);

  const skip = useCallback(() => {
    prepareToken.current++; timelineRef.current?.kill(); timelineRef.current = null;
    movingRef.current = false; chapterRef.current = "end"; setMove(null); setMoving(false); setChapter("end");
    requestAnimationFrame(() => document.getElementById("landing-sections")?.scrollIntoView());
  }, []);
  const hotspot = useCallback((id: string) => {
    if (id === "go-to-kawaguchiko-map") { mapReturnRef.current = "stop:kawaguchiko-transit"; navigate("map:kawaguchiko", 1); }
    else navigate(`stop:${id}`, 1);
  }, [navigate]);
  const backMap = useCallback(() => {
    const map = mapFor(chapterRef.current) ?? "tokyo";
    mapReturnRef.current = chapterRef.current;
    navigate(`map:${map}`, -1);
  }, [navigate]);
  const sceneProps = { view, reduced, tuning, onHotspot: hotspot,
    onGlobe: (handle: GlobeCanvasHandle) => { globeRef.current = handle; setGlobeReady(true); },
    onSnapshot: setSnapshot, onFallback: () => setFallback(true), globeReady, fallback, videoRef };

  return <div className={`${fontClasses} cinema-page`}>
    <div ref={stageRef} className="cinema-stage" data-testid="landing-stage" data-chapter={chapter} data-moving={moving ? "true" : "false"}>
      <div ref={fromRef} className="cinema-layer" inert={moving}><Scene chapter={move?.from ?? chapter} resting={!move} {...sceneProps} /></div>
      {move?.bridge ? <div ref={bridgeRef} className="cinema-layer" aria-hidden="true" inert><Scene chapter={move.bridge} resting={false} {...sceneProps} /></div> : null}
      {move ? <div ref={toRef} className="cinema-layer" inert><Scene chapter={move.to} resting={false} {...sceneProps} /></div> : null}
      <div ref={hazeRef} className="cinema-haze" />
      <div className="cinema-brand">TripWise</div>
      <a href="#landing-sections" className="cinema-skip" data-testid="landing-skip" onClick={(event) => { event.preventDefault(); skip(); }}>Skip intro</a>
      {chapter === "train" && !move ? <div className="cinema-intro"><div><h1>Take the scenic route.</h1><p>A trip that knows which card to use.</p></div>
        </div> : null}
      {chapter === "end" ? null : chapter !== "train" ? <div className="cinema-controls">
        <button type="button" className="cinema-button" data-testid="landing-prev" onClick={() => step(-1)}>Previous</button>
        <button type="button" className="cinema-button" data-testid="landing-next" onClick={() => step(1)}>Next</button>
      </div> : <div className="cinema-controls"><button type="button" className="cinema-button" data-testid="landing-prev" onClick={() => step(-1)} disabled={!moving}>Previous</button>
        <button type="button" className="cinema-button" data-testid="landing-next" onClick={() => step(1)}>Begin the journey</button></div>}
      {chapter.startsWith("stop:") ? <button type="button" className="cinema-button cinema-back-map" data-testid="back-to-map" onClick={backMap}>Back to map</button> : null}
      {error ? <div className="cinema-error" role="status">{error}</div> : null}
      {TuningPanel ? <TuningPanel config={tuning} snapshot={snapshot} rendererStatus={fallback ? "static" : globeReady ? "ready" : "loading"}
        onChange={setTuning} onReset={() => { setTuning(OPTION_A_PRESET); setTiming(INITIAL_TIMING); }}
        onSetTarget={(target: GlobeTarget) => globeRef.current?.snapTo(target)} onSnapProgress={(p: number) => globeRef.current?.snapToProgress(p)}
        stageTiming={timing} onStageTimingChange={setTiming} /> : null}
    </div>
    <main id="landing-sections">{chapter === "end" && !moving ? <button className="cinema-return" type="button" data-testid="landing-prev" onClick={() => navigate("stop:japan-return", -1)}>← Return to the journey</button> : null}<LandingSections onOpenStop={(poiId) => {
      const target: Chapter = `stop:${poiId}`;
      if (!stopFor(target)) return;
      const token = ++prepareToken.current;
      void decodeImage(imageFor(target, view.width * view.dpr > 1600)).then(() => {
        if (token !== prepareToken.current) return;
        timelineRef.current?.kill(); timelineRef.current = null;
        movingRef.current = false; setMoving(false); setMove(null); chapterRef.current = target;
        setChapter(target); window.scrollTo({ top: 0, behavior: "instant" });
      }).catch(() => { setError("This scene could not be loaded. Please try again."); });
    }} /></main>
  </div>;
}
