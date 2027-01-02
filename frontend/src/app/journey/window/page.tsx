import type { Metadata } from "next";
import localFont from "next/font/local";
import { WindowShot } from "@/components/journey/cabin/WindowShot";
import styles from "@/components/journey/journey.module.css";

const manrope = localFont({
  src: "../../../fonts/manrope-latin-var.woff2",
  weight: "400 600",
  style: "normal",
  variable: "--font-manrope",
  display: "swap",
});
const poiret = localFont({
  src: "../../../fonts/poiret-one-regular.woff2",
  weight: "400",
  variable: "--font-poiret-one",
  display: "swap",
});

/** A test page for the plane window; not linked from the site. */
export const metadata: Metadata = { title: "London from the plane window | Cardinerary", robots: { index: false } };

export default function WindowPage() {
  return (
    <main className={`${manrope.variable} ${poiret.variable} ${styles.page}`}>
      <WindowShot />
    </main>
  );
}
