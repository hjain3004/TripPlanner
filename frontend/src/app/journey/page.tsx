import type { Metadata } from "next";
import localFont from "next/font/local";
import Link from "next/link";
import { JourneyShot } from "@/components/journey/JourneyShot";
import { JAPAN_SHOT } from "@/components/journey/stops";
import styles from "@/components/journey/journey.module.css";

const manrope = localFont({
  src: "../../fonts/manrope-latin-var.woff2",
  weight: "400 600",
  style: "normal",
  variable: "--font-manrope",
  display: "swap",
});

const ibmPlexMono = localFont({
  src: [
    { path: "../../fonts/ibm-plex-mono-400.woff2", weight: "400", style: "normal" },
    { path: "../../fonts/ibm-plex-mono-500.woff2", weight: "500", style: "normal" },
  ],
  variable: "--font-ibm-plex-mono",
  display: "swap",
});

export const metadata: Metadata = {
  title: "Lake Kawaguchiko | TripWise",
  // A work-in-progress route for the new landing journey; not linked from the site.
  robots: { index: false },
};

export default function JourneyPage() {
  return (
    <div className={`${manrope.variable} ${ibmPlexMono.variable} ${styles.page}`}>
      <JourneyShot shot={JAPAN_SHOT} header={
        <div className={styles.bar}>
          <span className={styles.brand}>TripWise</span>
          <a href="#plan" className={styles.skip}>Skip to planning</a>
        </div>
      } />
      <section id="plan" className={styles.next} aria-labelledby="plan-title">
        <div>
          <h2 id="plan-title">Plan a trip with your own cards</h2>
          <p>Tell TripWise where you are going and which cards you carry. It tells you which one to use for each booking.</p>
        </div>
        <Link href="/plan" className={styles.cta}>Plan my trip</Link>
      </section>
    </div>
  );
}
