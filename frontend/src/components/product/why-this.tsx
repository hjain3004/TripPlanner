"use client";

import { useId, useState, type ReactNode } from "react";
import { motion, AnimatePresence } from "motion/react";
import { ChevronDown } from "lucide-react";

interface WhyThisProps {
  summary: string;
  children: ReactNode;
}

export function WhyThis({ summary, children }: WhyThisProps) {
  const [isOpen, setIsOpen] = useState(false);
  const panel = useId();

  return (
    <div className="border-t border-border">
      <button
        type="button"
        onClick={() => setIsOpen(!isOpen)}
        aria-expanded={isOpen}
        aria-controls={panel}
        className="flex min-h-12 w-full cursor-pointer items-center justify-between gap-3 text-left text-[15px] font-semibold text-primary transition-colors hover:text-primary-hover"
      >
        {summary}
        <motion.span aria-hidden="true" animate={{ rotate: isOpen ? 180 : 0 }}>
          <ChevronDown className="size-4" />
        </motion.span>
      </button>
      <div id={panel}>
        <AnimatePresence initial={false}>
          {isOpen && (
            <motion.div animate={{ height: "auto", opacity: 1 }} initial={{ height: 0, opacity: 0 }} exit={{ height: 0, opacity: 0 }} className="overflow-hidden">
              <div className="pb-4 text-[15px] leading-relaxed text-text-muted">{children}</div>
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </div>
  );
}
