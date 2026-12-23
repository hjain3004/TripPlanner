import type { Metadata } from "next";
import localFont from "next/font/local";
import { FujiShot } from "@/components/journey/fuji/FujiShot";
import styles from "@/components/journey/journey.module.css";

const manrope = localFont({
  src: "../../../fonts/manrope-latin-var.woff2",
  weight: "400 600",
  style: "normal",
  variable: "--font-manrope",
  display: "swap",
});

export const metadata: Metadata = {
  title: "Mount Fuji | TripWise",
  // A test page for the Mount Fuji opening; not linked from the site.
  robots: { index: false },
};

export default function FujiJourneyPage() {
  return (
    <div className={`${manrope.variable} ${styles.page}`}>
      <FujiShot header={<div className={styles.bar}><span className={styles.brand}>TripWise</span></div>} />
    </div>
  );
}
