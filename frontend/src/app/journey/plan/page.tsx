import type { Metadata } from "next";
import localFont from "next/font/local";
import { preconnect } from "react-dom";
import "maplibre-gl/dist/maplibre-gl.css";
import { Planner } from "@/components/planner/Planner";

const manrope = localFont({ src: "../../../fonts/manrope-latin-var.woff2", weight: "400 700", style: "normal", variable: "--font-manrope", display: "swap" });
const ibmPlexMono = localFont({
  src: [
    { path: "../../../fonts/ibm-plex-mono-400.woff2", weight: "400", style: "normal" },
    { path: "../../../fonts/ibm-plex-mono-500.woff2", weight: "500", style: "normal" },
  ],
  variable: "--font-ibm-plex-mono",
  display: "swap",
});

export const metadata: Metadata = {
  title: "Japan trip | Cardinerary",
  // A preview of the planning workspace with the example route; /plan is unchanged.
  robots: { index: false },
};

export default function JourneyPlanPage() {
  preconnect("https://tiles.openfreemap.org", { crossOrigin: "anonymous" });
  preconnect("https://tiles.mapterhorn.com", { crossOrigin: "anonymous" });
  return <div className={`${manrope.variable} ${ibmPlexMono.variable}`}><Planner /></div>;
}
