import type Lenis from "lenis";

export type SectionScroll = {
  /** Scrolls by itself to a point in the section, 0 to 1. */
  playTo: (progress: number, seconds: number) => void;
  /** Goes to a point at once, for a move that keeps its own time. */
  jumpTo: (progress: number) => void;
  /** Measures the section again after its length changed. */
  refresh: () => void;
  detach: () => void;
};

type Engine = { lenis: Lenis; users: number; stop: () => void };
let engine: Engine | null = null;

/**
 * Reports how far a section has been scrolled, 0 to 1. GSAP and Lenis load on first use, after the stills.
 * All sections share one Lenis, so the page has a single scroll feel.
 */
export async function attachScroll(section: HTMLElement, onProgress: (progress: number) => void): Promise<SectionScroll> {
  const [{ gsap }, { ScrollTrigger }, { default: LenisScroll }] = await Promise.all([
    import("gsap"), import("gsap/ScrollTrigger"), import("lenis"),
  ]);
  gsap.registerPlugin(ScrollTrigger);

  if (!engine) {
    const lenis = new LenisScroll({ lerp: 0.09, autoRaf: false, allowNestedScroll: true });
    const onTick = (seconds: number) => lenis.raf(seconds * 1000);
    lenis.on("scroll", ScrollTrigger.update);
    gsap.ticker.lagSmoothing(0); // keep real time, or a slow frame stretches the move
    gsap.ticker.add(onTick);
    engine = { lenis, users: 0, stop: () => { gsap.ticker.remove(onTick); lenis.destroy(); } };
  }
  const shared = engine;
  shared.users += 1;

  const trigger = ScrollTrigger.create({
    trigger: section, start: "top top", end: "bottom bottom",
    onUpdate: self => onProgress(self.progress),
    onRefresh: self => onProgress(self.progress),
  });
  // Sections change height when they fall back, which moves every section below them.
  ScrollTrigger.refresh();

  return {
    playTo: (progress, seconds) => shared.lenis.scrollTo(trigger.start + (trigger.end - trigger.start) * progress, {
      duration: seconds, easing: t => t * t * (3 - 2 * t),
    }),
    jumpTo: progress => shared.lenis.scrollTo(trigger.start + (trigger.end - trigger.start) * progress, { immediate: true }),
    refresh: () => {
      shared.lenis.resize();
      trigger.refresh();
    },
    detach: () => {
      trigger.kill();
      shared.users -= 1;
      if (shared.users > 0) return;
      shared.stop();
      if (engine === shared) engine = null;
    },
  };
}
