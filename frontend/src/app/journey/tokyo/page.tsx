import type { Metadata } from "next";
import localFont from "next/font/local";
import { TokyoShot } from "@/components/journey/tokyo/TokyoShot";
import styles from "@/components/journey/journey.module.css";

const manrope = localFont({
  src: "../../../fonts/manrope-latin-var.woff2",
  weight: "400 600",
  style: "normal",
  variable: "--font-manrope",
  display: "swap",
});

export const metadata: Metadata = {
  title: "Tokyo | TripWise",
  // A test page for the Tokyo flight; not linked from the site.
  robots: { index: false },
};

export default function TokyoJourneyPage() {
  return (
    <div className={`${manrope.variable} ${styles.page}`}>
      <TokyoShot header={<div className={styles.bar}><span className={styles.brand}>TripWise</span></div>} />
    </div>
  );
}
