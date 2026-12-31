import { JAPAN_ROUTE } from "@/lib/japan-route";
import { dateParts } from "./format";
import styles from "../../../themes/ticket.module.css";

export type StopTicketProps = {
  /** The stop on the route, e.g. "tokyo-stay". */
  poiId: string;
};

/** One stop of the example route: where, what and when. It shows no payment, because the route has no real prices. */
export function StopTicket({ poiId }: StopTicketProps) {
  const stop = JAPAN_ROUTE.find(({ id }) => id === poiId);
  if (!stop) return null;
  const date = dateParts(stop.date);
  return (
    <div className={styles.root} data-testid={`ticket-${poiId}`}>
      <div className={styles.cast}>
        <article className={styles.ticket} aria-label={stop.title}>
          <div className={styles.main}>
            <div>
              <p className={styles.place}>{stop.place}</p>
              <h3 className={styles.title}>{stop.title}</h3>
            </div>
            <p className={styles.note}>Example route, without prices</p>
          </div>
          <div className={styles.stub} aria-label={`Date ${stop.date}`}>
            <span className={`${styles.stubMonth} ${styles.mono}`}>{date.month}</span>
            <span className={`${styles.stubDay} ${styles.mono}`}>{date.day}</span>
            <span className={`${styles.stubYear} ${styles.mono}`}>{date.year}</span>
          </div>
        </article>
      </div>
    </div>
  );
}
