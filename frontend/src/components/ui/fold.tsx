import type { ReactNode } from "react";
import { ChevronDown } from "lucide-react";
import { cn } from "@/lib/utils";

/** Detail kept one tap away. It stays in the page, so the browser's own search still finds it. */
export function Fold({ summary, children, className }: { summary: ReactNode; children: ReactNode; className?: string }) {
  return (
    <details className={cn("fold group/fold border-t border-border", className)}>
      <summary className="flex min-h-12 cursor-pointer list-none items-center justify-between gap-3 text-[15px] font-semibold text-primary transition-colors hover:text-primary-hover [&::-webkit-details-marker]:hidden">
        {summary}
        <ChevronDown aria-hidden="true" className="size-4 shrink-0 transition-transform group-open/fold:rotate-180" />
      </summary>
      <div className="pb-5">{children}</div>
    </details>
  );
}
