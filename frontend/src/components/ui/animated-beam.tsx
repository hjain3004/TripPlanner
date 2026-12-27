"use client";

import { useEffect, useId, useState, type RefObject } from "react";
import { motion, useInView } from "motion/react";
import { useReducedMotionSafe } from "@/lib/motion/use-reduced-motion-safe";

/*
 * From Magic UI (magicui.design/r/animated-beam.json). Changed here: our colours, it waits until it is on screen,
 * and it runs three times and stops instead of moving for ever beside text.
 */
interface AnimatedBeamProps {
  containerRef: RefObject<HTMLElement | null>;
  fromRef: RefObject<HTMLElement | null>;
  toRef: RefObject<HTMLElement | null>;
  delay?: number;
}

/** A line between two things, with light travelling along it. The container must be positioned. */
export function AnimatedBeam({ containerRef, fromRef, toRef, delay = 0 }: AnimatedBeamProps) {
  const id = useId();
  const still = useReducedMotionSafe();
  const seen = useInView(containerRef, { once: true, amount: 0.6 });
  const [line, setLine] = useState({ path: "", width: 0, height: 0 });

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;
    const measure = () => {
      if (!fromRef.current || !toRef.current) return;
      const box = container.getBoundingClientRect();
      const from = fromRef.current.getBoundingClientRect();
      const to = toRef.current.getBoundingClientRect();
      const startX = from.left - box.left + from.width / 2;
      const startY = from.top - box.top + from.height / 2;
      const endX = to.left - box.left + to.width / 2;
      const endY = to.top - box.top + to.height / 2;
      const middle = (startX + endX) / 2;
      setLine({ path: `M ${startX},${startY} C ${middle},${startY} ${middle},${endY} ${endX},${endY}`, width: box.width, height: box.height });
    };
    // Called once on observe, and again whenever the size changes.
    const watcher = new ResizeObserver(measure);
    watcher.observe(container);
    return () => watcher.disconnect();
  }, [containerRef, fromRef, toRef]);

  return (
    <svg aria-hidden="true" fill="none" width={line.width} height={line.height} viewBox={`0 0 ${line.width} ${line.height}`} className="pointer-events-none absolute left-0 top-0">
      <path d={line.path} strokeWidth={2} strokeLinecap="round" className="stroke-primary opacity-30" />
      {seen && !still ? (
        <>
          <path d={line.path} strokeWidth={5} strokeLinecap="round" stroke={`url(#${id})`} />
          <defs>
            <motion.linearGradient
              id={id}
              gradientUnits="userSpaceOnUse"
              initial={{ x1: "-40%", x2: "-10%", y1: "0%", y2: "0%" }}
              animate={{ x1: "100%", x2: "130%", y1: "0%", y2: "0%" }}
              transition={{ delay, duration: 1.4, ease: [0.4, 0, 0.2, 1], repeat: 2, repeatDelay: 0.2 }}
            >
              <stop className="[stop-color:var(--color-accent-3)]" stopOpacity="0" />
              <stop offset="60%" className="[stop-color:var(--color-accent-3)]" />
              <stop offset="100%" className="[stop-color:var(--color-primary)]" stopOpacity="0" />
            </motion.linearGradient>
          </defs>
        </>
      ) : null}
    </svg>
  );
}
