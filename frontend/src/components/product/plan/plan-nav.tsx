"use client";

import { useEffect, useRef, useState } from "react";
import { cn } from "@/lib/utils";

/** The parts of a plan. The bar under them slides to the part being read. */
export function PlanNav({ sections }: { sections: [id: string, label: string][] }) {
  const navRef = useRef<HTMLElement>(null);
  const [reading, setReading] = useState<string | null>(null);
  const [bar, setBar] = useState<{ left: number; width: number } | null>(null);
  const ids = sections.map(([id]) => id).join(" ");

  useEffect(() => {
    // The part crossing a line a third of the way down the window is the one being read.
    const watcher = new IntersectionObserver((entries) => {
      for (const entry of entries) if (entry.isIntersecting) setReading(entry.target.id);
    }, { rootMargin: "-33% 0px -66% 0px" });
    for (const id of ids.split(" ")) {
      const part = document.getElementById(id);
      if (part) watcher.observe(part);
    }
    return () => watcher.disconnect();
  }, [ids]);

  useEffect(() => {
    const nav = navRef.current;
    if (!nav || !reading) return;
    const place = () => {
      const link = nav.querySelector<HTMLElement>(`a[href="#${reading}"]`);
      if (link) setBar({ left: link.offsetLeft, width: link.offsetWidth });
      return link;
    };
    const link = place();
    if (link) nav.scrollTo({ left: link.offsetLeft - 20 });
    const resized = new ResizeObserver(() => void place());
    resized.observe(nav);
    return () => resized.disconnect();
  }, [reading, ids]);

  return (
    <nav ref={navRef} aria-label="Parts of this plan" className="sticky top-0 z-30 -mx-5 mb-10 flex gap-7 overflow-x-auto border-b border-border bg-bg px-5 text-[15px] font-semibold sm:mx-0 sm:px-0">
      {sections.map(([id, label]) => (
        <a key={id} href={`#${id}`} aria-current={id === reading ? "location" : undefined} className={cn("inline-flex min-h-14 shrink-0 items-center transition-colors hover:text-text", id === reading ? "text-text" : "text-text-muted")}>{label}</a>
      ))}
      {bar ? <span aria-hidden="true" className="slide-bar absolute bottom-0 left-0 h-[3px] w-px origin-left bg-accent-3" style={{ transform: `translateX(${bar.left}px) scaleX(${bar.width})` }} /> : null}
    </nav>
  );
}
