"use client";

import { useId, useState } from "react";
import { ArrowRight } from "lucide-react";
import { getJapanTicket, readJapanSample } from "@/lib/japan-sample";
import type { JapanTicket } from "@/lib/japan-sample";
import {
  cardLabel,
  channelLabel,
  dateParts,
  evidenceKindLabel,
  formatMinor,
  formatPoints,
  shortDate,
} from "./format";
import styles from "../../../themes/ticket.module.css";

/** The label is wording for the whole sample, not a per-fact claim, so it is always on the ticket. */
export const SAMPLE_LABEL = "Illustrative sample · unverified terms";

type Open = "none" | "compare" | "sources" | "both";
type Evidence = NonNullable<JapanTicket["stop"]["evidence"]>[number];

export type StopTicketProps = {
  /** The itinerary poi id, e.g. "tokyo-stay". */
  poiId: string;
  /** Review aid: render with a disclosure already open. Defaults to closed. */
  initialOpen?: Open;
};

/** Reads the sample report and renders one stop. A missing stop is shown as a visible data gap. */
export function StopTicket({ poiId, initialOpen = "none" }: StopTicketProps) {
  let ticket: JapanTicket | null = null;
  let currency = "";
  try {
    const report = readJapanSample();
    const stop = report.japan_sample.stops.find(s => s.itinerary_poi_id === poiId);
    if (stop) {
      ticket = getJapanTicket(report, stop.stop_id);
      currency = report.japan_sample.currency;
    }
  } catch {
    ticket = null;
  }
  if (!ticket) {
    return (
      <div className={styles.root} data-testid={`ticket-${poiId}`}>
        <p className={styles.gap} role="note">
          Data gap: the sample report has no stop for “{poiId}”.
        </p>
      </div>
    );
  }
  return <StopTicketView ticket={ticket} currency={currency} testId={poiId} initialOpen={initialOpen} />;
}

type ViewProps = { ticket: JapanTicket; currency: string; testId: string; initialOpen?: Open };

