"use client";

import { useEffect, useRef, useState, type ReactNode, type RefObject } from "react";
import { ArrowLeftIcon, ArrowRightIcon } from "lucide-react";
import { Button } from "@/components/ui/button";

/*
 * After Aceternity UI's Apple cards carousel (ui.aceternity.com/registry/apple-cards-carousel.json). Rebuilt on the
 * browser's own swiping and snapping, with named buttons, our colours and icons, and no script for the movement.
 */

/** A row of cards that runs off the edge of the window and is swiped, scrolled or stepped through. */
export function CardCarousel({ heading, intro, label, listRef, children }: { heading: ReactNode; intro?: ReactNode; label: string; listRef?: RefObject<HTMLUListElement | null>; children: ReactNode }) {
  const own = useRef<HTMLUListElement>(null);
  const list = listRef ?? own;
  const [ends, setEnds] = useState({ start: true, end: false });

  useEffect(() => {
    const row = list.current;
    if (!row) return;
    const look = () => {
      const start = row.scrollLeft < 8;
      const end = row.scrollLeft > row.scrollWidth - row.clientWidth - 8;
      setEnds((was) => (was.start === start && was.end === end ? was : { start, end }));
    };
    const watcher = new ResizeObserver(look);
    watcher.observe(row);
    row.addEventListener("scroll", look, { passive: true });
    return () => { watcher.disconnect(); row.removeEventListener("scroll", look); };
  }, [list]);

  const step = (way: 1 | -1) => {
    const row = list.current;
    const card = row?.firstElementChild;
    if (!row || !card) return;
    const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    row.scrollBy({ left: way * (card.getBoundingClientRect().width + 20), behavior: calm ? "instant" : "smooth" });
  };

  return (
    <div>
      <div className="flex items-end justify-between gap-6">
        <div>{heading}{intro}</div>
        <div className="flex shrink-0 gap-2 max-sm:hidden">
          <Button variant="outline" size="icon-lg" className="rounded-full" aria-label={`Previous ${label}`} disabled={ends.start} onClick={() => step(-1)}><ArrowLeftIcon /></Button>
          <Button variant="outline" size="icon-lg" className="rounded-full" aria-label={`Next ${label}`} disabled={ends.end} onClick={() => step(1)}><ArrowRightIcon /></Button>
        </div>
      </div>
      <ul ref={list} className="card-row relative left-1/2 mt-4 flex w-screen -translate-x-1/2 snap-x snap-mandatory gap-5 overflow-x-auto overscroll-x-contain py-4">{children}</ul>
    </div>
  );
}
