import Link from "next/link";
import type { ReactNode } from "react";
import styles from "./journey.module.css";

/** The name and a few links over an opening. The name leads to the globe with every place. */
export function JourneyBar({ children }: { children?: ReactNode }) {
  return (
    <div className={styles.bar}>
      <Link href="/" className={styles.brand}>TripWise</Link>
      {children}
    </div>
  );
}
