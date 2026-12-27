import type { CabinScene, Wall } from "../cabin/cabin-scene";
import type { CityScene } from "../city/city-scene";
import { freeContext } from "../free-context";
import { GLOBE_OVERLAY_FRAGMENT } from "../globe-shader";
import { GlobeScene } from "../globe-scene";
import { PictureFilm } from "../picture-film";
import { Flight } from "./opening-flight";
import { CABIN, CABIN_CITY, REST, TURN_SCREENS, WAIT_AT, WINDOW_SCREENS, cabinAt, cityAt, cover, focusAt, frameAway, openingAt, screensAtFall, screensAtFlight, windowScreens } from "./opening-path";
import { homeOf, type Opening, type OpeningCut } from "./openings";

const MAX_WIDTH = 2560;
/** Hides the steps in smooth skies. In shades out of 255, too fine to see as grain. */
const GRAIN = 1.6;
/** Loading makes the first seconds slow. That says nothing about the machine. */
const SETTLE_IN_MS = 4000;
const HOPELESS_FRAME_MS = 60;
/** With the cabin: seconds the shade takes, and the way out through the glass to fly around. */
const SHADE_SECONDS = 1.3;
const OUT_SECONDS = 2.8;
/** A touch of the wheel in the seat is not setting off. */
const SET_OFF = 0.08;
/** A page that moves this far was moved by hand, so the visitor wants to go on along the flight. In screens. */
const MOVED = 0.15;
/** The camera starts towards the Earth while the window is still passing. */
const LEAVE_FROM = 0.9;
const unit = (t: number) => Math.max(0, Math.min(1, t));
const soft = (t: number) => t * t * (3 - 2 * t);

type Events = {
  onReady: () => void;
  onScreens: (screens: number) => void;
  /** How much of the film is there, 0 to 1, while the clouds wait for it. Null when nothing waits. */
  onHold: (loaded: number | null) => void;
  /** The flight by itself wants to be here. The page scrolls there, so scrolling by hand can take over at any point. */
  onFlight: (screens: number, done: boolean) => void;
  onFail: (reason: string) => void;
  /** Google's city is not there. The flight goes on to the film, if there is one. */
  onCityFail: (reason: string) => void;
  /** Who owns the pictures of the city on screen. */
  onCredits: (text: string) => void;
  /** With the cabin, every frame. */
  onCabin?: (view: CabinState) => void;
};
export type CabinState = {
  /** For the words on the wall; null while the wall is out of sight. */
  wall: Wall;
  /** 0 in a seat, 1 outside. */
  push: number;
  /** The last seat and its light, not the first. */
  home: boolean;
  /** 0 over the city, 1 all the way back up in the seat. */
  climb: number;
  /** A point of the city's flight, 0 to 1; null while no city is in sight. */
  flight: number | null;
  roaming: boolean;
  /** The visitor has the city to themselves, in the middle of the flight or where it ends. */
  loose: boolean;
  /** The flight has no more to show. */
  landed: boolean;
};
/** What a live city needs: Google's key, and the labels of its places. */
type CityHelp = { key: string; names: () => HTMLElement[] };

/** The globe and the clouds over a destination's film. Everything depends only on scroll, except the globe at the start. */
export class OpeningScene {
  private readonly canvas = document.createElement("canvas");
  private readonly gl: WebGL2RenderingContext;
  /** Null while the destination has no film: only sky lies behind the clouds. */
  private film: PictureFilm | null = null;
  private filmAbort = new AbortController();
  /** A live city in place of a film, on its own canvas under this one. */
  private city: CityScene | null = null;
  private cityAsked = false;
  private screens: number | null = null;
  private readonly sky: readonly number[];
  private readonly globe: GlobeScene;
  private readonly abort = new AbortController();
  private ready = false;
  private visible = false;
  private held: number | null = null;
  private flight: Flight | null = null;
  private target = 0;
  private shown = 0;
  private raf = 0;
  private last = 0;
  private readyAt = 0;
  /** With the cabin: the shade, a direct way back to the seat, and the way out to fly around. */
  private shade = { shut: 1, from: 1, to: 1, at: 1 };
  private shortcut: { at: number; seconds: number } | null = null;
  private roaming = false;
  private loose = false;
  private out = 0;
  private slowSum = 0;
  private slowCount = 0;

