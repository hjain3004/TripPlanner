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
    <section data-testid="plan-stopped">
      <h1 ref={headingRef} tabIndex={-1} className="font-display display-hero text-h1 leading-[1.08] text-text outline-none">{title}</h1>
      <p role="alert" className="mt-4 max-w-[58ch] text-[17px] leading-relaxed text-text">{message}</p>
      {details.length > 0 ? (
        <ul className="mt-5 list-disc space-y-2 rounded-lg bg-accent-2 py-4 pl-9 pr-5 text-[16px] text-text">{details.map((item) => <li key={item}>{item}</li>)}</ul>
      ) : null}
      <div className="mt-8 flex flex-wrap gap-3">
        {actions.map((action, index) => {
          const variant = index === 0 ? "default" as const : "outline" as const;
          return action.href
            ? <Button key={action.label} asChild variant={variant} size="lg"><Link href={action.href}>{action.label}</Link></Button>
            : <Button key={action.label} variant={variant} size="lg" onClick={action.onClick}>{action.label}</Button>;
        })}
      </div>
    </section>
  );
}
