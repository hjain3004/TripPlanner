import type { Metadata } from "next";
import localFont from "next/font/local";
import { OpeningShot } from "@/components/journey/opening/OpeningShot";
import { OPENINGS } from "@/components/journey/opening/openings";
import styles from "@/components/journey/journey.module.css";

const manrope = localFont({
  src: "../../../../fonts/manrope-latin-var.woff2",
  weight: "400 600",
  style: "normal",
  variable: "--font-manrope",
  display: "swap",
});

type Props = { params: Promise<{ place: string }> };

/** Only the destinations in `OPENINGS` exist. */
export const dynamicParams = false;
export const generateStaticParams = () => OPENINGS.map(({ id }) => ({ place: id }));

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { place } = await params;
  const opening = OPENINGS.find(({ id }) => id === place);
  // Test pages for the shared opening; not linked from the site.
  return { title: `${opening?.place ?? "Opening"} | TripWise`, robots: { index: false } };
}

export default async function OpeningPage({ params }: Props) {
  const { place } = await params;
  return (
    <div className={`${manrope.variable} ${styles.page}`}>
      <OpeningShot id={place} header={<div className={styles.bar}><span className={styles.brand}>TripWise</span></div>} />
    </div>
  );
}
