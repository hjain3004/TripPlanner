"use client";

import Link from "next/link";
import { useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  FileSearch,
  Scale,
} from "lucide-react";
import type { JapanSampleStop } from "@/lib/api";
import type { JapanSampleReport, JapanTicket } from "@/lib/japan-sample";

type StopEvidence = NonNullable<JapanSampleStop["evidence"]>[number];

interface JapanSampleItineraryPanelProps {
  report: JapanSampleReport;
  getTicket: (report: JapanSampleReport, stopId: string) => JapanTicket;
  onBackToGlobe: () => void;
  onClose: () => void;
}

const MONTH_SHORT = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
] as const;

const CARD_LABELS: Record<string, string> = {
  "hdfc-infinia": "HDFC Infinia",
  "axis-atlas": "Axis Atlas",
  cash_only: "Cash only",
};

const CHANNEL_LABELS: Record<string, string> = {
  bank_portal: "bank portal",
  direct_hotel: "direct hotel",
  direct_airline: "direct airline",
  pos_abroad: "POS abroad",
};

const EVIDENCE_KIND_LABELS: Record<string, string> = {
  sample_price: "Price assumption",
  card: "Card terms",
  earning_rule: "Earn rule",
  valuation: "Valuation",
  forex: "Forex terms",
  offer: "Offer terms",
};

function currencySymbol(currency: string): string {
  switch (currency.toUpperCase()) {
    case "INR":
      return "₹";
    case "USD":
      return "$";
    case "JPY":
      return "¥";
    case "EUR":
      return "€";
    case "GBP":
      return "£";
    default:
      return `${currency.toUpperCase()} `;
  }
}

/**
 * Formats an integer minor-unit amount (e.g. 1526500 INR paise -> "₹15,265",
 * 6860 -> "₹68.60") without performing any rewards arithmetic.
 */
export function formatMinorCurrency(minor: number, currency: string): string {
  const sym = currencySymbol(currency);
  const sign = minor < 0 ? "-" : "";
  const abs = Math.abs(minor);
  const whole = Math.floor(abs / 100);
  const rem = abs % 100;
  const formattedWhole = whole.toLocaleString("en-US");
  if (rem === 0) {
    return `${sign}${sym}${formattedWhole}`;
  }
  return `${sign}${sym}${formattedWhole}.${String(rem).padStart(2, "0")}`;
}

function formatPoints(points: number): string {
  return `${points.toLocaleString("en-US")} points`;
}

function formatPointsCompact(points: number): string {
  return `${points.toLocaleString("en-US")} pts`;
}

function formatCardName(cardId: string): string {
  const known = CARD_LABELS[cardId];
  if (known) return known;
  return cardId
    .split(/[-_]+/)
    .map((part) => (part ? part[0]!.toUpperCase() + part.slice(1) : ""))
    .join(" ");
}

function formatChannel(channel: string): string {
  return CHANNEL_LABELS[channel] ?? channel.replace(/_/g, " ");
}

function formatShortDate(iso: string): string {
  const parts = iso.split("-");
  const monthIdx = Number(parts[1]) - 1;
  const day = Number(parts[2]);
  if (Number.isNaN(monthIdx) || Number.isNaN(day) || !MONTH_SHORT[monthIdx]) {
    return iso;
  }
  return `${day} ${MONTH_SHORT[monthIdx]}`;
}

function formatDateRange(startIso: string, endIso: string): string {
  const s = startIso.split("-");
  const e = endIso.split("-");
  const sYear = s[0];
  const eYear = e[0];
  const sMonth = MONTH_SHORT[Number(s[1]) - 1];
  const eMonth = MONTH_SHORT[Number(e[1]) - 1];
  const sDay = Number(s[2]);
  const eDay = Number(e[2]);
  if (sYear && sYear === eYear && sMonth && sMonth === eMonth) {
    return `${sDay}–${eDay} ${sMonth} ${sYear}`;
  }
  return `${formatShortDate(startIso)} – ${formatShortDate(endIso)} ${eYear ?? ""}`.trim();
}

function formatEvidenceKind(kind: string): string {
  return EVIDENCE_KIND_LABELS[kind] ?? kind.replace(/_/g, " ");
}

