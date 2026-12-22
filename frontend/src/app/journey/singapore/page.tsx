import type { Metadata } from "next";
import localFont from "next/font/local";
import { SingaporeShot } from "@/components/journey/singapore/SingaporeShot";
import styles from "@/components/journey/journey.module.css";

const manrope = localFont({
  src: "../../../fonts/manrope-latin-var.woff2",
  weight: "400 600",
  style: "normal",
  variable: "--font-manrope",
  display: "swap",
});

export const metadata: Metadata = {
  title: "Singapore | TripWise",
  // A test page for the Singapore descent; not linked from the site.
  robots: { index: false },
};

export default function SingaporeJourneyPage() {
  return (
    <div className={`${manrope.variable} ${styles.page}`}>
      <SingaporeShot header={<div className={styles.bar}><span className={styles.brand}>TripWise</span></div>} />
    </div>
  );
}
