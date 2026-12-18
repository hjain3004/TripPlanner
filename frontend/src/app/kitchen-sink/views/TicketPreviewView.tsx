"use client";

import localFont from "next/font/local";
import { StopTicket } from "@/components/landing/ticket/StopTicket";

/* The landing page loads these two faces in app/page.tsx; the ticket reads the same variables. */
const manrope = localFont({
  src: "../../../fonts/manrope-latin-var.woff2",
  weight: "400 600",
  style: "normal",
  variable: "--font-manrope",
  display: "swap",
});

const ibmPlexMono = localFont({
  src: [
    { path: "../../../fonts/ibm-plex-mono-400.woff2", weight: "400", style: "normal" },
    { path: "../../../fonts/ibm-plex-mono-500.woff2", weight: "500", style: "normal" },
  ],
  variable: "--font-ibm-plex-mono",
  display: "swap",
});

const STOPS = [
  "japan-flight",
  "tokyo-stay",
  "tokyo-dining",
  "kawaguchiko-transit",
  "kawaguchiko-lakeshore",
  "kawaguchiko-dining",
  "tokyo-final-walk",
  "japan-return",
] as const;

const GROUNDS = [
  {
    id: "sky",
    title: "Bright sky",
    image: "/landing/japan/05-lakeshore-walk-2560.webp",
    fallback: "linear-gradient(180deg, #8fc3e4 0%, #dcecf4 100%)",
  },
  {
    id: "interior",
    title: "Dark interior",
    image: "/landing/japan/02-tokyo-dinner-2560.webp",
    fallback: "linear-gradient(180deg, #2a211b 0%, #12100e 100%)",
  },
] as const;

const SHADOW_TEXT = "text-white [text-shadow:0_1px_3px_rgba(0,0,0,0.7)]";

/** One panel = one scene image behind one row, so the picture is never stretched over a tall stack. */
function Panel({
  ground,
  state,
  open,
}: {
  ground: (typeof GROUNDS)[number];
  state: string;
  open: "none" | "both";
}) {
  return (
    <section
      aria-label={`${ground.title}, ${state}`}
      data-testid={`ticket-ground-${ground.id}-${state.toLowerCase()}`}
      className="rounded-2xl p-8"
      style={{
        backgroundImage: `url(${ground.image}), ${ground.fallback}`,
        backgroundSize: "cover",
        backgroundPosition: "center",
      }}
    >
      <h3 className={`mb-6 text-sm font-bold uppercase tracking-wider ${SHADOW_TEXT}`}>
        {ground.title} · {state}
      </h3>
      <div className="grid items-start gap-x-8 gap-y-10 [grid-template-columns:repeat(auto-fill,minmax(min(100%,400px),1fr))]">
        {STOPS.map(poiId => (
          <StopTicket key={`${ground.id}-${state}-${poiId}`} poiId={poiId} initialOpen={open} />
        ))}
      </div>
    </section>
  );
}

export function TicketPreviewView() {
  return (
    <div className={`${manrope.variable} ${ibmPlexMono.variable} space-y-10`}>
      <header>
        <h2 className="font-display text-3xl font-bold tracking-tight">Stop tickets</h2>
        <p className="mt-2 max-w-2xl text-text-muted">
          All eight Japan sample stops, closed and with both disclosures open, over a bright sky and a dark interior.
        </p>
      </header>
      {GROUNDS.map(ground => (
        <div key={ground.id} className="space-y-10">
          <Panel ground={ground} state="Closed" open="none" />
          <Panel ground={ground} state="Expanded" open="both" />
        </div>
      ))}
    </div>
  );
}
