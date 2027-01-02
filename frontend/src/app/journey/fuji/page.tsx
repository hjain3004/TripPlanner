import type { Metadata } from "next";
import localFont from "next/font/local";
import { FujiShot } from "@/components/journey/fuji/FujiShot";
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
  title: "Mount Fuji | Cardinerary",
  // A test page for the Mount Fuji opening; not linked from the site.
  robots: { index: false },
};

export default function FujiJourneyPage() {
  return (
    <main className={`${manrope.variable} ${styles.page}`}>
      <FujiShot header={<JourneyBar />} />
    </main>
  );
}