function isFixturePreparationDate(ev: StopEvidence): boolean {
  const notes = (ev.provenance.notes ?? "").toLowerCase();
  return (
    ev.kind === "sample_price" ||
    ev.fact_id.startsWith("fixture:") ||
    notes.includes("preparation")
  );
}

function findOriginalPaidStop(
  stops: ReadonlyArray<JapanSampleStop>,
  paymentLineId: string | null | undefined
): JapanSampleStop | null {
  if (!paymentLineId) return null;
  return (
    stops.find(
      (s) => s.payment_line_id === paymentLineId && s.payment_state === "payable"
    ) ?? null
  );
}

function describeComparisonHeading(ticket: JapanTicket): string {
  const alt = ticket.assignment?.runner_up;
  if (!alt || ticket.comparison === "none") {
    return "No runner-up payment option recorded";
  }
  if (ticket.comparison === "card") {
    return `${formatCardName(alt.card_id)} via ${formatChannel(alt.channel)}`;
  }
  if (ticket.comparison === "channel") {
    return `Same card (${formatCardName(alt.card_id)}) via ${formatChannel(alt.channel)}`;
  }
  return `Alternate ${formatCardName(alt.card_id)} option via ${formatChannel(alt.channel)}`;
}

export function JapanSampleItineraryPanel({
  report,
  getTicket,
  onBackToGlobe,
  onClose,
}: JapanSampleItineraryPanelProps) {
  const [selectedStopId, setSelectedStopId] = useState<string | null>(null);
  const [showComparison, setShowComparison] = useState(false);
  const [showSources, setShowSources] = useState(false);

  const sample = report.japan_sample;
  const currency = sample.currency;
  const opt = report.optimizer_result;
  const spec = report.trip_spec;

  const dateRange = formatDateRange(spec.start_date, spec.end_date);
  const travelersLabel =
    spec.travelers === 1 ? "1 traveler" : `${spec.travelers} travelers`;
  const walletLabel = sample.wallet_card_ids.map(formatCardName).join(" · ");

  const handleToggleStop = (stopId: string) => {
    if (selectedStopId === stopId) {
      setSelectedStopId(null);
      setShowComparison(false);
      setShowSources(false);
      return;
    }
    setSelectedStopId(stopId);
    setShowComparison(false);
    setShowSources(false);
  };

  const handleJumpToStop = (stopId: string) => {
    setSelectedStopId(stopId);
    setShowComparison(false);
    setShowSources(false);
  };

  return (
    <div
      className="lj-dossier"
      data-testid="japan-sample-dossier"
      data-native-scroll="true"
      aria-label="Japan sample trip itinerary and payment recommendations"
    >
      {/* ── Itinerary Overview Header (Dates, Travelers, Wallet, Total Rewards Value) ── */}
      <div className="lj-dossier-header">
        <h1 className="sr-only">A trip to Japan, down to the card — sample itinerary</h1>
        <div className="lj-dossier-top-row">
          <span className="lj-dossier-kicker landing-japan-mono">
            {spec.origin_city} → {spec.destination_city} · {dateRange} · {travelersLabel}
          </span>
          <button
            type="button"
            className="lj-dossier-close lj-focusable"
            onClick={onClose}
            aria-label="Close sample itinerary"
          >
            Overview
          </button>
        </div>

        <p className="lj-dossier-wallet">
          <span className="lj-dossier-wallet-label">Sample wallet:</span>{" "}
          <span>{walletLabel}</span>
        </p>

        <div className="lj-total-card" data-testid="sample-rewards-summary">
          <div className="lj-total-main">
            <span className="lj-total-label">Total estimated rewards value</span>
            <div className="lj-total-value-row">
              <strong
                className="lj-total-figure landing-japan-mono"
                data-testid="total-rewards-value"
              >
                {formatMinorCurrency(opt.rewards_value_minor, currency)}
              </strong>
              <span className="lj-unverified-tag">
                Illustrative sample · unverified card terms
              </span>
            </div>
          </div>

          <dl className="lj-breakdown-grid landing-japan-mono">
            <div className="lj-breakdown-cell">
              <dt>Cash outlay now</dt>
              <dd>{formatMinorCurrency(opt.cash_outlay_now_minor, currency)}</dd>
            </div>
            <div className="lj-breakdown-cell">
              <dt>Discounts</dt>
              <dd>{formatMinorCurrency(opt.discounts_minor, currency)}</dd>
            </div>
            <div className="lj-breakdown-cell">
              <dt>Forex fees</dt>
              <dd>{formatMinorCurrency(opt.forex_fees_minor, currency)}</dd>
            </div>
            <div className="lj-breakdown-cell">
              <dt>Deferred value</dt>
              <dd>{formatMinorCurrency(opt.deferred_value_minor, currency)}</dd>
            </div>
          </dl>
        </div>
      </div>

      {/* ── Ordered 8-Stop Itinerary & Expandable Worked Ticket ── */}
      <div className="lj-dossier-scroll" data-native-scroll="true">
        <div className="lj-stops-heading-row">
          <h2 className="lj-stops-heading">Sample itinerary ({sample.stops.length} stops)</h2>
          <span className="lj-stops-hint">Select a stop to inspect its card choice</span>
        </div>

        <ol className="lj-stop-list" data-testid="japan-stop-list">
          {sample.stops.map((stop, idx) => {
            const ticket = getTicket(report, stop.stop_id);
            const isSelected = selectedStopId === stop.stop_id;
            const isTokyoStay = stop.stop_id === "tokyo-stay";
            const originalPaidStop =
              stop.payment_state === "included"
                ? findOriginalPaidStop(sample.stops, stop.payment_line_id)
                : null;

            return (
              <li
                key={stop.stop_id}
                className="lj-stop-item"
                data-stop-id={stop.stop_id}
                data-selected={isSelected ? "true" : "false"}
              >
                <button
                  type="button"
                  className="lj-stop-trigger lj-focusable"
                  aria-expanded={isSelected}
                  onClick={() => handleToggleStop(stop.stop_id)}
                >
                  <div className="lj-stop-row-top">
                    <span className="lj-stop-date landing-japan-mono">
                      {String(idx + 1).padStart(2, "0")} · {formatShortDate(stop.date)}
                    </span>
                    <span className="lj-stop-title">{stop.title}</span>
                    {isTokyoStay ? (
                      <span className="lj-worked-badge landing-japan-mono">
                        Worked example
                      </span>
                    ) : null}
                    <span className="lj-stop-chevron" aria-hidden="true">
                      {isSelected ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
                    </span>
                  </div>

                  {/* Compact payment summary line bound strictly to getJapanTicket() */}
                  <div className="lj-stop-summary-line">
                    {stop.payment_state === "payable" && ticket.assignment ? (
                      <>
                        <span className="lj-stop-card-pill">
                          {formatCardName(ticket.assignment.card_id)}
                        </span>
                        <span className="lj-stop-meta">
                          via {formatChannel(ticket.assignment.channel)}
                        </span>
                        <span className="lj-stop-dot" aria-hidden="true">
                          ·
                        </span>
                        <span className="lj-stop-points landing-japan-mono">
                          {formatPointsCompact(ticket.assignment.points_earned)}
                        </span>
                        <span className="lj-stop-amount landing-japan-mono">
                          {formatMinorCurrency(
                            ticket.assignment.line.amount_minor,
                            ticket.assignment.line.currency
                          )}
                          {isTokyoStay ? " (one 4-night payment)" : ""}
                        </span>
                      </>
                    ) : stop.payment_state === "free" ? (
                      <span className="lj-stop-free">
                        No payment included in this sample.
                      </span>
                    ) : stop.payment_state === "included" ? (
                      <span className="lj-stop-included">
                        Included in earlier round-trip flight payment (no additional charge)
                      </span>
                    ) : stop.payment_state === "cash_only" ? (
                      <span className="lj-stop-free">Cash payment only</span>
                    ) : (
                      <span className="lj-stop-free">Card guidance unavailable</span>
                    )}
                  </div>
                </button>

                {/* ── Expanded Stop Ticket (bound strictly to getJapanTicket(report, stopId)) ── */}
                {isSelected ? (
                  <div
                    className="lj-ticket-drawer"
                    data-testid={`ticket-detail-${stop.stop_id}`}
                  >
                    {stop.payment_state === "payable" && ticket.assignment ? (
                      <>
                        <div className="lj-ticket-primary">
                          <div className="lj-ticket-rec">
                            <span className="lj-ticket-eyebrow landing-japan-mono">
                              Recommended payment
                            </span>
                            <p className="lj-ticket-headline">
                              <strong>{formatCardName(ticket.assignment.card_id)}</strong>{" "}
                              via {formatChannel(ticket.assignment.channel)}
                            </p>
                            <p className="lj-ticket-sub">
                              {isTokyoStay
                                ? `One four-night hotel payment of ${formatMinorCurrency(
                                    ticket.assignment.line.amount_minor,
                                    ticket.assignment.line.currency
                                  )}`
                                : `${ticket.assignment.line.label} · ${formatMinorCurrency(
                                    ticket.assignment.line.amount_minor,
                                    ticket.assignment.line.currency
                                  )}`}
                            </p>
                          </div>

                          <div className="lj-ticket-points-box">
                            <span className="lj-ticket-points-val landing-japan-mono">
                              {formatPoints(ticket.assignment.points_earned)}
                            </span>
                            <span className="lj-ticket-points-sub landing-japan-mono">
                              Est. value{" "}
                              {formatMinorCurrency(
                                ticket.assignment.points_value_minor,
                                currency
                              )}
                              {ticket.assignment.forex_fee_minor > 0
                                ? ` · Forex ${formatMinorCurrency(
                                    ticket.assignment.forex_fee_minor,
                                    currency
                                  )}`
                                : ""}
                            </span>
                          </div>
                        </div>

                        {(ticket.assignment.explanation ?? []).length > 0 ? (
                          <ul className="lj-ticket-reasons">
                            {(ticket.assignment.explanation ?? []).map((atom) => (
                              <li key={atom}>{atom}</li>
                            ))}
                          </ul>
                        ) : null}

                        {/* Progressive Disclosure Controls: Why this card? -> Inspect sources */}
                        <div className="lj-ticket-actions">
                          <button
                            type="button"
                            className="lj-ticket-action-btn lj-focusable"
                            aria-expanded={showComparison}
                            onClick={() => setShowComparison((prev) => !prev)}
                          >
                            <Scale size={14} aria-hidden="true" />
                            <span>Why this card?</span>
                          </button>

                          <button
                            type="button"
                            className="lj-ticket-action-btn lj-focusable"
                            aria-expanded={showSources}
                            onClick={() => setShowSources((prev) => !prev)}
                          >
                            <FileSearch size={14} aria-hidden="true" />
                            <span>Inspect sources</span>
                          </button>
                        </div>

                        {/* Payment Option Comparison */}
                        {showComparison ? (
                          <div
                            className="lj-compare-box"
                            data-testid={`comparison-${stop.stop_id}`}
                          >
                            <div className="lj-compare-row lj-compare-chosen">
                              <div>
                                <span className="lj-compare-tag landing-japan-mono">
                                  Selected
                                </span>
                                <p className="lj-compare-title">
                                  {formatCardName(ticket.assignment.card_id)} via{" "}
                                  {formatChannel(ticket.assignment.channel)}
                                </p>
                              </div>
                              <span className="lj-compare-metric landing-japan-mono">
                                {formatMinorCurrency(
                                  ticket.assignment.benefit_minor,
                                  currency
                                )}{" "}
                                net est. benefit
                              </span>
                            </div>

                            {ticket.assignment.runner_up ? (
                              <div className="lj-compare-row lj-compare-alt">
                                <div>
                                  <span className="lj-compare-tag landing-japan-mono">
                                    {ticket.comparison === "card"
                                      ? "Alternative card"
                                      : ticket.comparison === "channel"
                                        ? "Alternative channel"
                                        : "Alternative option"}
                                  </span>
                                  <p className="lj-compare-title">
                                    {describeComparisonHeading(ticket)}
                                  </p>
                                </div>
                                <div className="lj-compare-delta-col">
                                  <span
                                    className="lj-compare-delta landing-japan-mono"
                                    data-testid={`runner-up-delta-${stop.stop_id}`}
                                  >
                                    {formatMinorCurrency(
                                      ticket.assignment.runner_up.delta_minor,
                                      currency
                                    )}{" "}
                                    lower estimated benefit
                                  </span>
                                  <span className="lj-compare-alt-val landing-japan-mono">
                                    (Alt. benefit:{" "}
                                    {formatMinorCurrency(
                                      ticket.assignment.runner_up.benefit_minor,
                                      currency
                                    )}
                                    )
                                  </span>
                                </div>
                              </div>
                            ) : (
                              <p className="lj-compare-none">
                                No runner-up payment option recorded for this line.
                              </p>
                            )}
                          </div>
                        ) : null}

                        {/* Separately Labeled Evidence & Provenance Rows */}
                        {showSources ? (
                          <div
                            className="lj-sources-box"
                            data-testid={`sources-${stop.stop_id}`}
                          >
                            <h3 className="lj-sources-title landing-japan-mono">
                              Evidence &amp; provenance ({(stop.evidence ?? []).length}{" "}
                              rows)
                            </h3>
                            <ul className="lj-evidence-list">
                              {(stop.evidence ?? []).map((ev) => {
                                const isFixturePrep = isFixturePreparationDate(ev);
                                const dateVal = ev.provenance.last_verified ?? "UNKNOWN";
                                return (
                                  <li
                                    key={`${ev.kind}:${ev.fact_id}`}
                                    className="lj-evidence-row"
                                    data-evidence-kind={ev.kind}
                                  >
                                    <div className="lj-evidence-head">
                                      <span className="lj-evidence-kind">
                                        {formatEvidenceKind(ev.kind)}
                                      </span>
                                      <span className="lj-evidence-status landing-japan-mono">
                                        {ev.provenance.verified_by}
                                        {ev.provenance.needs_verification
                                          ? " · needs verification"
                                          : ""}
                                      </span>
                                    </div>
                                    <p className="lj-evidence-desc">{ev.description}</p>
                                    <div className="lj-evidence-meta landing-japan-mono">
                                      <span>
                                        Source: {ev.fact_id} ({ev.provenance.source_type})
                                      </span>
                                      <span>
                                        {isFixturePrep
                                          ? `Fixture prepared: ${dateVal}`
                                          : `Seed record date: ${dateVal}`}
                                      </span>
                                    </div>
                                    {ev.provenance.notes ? (
                                      <p className="lj-evidence-note">
                                        {ev.provenance.notes}
                                      </p>
                                    ) : null}
                                  </li>
                                );
                              })}
                            </ul>
                          </div>
                        ) : null}
                      </>
                    ) : stop.payment_state === "included" ? (
                      <div className="lj-included-detail">
                        <p className="lj-included-copy">
                          This return flight is covered by the original illustrative
                          round-trip payment on{" "}
                          <strong>
                            {originalPaidStop
                              ? `${formatShortDate(originalPaidStop.date)} (${originalPaidStop.title})`
                              : "20 Dec"}
                          </strong>
                          . It is not charged or rewarded a second time.
                        </p>
                        {originalPaidStop ? (
                          <button
                            type="button"
                            className="lj-ticket-action-btn lj-focusable"
                            onClick={() => handleJumpToStop(originalPaidStop.stop_id)}
                          >
                            <ExternalLink size={14} aria-hidden="true" />
                            <span>Open original round-trip flight payment</span>
                          </button>
                        ) : null}
                      </div>
                    ) : (
                      <div className="lj-free-detail">
                        <p className="lj-included-copy">
                          No payment included in this sample.
                        </p>
                        {(stop.evidence ?? []).map((ev) => (
                          <p
                            key={ev.fact_id}
                            className="lj-evidence-meta landing-japan-mono"
                          >
                            Source: {ev.fact_id} · Fixture prepared:{" "}
                            {ev.provenance.last_verified ?? "UNKNOWN"} ·{" "}
                            {ev.provenance.verified_by}
                          </p>
                        ))}
                      </div>
                    )}
                  </div>
                ) : null}
              </li>
            );
          })}
        </ol>
      </div>

      {/* ── Bottom Dossier Action Row ── */}
      <div className="lj-dossier-footer">
        <Link href="/plan" className="lj-cta-primary lj-focusable">
          <span>Start my trip</span>
          <ArrowRight size={16} aria-hidden="true" />
        </Link>
        <button
          type="button"
          className="lj-cta-back lj-focusable"
          onClick={onBackToGlobe}
        >
          <ArrowLeft size={15} aria-hidden="true" />
          <span>Back to globe</span>
        </button>
      </div>
    </div>
  );
}
