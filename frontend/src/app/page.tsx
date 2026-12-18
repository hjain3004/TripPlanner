import localFont from "next/font/local";
import "@/themes/landing-japan.css";
import { JapanLandingClient } from "@/components/landing/JapanLandingClient";

const manrope = localFont({
  src: "../fonts/manrope-latin-var.woff2",
  weight: "400 600",
  style: "normal",
  variable: "--font-manrope",
  display: "swap",
});

const ibmPlexMono = localFont({
  src: [
    { path: "../fonts/ibm-plex-mono-400.woff2", weight: "400", style: "normal" },
    { path: "../fonts/ibm-plex-mono-500.woff2", weight: "500", style: "normal" },
  ],
  variable: "--font-ibm-plex-mono",
  display: "swap",
});

export default function Home() {
  return (
    <JapanLandingClient
      fontClasses={`${manrope.variable} ${ibmPlexMono.variable}`}
    />
  );
}
