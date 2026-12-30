import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { DAY_FONTS } from "@/components/journey/day/day-fonts";
import { DayShot } from "@/components/journey/day/DayShot";
import { HOME } from "@/components/journey/day/days";
import { cabinFilesExist } from "@/components/journey/opening/films-on-disk";
import styles from "@/components/journey/journey.module.css";

const ready = cabinFilesExist();

export const metadata: Metadata = ready ? { title: HOME.title } : {};

/** The first page: one plane window, with a city outside. Without its films the page that explains the product stands in for it. */
export default function HomePage() {
  if (!ready) redirect("/how-it-works");
  return (
    <main className={`${DAY_FONTS} ${styles.page}`}>
      <DayShot id={HOME.id} />
    </main>
  );
}
