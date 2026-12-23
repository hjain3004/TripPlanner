import type { Metadata } from "next";
import localFont from "next/font/local";
import Link from "next/link";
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
      <SingaporeShot header={
        <div className={styles.bar}>
          <span className={styles.brand}>TripWise</span>
          <a href="#plan" className={styles.skip}>Skip to planning</a>
        </div>
      } />
      <section id="plan" className={styles.next} aria-labelledby="plan-title">
        <div>
          <h2 id="plan-title">Plan Singapore with your own cards</h2>
          <p>Tell TripWise your dates and which cards you carry. It builds the trip day by day and shows which card to use for each booking.</p>
        </div>
        <Link href="/plan?quick=1&to=SIN" className={styles.cta}>Plan my trip</Link>
      </section>
    </div>
  );
}
