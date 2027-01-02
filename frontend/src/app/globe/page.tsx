import type { Metadata } from "next";
import localFont from "next/font/local";
import Link from "next/link";
import { redirect } from "next/navigation";
import { JourneyBar } from "@/components/journey/JourneyBar";
import { openingFilesExist } from "@/components/journey/opening/films-on-disk";
import { OpeningShot } from "@/components/journey/opening/OpeningShot";
import styles from "@/components/journey/journey.module.css";

const manrope = localFont({
  src: "../../fonts/manrope-latin-var.woff2",
  weight: "400 600",
  style: "normal",
  variable: "--font-manrope",
  display: "swap",
});

const ready = openingFilesExist();

export const metadata: Metadata = ready ? { title: "Cardinerary | Where to next?" } : {};

/** One globe for every place with a film. Without the films, the page that explains the product stands in for it. */
export default function GlobePage() {
  if (!ready) redirect("/how-it-works");
  return (
    <main className={`${manrope.variable} ${styles.page}`}>
      <OpeningShot header={
        <JourneyBar places={false}>
          <nav aria-label="Main" className={styles.barLinks}>
            <Link href="/how-it-works" className={styles.skip}>How it works</Link>
            <Link href="/trips" className={`${styles.skip} ${styles.roomy}`}>Your trips</Link>
            <Link href="/plan" className={styles.skip}>Plan a trip</Link>
          </nav>
        </JourneyBar>
      } />
    </main>
  );
}
