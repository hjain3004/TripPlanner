"use client";

import Link from "next/link";
import { MoneyText } from "@/components/product/money-text";
import type { TripDetailOut } from "@/lib/api";
import { cn } from "@/lib/utils";
import { savedDay } from "@/lib/trips/trip-text";

/** Every saved version, newest first. The one on screen is marked. */
export function VersionHistory({ trip, shown }: { trip: TripDetailOut; shown: number }) {
  return (
    <nav aria-labelledby="versions-heading" className="overflow-hidden rounded-lg border border-border bg-surface">
      <h2 id="versions-heading" className="border-b border-border px-5 py-4 text-[20px] font-semibold tracking-[-0.01em] text-text">Versions</h2>
      <ol data-testid="version-list" className="max-h-72 overflow-y-auto">
        {[...trip.revisions].reverse().map((item) => {
          const current = item.revision === shown;
          return (
            <li key={item.revision} className="border-b border-border last:border-b-0">
              <Link
                href={`/trips/${encodeURIComponent(trip.id)}?version=${item.revision}`}
                scroll={false}
                aria-current={current ? "true" : undefined}
                className={cn("flex min-h-12 flex-wrap items-center justify-between gap-x-6 px-5 py-2 text-[15px] text-text transition-colors hover:bg-accent-2 focus-visible:-outline-offset-2", current && "bg-accent-2 font-semibold")}
              >
                <span>Version {item.revision}, saved {savedDay(item.computed_at)}{current ? " (shown)" : ""}</span>
                {item.cost ? <MoneyText minor={item.cost.effective_cost_minor} currency={item.cost.currency} /> : <span className="text-[14px] font-normal text-text-muted">No prices</span>}
              </Link>
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