  constructor(
    private readonly host: HTMLElement,
    private readonly overlay: HTMLCanvasElement,
    pins: HTMLElement[],
    places: readonly { lat: number; lon: number }[],
    private opening: Opening,
    private cut: OpeningCut | null,
    /** What the globe shows first. */
    home: { lat: number; lon: number },
    /** More than one destination: the globe then comes back above the last one. */
    private readonly many: boolean,
    private readonly events: Events,
    /** Off only for rendering tests on machines without a graphics card. */
    private readonly adaptive: boolean,
    private readonly cityHelp: CityHelp | null = null,
    /** The plane cabin around it all. The flight then begins and ends in a seat. */
    private readonly cabin: CabinScene | null = null,
  ) {
    const gl = this.canvas.getContext("webgl2", { antialias: false, alpha: true, powerPreference: "high-performance" });
    if (!gl) throw new Error("WebGL2 unavailable");
    this.gl = gl;
    this.canvas.setAttribute("aria-hidden", "true");
    gl.bindVertexArray(gl.createVertexArray());
    this.useFilm();
    const sky = getComputedStyle(overlay).getPropertyValue("--jr-stage").trim();
    this.sky = [1, 3, 5].map((at) => parseInt(sky.slice(at, at + 2), 16) / 255);
    this.globe = new GlobeScene(gl, overlay, pins, GLOBE_OVERLAY_FRAGMENT, opening, places, home);
    if (cabin) this.globe.lean();
    else this.globe.bindDrag(this.canvas, () => this.shown === 0);
    this.canvas.addEventListener("webglcontextlost", (event) => {
      event.preventDefault();
      this.fail("graphics context lost");
    }, { signal: this.abort.signal });
    document.addEventListener("visibilitychange", this.resetSpeed, { signal: this.abort.signal });
    host.append(this.canvas);
    this.resize();
  }

  async load(): Promise<void> {
    await this.globe.load();
    if (this.abort.signal.aborted) return;
    this.ready = true;
    this.readyAt = performance.now();
    this.draw(0);
    this.events.onReady();
    this.setScreens(this.target);
  }

  /** Another destination, while the globe is shown. The film of the last one is let go. */
  choose(opening: Opening, cut: OpeningCut | null): void {
    if (opening === this.opening) return;
    const samePlace = opening.id === this.opening.id;
    this.opening = opening;
    this.cut = cut;
    this.useFilm();
    this.globe.aim(opening);
    if (samePlace && this.flight) this.flight = this.flight.with(this.screens, this.cabin ? CABIN : undefined);
  }

  setScreens(screens: number): void {
    if (screens !== this.target) this.film?.moved();
    if (Math.abs(screens - this.target) > MOVED) this.loose = false;
    this.target = screens;
    // Nobody downloads the film before setting off.
    if (this.ready && screens > (this.cabin ? SET_OFF : 0)) {
      this.film?.ask();
      void this.openCity();
    }
    this.wake();
  }

  /** Plays the whole opening by itself, from the globe. */
  fly(): void {
    this.flight = this.newFlight();
    this.wake();
  }

  /** With the cabin: back to the flight after a look around, and on from where it was left. */
  goOn(): void {
    if (!this.live) return;
    this.loose = false;
    this.flight = this.newFlight().from(this.shown);
    this.wake();
  }

  /** Goes along the flight path to a point of the city's flight, 0 to 1, and flies on from there. */
  flyFrom(share: number): void {
    if (!this.live) return;
    this.loose = false;
    this.flight ??= this.newFlight().from(this.shown);
    this.flight.hopTo(WINDOW_SCREENS + screensAtFlight(share, this.live.screens));
    this.wake();
  }

  /** With the cabin: turns the Earth outside to a place. */
  look(place: { lat: number; lon: number }): void {
    this.globe.look(place);
  }

  /** With the cabin: moves the shade. Resolves when it has stopped. */
  setShade(shut: boolean): Promise<void> {
    this.shade = { ...this.shade, from: this.shade.shut, to: shut ? 1 : 0, at: 0 };
    this.wake();
    return new Promise((resolve) => setTimeout(resolve, SHADE_SECONDS * 1000 + 60));
  }

  /** With the cabin: straight back to the seat from anywhere over the city. False when the city is not in sight. */
  toSeat(): boolean {
    const { live, city } = this;
    if (!live || !city || !this.overCity(cabinAt(this.shown, this.screens).inner)) return false;
    city.climbFromHere();
    this.flight = null;
    this.roaming = this.loose = false;
    this.out = 0;
    this.shortcut = { at: 0, seconds: 6.5 };
    this.shown = this.target = windowScreens(this.screens) - REST;
    this.events.onFlight(this.shown, false);
    this.wake();
    return true;
  }

  /** With the cabin: out through the glass, to look around the city freely. */
  roam(): void {
    this.roaming = true;
    this.wake();
  }

  /** With the cabin: back to the first seat at once. For behind a closed shade. */
  restart(): void {
    this.flight = this.shortcut = null;
    this.roaming = this.loose = false;
    this.out = this.shown = this.target = 0;
    this.city?.seated();
  }

  /** Flies on to one of the city's places. */
  visit(id: string): void {
    this.city?.visit(id);
  }

