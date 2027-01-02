import type { Metadata } from "next";
import localFont from "next/font/local";
import { OpeningShot } from "@/components/journey/opening/OpeningShot";
import { JourneyBar } from "@/components/journey/JourneyBar";
import styles from "@/components/journey/journey.module.css";

const manrope = localFont({
  src: "../../../fonts/manrope-latin-var.woff2",
  weight: "400 600",
  style: "normal",
  variable: "--font-manrope",
  display: "swap",
});

export const metadata: Metadata = {
  title: "Tokyo | Cardinerary",
  // A test page for the Tokyo flight; not linked from the site.
  robots: { index: false },
};

export default function TokyoJourneyPage() {
  return (
    <main className={`${manrope.variable} ${styles.page}`}>
      <OpeningShot id="tokyo" header={<JourneyBar />} />
    </main>
  );
}
