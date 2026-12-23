import type { Metadata } from "next";
import localFont from "next/font/local";
import { OpeningShot } from "@/components/journey/opening/OpeningShot";
import styles from "@/components/journey/journey.module.css";

const manrope = localFont({
  src: "../../../fonts/manrope-latin-var.woff2",
  weight: "400 600",
  style: "normal",
  variable: "--font-manrope",
  display: "swap",
});

// A trial of one globe for every place with a film; not linked from the site.
export const metadata: Metadata = { title: "Where to next? | TripWise", robots: { index: false } };

export default function ExplorePage() {
  return (
    <div className={`${manrope.variable} ${styles.page}`}>
      <OpeningShot header={<div className={styles.bar}><span className={styles.brand}>TripWise</span></div>} />
    </div>
  );
}