  /** Up and away from a live city, while the page goes back to the globe. */
  leave(): void {
    this.city?.leave();
  }

  /** The visitor takes over. */
  stopFlight(): void {
    this.flight = null;
  }

  setVisible(visible: boolean): void {
    this.visible = visible;
    this.resetSpeed();
    this.wake();
  }

  resize(): void {
    const { clientWidth, clientHeight } = this.host;
    if (!clientWidth || !clientHeight) return;
    const width = Math.min(MAX_WIDTH, Math.round(clientWidth * Math.min(devicePixelRatio || 1, 2)));
    this.canvas.width = width;
    this.canvas.height = Math.round((width * clientHeight) / clientWidth);
    this.city?.resize();
    this.cabin?.resize();
    if (this.ready) this.draw(0);
  }

  dispose(): void {
    this.abort.abort();
    cancelAnimationFrame(this.raf);
    this.globe.dispose();
    this.filmAbort.abort();
    this.film?.dispose();
    this.city?.dispose();
    this.cabin?.dispose();
    freeContext(this.gl);
    this.canvas.remove();
  }

  private newFlight(): Flight {
    // From the cabin the Earth turns to the place while the camera is still on its way out through the window.
    return new Flight(this.screens, this.cabin ? 0 : this.globe.away(), this.live?.seconds, this.cabin ? (this.live ? CABIN_CITY : CABIN) : undefined);
  }

  /** Where the page is in the flight itself, without the cabin's parts before and after. */
  private inside(screens: number): number {
    return this.cabin ? cabinAt(screens, this.screens).inner : screens;
  }

  private overCity(inner: number): boolean {
    return this.live !== undefined && cityAt(inner, this.live.screens).clear > 0;
  }

  /** The city to fly through, if this visitor can have it. */
  private get live() {
    return this.cityHelp ? this.opening.city : undefined;
  }

  /** Google counts one use from here, so it waits until a visitor has set off. */
  private async openCity(): Promise<void> {
    const { live, cityHelp } = this, { signal } = this.filmAbort;
    if (!live || !cityHelp || this.cityAsked) return;
    this.cityAsked = true;
    const fail = (reason: string) => { if (!signal.aborted) this.events.onCityFail(reason); };
    try {
      const { CityScene: Scene } = await import("../city/city-scene");
      if (signal.aborted) return;
      this.city = new Scene(this.host, live, cityHelp.key, cityHelp.names(), { onCredits: this.events.onCredits, onFail: fail, onTake: this.cabin ? this.take : undefined });
      this.wake();
    } catch (error) {
      fail(error instanceof Error ? error.message : "3D city unavailable");
    }
  }

  /** The visitor takes hold of the view. Not before the clouds have parted, and not on the way up to the seat. */
  private readonly take = (): boolean => {
    const { inner, climb } = cabinAt(this.shown, this.screens);
    if (!this.live || this.shortcut || this.flight?.heading != null || climb > 0 || cityAt(inner, this.live.screens).clear < 1) return false;
    this.flight = null;
    this.loose = true;
    this.events.onFlight(this.shown, true);
    return true;
  };

  private useFilm(): void {
    this.filmAbort.abort();
    this.film?.dispose();
    this.city?.dispose();
    this.city = null;
    this.cityAsked = false;
    const { signal } = (this.filmAbort = new AbortController()), { live } = this, cut = live ? null : this.cut;
    this.film = cut && new PictureFilm(this.gl, cut.film, signal, () => this.wake(), (reason) => this.fail(reason), GRAIN);
    this.screens = live ? live.screens : cut && this.opening.screens;
  }

  private fail(reason: string): void {
    if (!this.abort.signal.aborted) this.events.onFail(reason);
  }

  private wake(): void {
    if (this.abort.signal.aborted || !this.ready || !this.visible || this.raf) return;
    this.last = 0;
    this.raf = requestAnimationFrame(this.tick);
  }

