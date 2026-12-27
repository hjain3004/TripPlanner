"use client";

import { useRef, type RefObject } from "react";
import { CardChip } from "@/components/product/card-face";
import { AnimatedBeam } from "@/components/ui/animated-beam";

const PILL = "relative z-10 flex w-fit items-center gap-2.5 rounded-full border border-border bg-surface py-2 pl-2.5 pr-4 text-[14px] font-semibold leading-tight text-text shadow-1 sm:text-[15px]";

/** Whose points can go where, drawn. The list under it says the same in words, so this is hidden from screen readers. */
export function PointsRoute({ from, to }: { from: readonly { id: string; name: string }[]; to: string }) {
  const box = useRef<HTMLDivElement>(null);
  const end = useRef<HTMLSpanElement>(null);
  return (
    <div ref={box} aria-hidden="true" data-testid="points-route" className="relative flex items-center justify-between gap-10 rounded-xl bg-accent-2 px-4 py-6 sm:px-8 sm:py-8">
      <div className="flex flex-col gap-4">{from.map((source, index) => <Source key={source.id} {...source} index={index} box={box} end={end} />)}</div>
      <span ref={end} className={PILL}><span className="size-2.5 shrink-0 rounded-full bg-accent-3" />{to}</span>
    </div>
  );
}

function Source({ id, name, index, box, end }: { id: string; name: string; index: number; box: RefObject<HTMLDivElement | null>; end: RefObject<HTMLSpanElement | null> }) {
  const start = useRef<HTMLSpanElement>(null);
  return (
    <>
      <AnimatedBeam containerRef={box} fromRef={start} toRef={end} delay={index * 0.25} />
      <span ref={start} className={PILL}><CardChip cardId={id} />{name}</span>
    </>
  );
}

/** One step of a transfer: a line that fills the space between two names. */
export function StepBeam() {
  const box = useRef<HTMLSpanElement>(null);
  const start = useRef<HTMLSpanElement>(null);
  const end = useRef<HTMLSpanElement>(null);
  return (
    <span ref={box} aria-hidden="true" className="relative flex h-4 min-w-10 flex-1 items-center justify-between">
      <AnimatedBeam containerRef={box} fromRef={start} toRef={end} />
      <span ref={start} className="relative size-2.5 rounded-full bg-primary" />
      <span ref={end} className="relative size-2.5 rounded-full bg-accent-3" />
    </span>
  );
}
