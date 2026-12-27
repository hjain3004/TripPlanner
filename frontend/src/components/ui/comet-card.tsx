"use client";

import type { PointerEvent, ReactNode } from "react";
import { motion, useMotionTemplate, useMotionValue, useSpring, useTransform } from "motion/react";
import { useReducedMotionSafe } from "@/lib/motion/use-reduced-motion-safe";
import { cn } from "@/lib/utils";

/*
 * From Aceternity UI (ui.aceternity.com/registry/comet-card.json). Changed here: our colours and shadow, a
 * smaller tilt, a glare that is only there under the mouse, and nothing at all for touch or reduced motion.
 */
const SPRING = { stiffness: 220, damping: 26 };

/** Tilts what it holds towards the mouse, with light moving over it, like a card turned in the hand. */
export function CometCard({ depth = 11, className, children }: { depth?: number; className?: string; children: ReactNode }) {
  const still = useReducedMotionSafe();
  const x = useMotionValue(0);
  const y = useMotionValue(0);
  const lit = useMotionValue(0);
  const across = useSpring(x, SPRING);
  const down = useSpring(y, SPRING);
  const light = useSpring(lit, SPRING);
  const rotateX = useTransform(down, [-0.5, 0.5], [depth, -depth]);
  const rotateY = useTransform(across, [-0.5, 0.5], [-depth, depth]);
  const scale = useTransform(light, [0, 1], [1, 1.03]);
  const glare = useTransform(light, [0, 1], [0, 0.3]);
  const glareX = useTransform(across, [-0.5, 0.5], [0, 100]);
  const glareY = useTransform(down, [-0.5, 0.5], [0, 100]);
  const background = useMotionTemplate`radial-gradient(circle at ${glareX}% ${glareY}%, var(--color-on-deep) 0%, transparent 62%)`;

  const follow = (event: PointerEvent<HTMLDivElement>) => {
    if (still || event.pointerType !== "mouse") return;
    // Measured on the frame that does not tilt, so the card never chases its own edge.
    const box = event.currentTarget.getBoundingClientRect();
    x.set((event.clientX - box.left) / box.width - 0.5);
    y.set((event.clientY - box.top) / box.height - 0.5);
    lit.set(1);
  };
  const settle = () => { x.set(0); y.set(0); lit.set(0); };

  return (
    <div onPointerMove={follow} onPointerLeave={settle} className={cn("perspective-distant", className)}>
      <motion.div style={{ rotateX, rotateY, scale }} className="relative">
        {children}
        <motion.div aria-hidden="true" style={{ background, opacity: glare }} className="pointer-events-none absolute inset-0 rounded-[16px] mix-blend-soft-light" />
      </motion.div>
    </div>
  );
}
