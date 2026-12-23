"use client";

import { motion } from "motion/react";
import { usePathname } from "next/navigation";
import { useState, type ReactNode } from "react";

/**
 * A short entrance when the route changes, and nothing on first paint.
 *
 * There is deliberately no exit animation. The App Router has already swapped `children` by the
 * time an exit could play, so AnimatePresence showed the new page inside the old wrapper and then
 * mounted it a second time, discarding form input and repeating every request the page makes.
 */
export function PageTransition({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const [firstPath] = useState(pathname);
  return (
    <motion.div
      key={pathname}
      initial={pathname === firstPath ? false : { opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.2, ease: "easeOut" }}
    >
      {children}
    </motion.div>
  );
}
