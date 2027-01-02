import Link from "next/link";
import type { ReactNode } from "react";
import styles from "./journey.module.css";

/** The name and a few links over an opening. The name leads to the first page; `places` adds the way to the globe with every place. */
export function JourneyBar({ places = true, children }: { places?: boolean; children?: ReactNode }) {
  return (
    <div className={styles.bar}>
      <Link href="/" prefetch={false} className={styles.brand}>Cardinerary</Link>
      <div className={styles.barLinks}>
        {children}
        {places && <Link href="/globe" className={styles.skip}>All places</Link>}
      </div>
    </div>
  );
}