export function StopTicketView({ ticket, currency, testId, initialOpen = "none" }: ViewProps) {
  const { stop, assignment, payment, comparison } = ticket;
  const uid = useId();
  const compareId = `${uid}-compare`;
  const sourcesId = `${uid}-sources`;
  const [compareOpen, setCompareOpen] = useState(initialOpen === "compare" || initialOpen === "both");
  const [sourcesOpen, setSourcesOpen] = useState(initialOpen === "sources" || initialOpen === "both");

  const date = dateParts(stop.date);
  const evidence = stop.evidence ?? [];
  const runnerUp = stop.payment_state === "payable" ? assignment?.runner_up : null;
  const canCompare = Boolean(runnerUp) && (comparison === "card" || comparison === "channel");
  const noPayNote =
    stop.payment_state === "free" || stop.payment_state === "included"
      ? evidence.find(e => e.kind === "sample_price")?.description
      : undefined;

  return (
    <div className={styles.root} data-testid={`ticket-${testId}`}>
      <div className={styles.cast}>
        <article className={styles.ticket} aria-label={stop.title}>
          <div className={styles.main}>
            <div>
              <p className={styles.place}>{stop.place}</p>
              <h3 className={styles.title}>{stop.title}</h3>
            </div>

            <div className={styles.pay} data-testid="ticket-payment">
              {stop.payment_state === "payable" &&
                (assignment && payment ? (
                  <>
                    <p className={styles.payLine}>
                      Pay with <strong>{cardLabel(assignment.card_id)}</strong> via {channelLabel(assignment.channel)}
                    </p>
                    <p className={`${styles.reward} ${styles.mono}`}>
                      {assignment.points_earned > 0
                        ? `+${formatPoints(assignment.points_earned)} pts · est. value ${formatMinor(assignment.points_value_minor, currency)}`
                        : "No points earned"}
                    </p>
                    {assignment.forex_fee_minor > 0 && (
                      <p className={`${styles.fine} ${styles.mono}`}>
                        Forex fee {formatMinor(assignment.forex_fee_minor, currency)} · net benefit{" "}
                        {formatMinor(assignment.benefit_minor, currency)}
                      </p>
                    )}
                  </>
                ) : (
                  <p className={styles.gap} role="note">
                    Data gap: this stop is payable but the report has no payment guidance for it.
                  </p>
                ))}
              {stop.payment_state === "cash_only" && (
                <>
                  <p className={styles.payLine}>
                    <strong>Pay in cash</strong>
                  </p>
                  <p className={styles.fine}>No card in the sample wallet earns rewards here.</p>
                </>
              )}
              {stop.payment_state === "guidance_unavailable" && (
                <p className={styles.gap} role="note">
                  Data gap: payment guidance is unavailable for this stop.
                </p>
              )}
              {(stop.payment_state === "free" || stop.payment_state === "included") && (
                <>
                  <p className={styles.payLine}>
                    <strong>No payment needed</strong>
                  </p>
                  {noPayNote ? (
                    <p className={styles.fine}>{noPayNote}</p>
                  ) : (
                    <p className={styles.gap} role="note">
                      Data gap: the report gives no reason for this stop having no payment.
                    </p>
                  )}
                </>
              )}
            </div>

            <p className={styles.note}>{SAMPLE_LABEL}</p>

            <div className={styles.actions}>
              {canCompare && runnerUp ? (
                <button
                  type="button"
                  className={styles.btn}
                  aria-expanded={compareOpen}
                  aria-controls={compareId}
                  onClick={() => setCompareOpen(open => !open)}
                >
                  Compare {comparison === "card" ? cardLabel(runnerUp.card_id) : channelLabel(runnerUp.channel)}
                  <ArrowRight className={styles.arrow} size={15} strokeWidth={2.25} aria-hidden="true" />
                </button>
              ) : (
                <span />
              )}
              <button
                type="button"
                className={styles.link}
                aria-expanded={sourcesOpen}
                aria-controls={sourcesId}
                onClick={() => setSourcesOpen(open => !open)}
              >
                Sources · {evidence.length}
              </button>
            </div>

            <div className={styles.fold} data-open={sourcesOpen} id={sourcesId}>
              <div className={styles.foldInner} inert={!sourcesOpen}>
                {evidence.length > 0 ? (
                  <ul className={styles.sources}>
                    {evidence.map(item => (
                      <li key={`${item.kind}-${item.fact_id}`}>
                        <EvidenceRow item={item} />
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className={styles.gap} role="note">
                    Data gap: the report lists no sources for this stop.
                  </p>
                )}
              </div>
            </div>
          </div>

          <div className={styles.stub} aria-label={`Date ${stop.date}`}>
            <span className={`${styles.stubMonth} ${styles.mono}`}>{date.month}</span>
            <span className={`${styles.stubDay} ${styles.mono}`}>{date.day}</span>
            <span className={`${styles.stubYear} ${styles.mono}`}>{date.year}</span>
          </div>
        </article>
      </div>

      {canCompare && runnerUp && assignment && (
        <div className={styles.slipFold} data-open={compareOpen} id={compareId}>
          <div className={styles.slipClip} inert={!compareOpen}>
            <div className={styles.cast}>
              <div className={styles.slip} data-testid="ticket-compare">
                <p className={styles.slipKind}>{comparison === "card" ? "Other card" : "Same card, other channel"}</p>
                <p className={styles.slipName}>
                  {cardLabel(runnerUp.card_id)} via {channelLabel(runnerUp.channel)}
                </p>
                <p className={`${styles.slipValue} ${styles.mono}`}>
                  {formatMinor(runnerUp.benefit_minor, currency)} est. benefit
                </p>
                <p className={styles.slipDiff}>
                  {runnerUp.delta_minor === 0
                    ? "A tie: same estimated benefit as the choice above."
                    : runnerUp.delta_minor > 0
                      ? `${formatMinor(runnerUp.delta_minor, currency)} less than ${cardLabel(assignment.card_id)} via ${channelLabel(assignment.channel)}`
                      : "Data gap: the report ranks this alternative above the choice."}
                </p>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function EvidenceRow({ item }: { item: Evidence }) {
  const p = item.provenance;
  const status = p.needs_verification ? "Needs verification" : `Verified by ${p.verified_by}`;
  const source = p.source_url ? p.source_url : "no source URL";
  return (
    <>
      <div className={styles.srcHead}>
        <span>{evidenceKindLabel(item.kind)}</span>
        <span className={styles.srcStatus}>{status}</span>
      </div>
      <p className={`${styles.srcMeta} ${styles.mono}`}>
        <span className={styles.nowrap}>{p.source_type.replace(/_/g, " ")}</span>
        {" · "}
        <span className={styles.nowrap}>{source}</span>
        {" · "}
        <span className={styles.nowrap}>dated {shortDate(p.last_verified)}</span>
        {" · "}
        <span className={styles.nowrap}>confidence {p.confidence}</span>
      </p>
    </>
  );
}
