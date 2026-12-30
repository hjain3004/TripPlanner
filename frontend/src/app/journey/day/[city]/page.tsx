import type { Metadata } from "next";
import localFont from "next/font/local";
import { DayShot } from "@/components/journey/day/DayShot";
import { DAYS } from "@/components/journey/day/days";
import styles from "@/components/journey/journey.module.css";

const manrope = localFont({
  src: "../../../../fonts/manrope-latin-var.woff2",
  weight: "400 600",
  style: "normal",
  variable: "--font-manrope",
  display: "swap",
});
const poiret = localFont({
  src: "../../../../fonts/poiret-one-regular.woff2",
  weight: "400",
  variable: "--font-poiret-one",
  display: "swap",
});

type Props = { params: Promise<{ city: string }>; searchParams: Promise<{ from?: string | string[]; seat?: string | string[] }> };

/** Only the cities in `DAYS` exist. */
export const dynamicParams = false;
export const generateStaticParams = () => DAYS.map(({ id }) => ({ city: id }));

export async function generateMetadata({ params }: Pick<Props, "params">): Promise<Metadata> {
  const { city } = await params;
  const day = DAYS.find(({ id }) => id === city);
  // Test pages; not linked from the site.
  return { title: `${day?.place ?? "A city"} in one day | TripWise`, robots: { index: false } };
}

export default async function DayPage({ params, searchParams }: Props) {
  const { city } = await params, { from, seat } = await searchParams;
  return (
    <main className={`${manrope.variable} ${poiret.variable} ${styles.page}`}>
      <DayShot id={city} clouds={from === "clouds"} seat={typeof seat === "string" ? seat : ""} />
    </main>
  );
}
