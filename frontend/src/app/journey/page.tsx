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
          <a href="#plan" className={styles.skip}>Skip to the trip</a>
        </div>
      } />
      <section id="plan" className={styles.next} aria-labelledby="plan-title">
        <div>
          <h2 id="plan-title">See a sample trip to Japan</h2>
          <p>Five days from Delhi, with the card to use for each booking. The prices and card terms are examples, not live offers.</p>
        </div>
        <Link href="/journey/plan" className={styles.cta}>Open the sample trip</Link>
      </section>
    </div>
  );
}
