"use client";

import Link from "next/link";
import type { RefObject } from "react";
import { Button } from "@/components/ui/button";

export interface StoppedAction {
  label: string;
  href?: string;
  onClick?: () => void;
}

/** One reading for every way planning can stop: what happened, then what to do next. */
export function PlanStopped({ headingRef, title, message, details = [], actions }: {
  headingRef: RefObject<HTMLHeadingElement | null>;
  title: string;
  message: string;
  details?: string[];
  actions: StoppedAction[];
}) {
  return (
    <section data-testid="plan-stopped" className="border-2 border-border bg-surface px-6 py-8 shadow-2">
      <h1 ref={headingRef} tabIndex={-1} className="text-[24px] font-semibold leading-tight text-text outline-none">{title}</h1>
      <p role="alert" className="mt-3 max-w-[60ch] text-[16px] leading-relaxed text-text">{message}</p>
      {details.length > 0 ? (
        <ul className="mt-4 list-inside list-disc space-y-1.5 text-[15px] text-text">{details.map((item) => <li key={item}>{item}</li>)}</ul>
      ) : null}
      <div className="mt-7 flex flex-wrap gap-4">
        {actions.map((action, index) => {
          const variant = index === 0 ? "default" as const : "outline" as const;
          return action.href
            ? <Button key={action.label} asChild variant={variant} className="min-h-11 px-5"><Link href={action.href}>{action.label}</Link></Button>
            : <Button key={action.label} variant={variant} className="min-h-11 px-5" onClick={action.onClick}>{action.label}</Button>;
        })}
      </div>
    </section>
  );
}
