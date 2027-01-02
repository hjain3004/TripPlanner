import type { Metadata } from "next";
import { DayShot } from "@/components/journey/day/DayShot";
import { DAY_FONTS } from "@/components/journey/day/day-fonts";
import { DAYS } from "@/components/journey/day/days";
import styles from "@/components/journey/journey.module.css";

type Props = { params: Promise<{ city: string }>; searchParams: Promise<{ from?: string | string[]; seat?: string | string[] }> };

/** Only the cities in `DAYS` exist. */
export const dynamicParams = false;
export const generateStaticParams = () => DAYS.map(({ id }) => ({ city: id }));

export async function generateMetadata({ params }: Pick<Props, "params">): Promise<Metadata> {
  const { city } = await params;
  const day = DAYS.find(({ id }) => id === city);
  return { title: `${day?.place ?? "A city"} in one day | Cardinerary`, robots: { index: false } };
}

export default async function DayPage({ params, searchParams }: Props) {
  const { city } = await params, { from, seat } = await searchParams;
  return (
    <main className={`${DAY_FONTS} ${styles.page}`}>
      <DayShot id={city} clouds={from === "clouds"} seat={typeof seat === "string" ? seat : ""} />
    </main>
  );
}