  private readonly tick = (now: number) => {
    this.raf = 0;
    if (this.abort.signal.aborted || !this.visible) return;
    const elapsed = this.last ? now - this.last : 0, dt = Math.min(0.1, (elapsed || 16) / 1000);
    this.last = now;
    const progress = (this.live ? this.city?.progress : this.film?.progress) ?? null, flight = this.flight;
    const { fall } = openingAt(this.inside(this.target), this.screens);
    const waiting = (this.live ? !progress?.started : this.film !== null && !this.film.started) && fall > WAIT_AT;
    // Steps of five percent, so the words do not flicker.
    const held = waiting || flight?.waiting ? Math.floor((20 * (progress?.loaded ?? 0)) / (progress?.count || 1)) / 20 : null;
    if (held !== this.held) this.events.onHold((this.held = held));
    // While it waits, the camera hangs in the closed cloud.
    const goal = this.shortcut ? this.shown : waiting ? Math.min(this.target, (this.cabin ? WINDOW_SCREENS : 0) + screensAtFall(WAIT_AT)) : this.target;
    this.shown += (goal - this.shown) * (1 - Math.exp(-dt * 22)); // Lenis already smooths the wheel
    if (Math.abs(goal - this.shown) < 0.0002) this.shown = goal;
    this.draw(dt);
    if (this.adaptive && elapsed) this.watchSpeed(elapsed);
    if (!this.raf && !this.abort.signal.aborted) this.raf = requestAnimationFrame(this.tick);
    // Last, because moving the page wakes the scene, and that must not restart the clock of this frame.
    if (!flight || flight !== this.flight || !elapsed) return;
    const screens = flight.step(dt, progress), { done } = flight;
    if (done) {
      this.flight = null;
      this.loose = this.cabin !== null && this.live !== undefined; // the city is the visitor's now
    }
    this.events.onFlight(screens, done);
  };

  private draw(dt: number): void {
    const { gl, canvas, overlay, film } = this, inner = this.inside(this.shown), at = openingAt(inner, this.screens);
    const climb = this.cabin ? this.drawCabin(this.cabin, dt) : 0;
    if (this.many && at.fall > 0.3) this.globe.settle(homeOf(this.opening));
    film?.seek(at.film, this.shown === this.target, dt);
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.disable(gl.BLEND);
    if (this.live) {
      const { flight, clear } = cityAt(inner, this.live.screens);
      const heading = this.flight?.heading ?? null;
      this.city?.seek(flight, climb, heading === null ? null : cityAt(this.inside(heading), this.live.screens).flight);
      this.city?.setFree(this.cabin ? this.loose || this.out >= 1 : flight > 0.9995 && !this.flight && !this.city.away);
      this.city?.draw(dt, clear);
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT);
    } else if (!film) {
      const [red = 0, green = 0, blue = 0] = this.sky;
      gl.clearColor(red, green, blue, 1);
      gl.clear(gl.COLOR_BUFFER_BIT);
    } else if (at.fall > 0.4) film.draw(cover(canvas.width / canvas.height, film.aspect, focusAt(this.cut?.focus ?? this.opening.focus, at.film)));
    if (at.fall < 1) {
      gl.enable(gl.BLEND);
      gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
      this.globe.draw(this.cabin ? unit((this.shown - LEAVE_FROM) / (WINDOW_SCREENS + TURN_SCREENS - LEAVE_FROM)) : at.turn, at.fall, dt);
    } else overlay.getContext("2d")?.clearRect(0, 0, overlay.width, overlay.height);
    this.events.onScreens(this.shown);
  }

  /** Moves the shade and the frame, and says how far the camera has climbed back to the seat. */
  private drawCabin(cabin: CabinScene, dt: number): number {
    const { shade, shortcut } = this, at = cabinAt(this.shown, this.screens);
    shade.at = Math.min(1, shade.at + dt / SHADE_SECONDS);
    shade.shut = shade.from + (shade.to - shade.from) * soft(shade.at);
    let { climb, push, home } = at;
    if (shortcut) {
      shortcut.at = Math.min(1, shortcut.at + dt / shortcut.seconds);
      climb = soft(shortcut.at);
      push = frameAway(climb);
      home = true;
      if (shortcut.at >= 1) {
        this.shortcut = null;
        this.city?.seated();
        this.events.onFlight(this.shown, false); // the page may have been scrolled meanwhile
      }
    }
    this.out = this.roaming ? Math.min(1, this.out + dt / OUT_SECONDS) : 0;
    push = Math.max(push, soft(this.out));
    const wall = cabin.draw({ push, shut: shade.shut, home: home ? 1 : 0 }, dt);
    this.events.onCabin?.({
      wall, push, home, climb, roaming: this.roaming, loose: this.loose,
      landed: this.live !== undefined && climb === 0 && cityAt(at.inner, this.live.screens).flight > 0.9995,
      flight: this.live && this.overCity(at.inner) && climb === 0 ? cityAt(at.inner, this.live.screens).flight : null,
    });
    return climb;
  }

  private watchSpeed(elapsed: number): void {
    if (elapsed > 400 || performance.now() - this.readyAt < SETTLE_IN_MS) return; // a pause, not a slow frame
    this.slowSum += elapsed;
    this.slowCount += 1;
    if (this.slowSum < 1200 || this.slowCount < 6) return;
    const average = this.slowSum / this.slowCount;
    this.slowSum = this.slowCount = 0;
    if (average > HOPELESS_FRAME_MS) this.fail(`too slow (${Math.round(average)} ms per frame)`);
  }

  private readonly resetSpeed = () => {
    this.slowSum = this.slowCount = this.last = 0;
  };
}
