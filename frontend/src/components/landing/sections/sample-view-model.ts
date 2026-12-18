import type { JapanSampleStop, PaymentStrategyRow } from "@/lib/api";
import { getJapanTicket, readJapanSample, type JapanSampleReport } from "@/lib/japan-sample";

type StopEvidence = NonNullable<JapanSampleStop["evidence"]>[number];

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

export interface StopRowViewModel {
  stopId: string;
  poiId: string;
  date: string;
  title: string;
  place: string;
  paymentState: JapanSampleStop["payment_state"];
  paymentLabel: string;
  paymentNote: string | null;
  pointsEarned: number | null;
  pointsValueMinor: number | null;
  rewardFallback: string | null;
}

export interface DayGroupViewModel {
  dayNumber: number;
  date: string;
  dateLabel: string;
  stops: StopRowViewModel[];
}

export interface SourceStatusViewModel {
  key: string;
  kind: string;
  kindLabel: string;
  factId: string;
  description: string;
  sourceType: string;
  sourceUrl: string | null;
  dateLabel: string;
  dateValue: string;
  verifiedBy: string;
  needsVerification: boolean;
}

export interface PaymentStrategyItemViewModel {
  lineId: string;
  label: string;
  cardName: string;
  channelLabel: string;
  actionSentence: string;
}

export interface LandingSectionsViewModel {
  currency: string;
  sampleLabel: string;
  dateRangeLabel: string;
  travelers: number;
  routeLabel: string;
  walletNames: string[];
  rewardsValueMinor: number;
  cashOutlayNowMinor: number;
  discountsMinor: number;
  forexFeesMinor: number;
  deferredValueMinor: number;
  hasUnverifiedTerms: boolean;
  days: DayGroupViewModel[];
  summary: string;
  paymentOverview: string;
  footer: string;
  paymentStrategy: PaymentStrategyItemViewModel[];
  assumptions: string[];
  provenanceWarnings: string[];
  sources: SourceStatusViewModel[];
}

export function formatCardName(cardId: string): string {
  const known = CARD_LABELS[cardId];
  if (known) return known;
  return cardId
    .split(/[-_]+/)
    .map((part) => (part ? `${part[0]!.toUpperCase()}${part.slice(1)}` : ""))
    .join(" ");
}

export function formatChannelName(channel: string): string {
  return CHANNEL_LABELS[channel] ?? channel.replace(/_/g, " ");
}

export function formatEvidenceKind(kind: string): string {
  return EVIDENCE_KIND_LABELS[kind] ?? kind.replace(/_/g, " ");
}

export function formatShortDate(iso: string): string {
  const parts = iso.split("-");
  const year = parts[0];
  const monthIdx = Number(parts[1]) - 1;
  const day = Number(parts[2]);
  const month = MONTH_SHORT[monthIdx];
  if (!year || !month || Number.isNaN(day)) {
    return iso;
  }
  return `${day} ${month} ${year}`;
}

export function formatDateRange(startIso: string, endIso: string): string {
  const s = startIso.split("-");
  const e = endIso.split("-");
  const sYear = s[0];
  const eYear = e[0];
  const sMonth = MONTH_SHORT[Number(s[1]) - 1];
  const eMonth = MONTH_SHORT[Number(e[1]) - 1];
  const sDay = Number(s[2]);
  const eDay = Number(e[2]);
  if (sYear && sYear === eYear && sMonth && sMonth === eMonth && !Number.isNaN(sDay) && !Number.isNaN(eDay)) {
    return `${sDay}–${eDay} ${sMonth} ${sYear}`;
  }
  return `${formatShortDate(startIso)} – ${formatShortDate(endIso)}`;
}

export function formatPointsCount(points: number): string {
  return `${points.toLocaleString("en-US")} pts`;
}

function isFixturePreparationDate(evidence: StopEvidence): boolean {
  const notes = evidence.provenance.notes ?? "";
  return (
    evidence.kind === "sample_price" ||
    notes.toLowerCase().includes("date records preparation")
  );
}

function buildStopRow(report: JapanSampleReport, stop: JapanSampleStop): StopRowViewModel {
  const ticket = getJapanTicket(report, stop.stop_id);
  const { assignment } = ticket;

  if (stop.payment_state === "free") {
    return {
      stopId: stop.stop_id,
      poiId: stop.itinerary_poi_id,
      date: stop.date,
      title: stop.title,
      place: stop.place,
      paymentState: stop.payment_state,
      paymentLabel: "No payment needed",
      paymentNote: null,
      pointsEarned: null,
      pointsValueMinor: null,
      rewardFallback: "—",
    };
  }

  if (stop.payment_state === "included") {
    const linkedStop = report.japan_sample.stops.find(
      (candidate) =>
        candidate.payment_line_id === stop.payment_line_id &&
        candidate.payment_state !== "included"
    );
    const linkedTitle = linkedStop ? linkedStop.title : "earlier flight";
    const cardSummary = assignment
      ? `${formatCardName(assignment.card_id)} · ${formatChannelName(assignment.channel)}`
      : null;

    return {
      stopId: stop.stop_id,
      poiId: stop.itinerary_poi_id,
      date: stop.date,
      title: stop.title,
      place: stop.place,
      paymentState: stop.payment_state,
      paymentLabel: cardSummary
        ? `${cardSummary} (included in round-trip)`
        : "Included in earlier payment",
      paymentNote: `No additional charge — covered by ${linkedTitle}`,
      pointsEarned: null,
      pointsValueMinor: null,
      rewardFallback: "Included above",
    };
  }

  if (stop.payment_state === "guidance_unavailable" || !assignment) {
    return {
      stopId: stop.stop_id,
      poiId: stop.itinerary_poi_id,
      date: stop.date,
      title: stop.title,
      place: stop.place,
      paymentState: stop.payment_state,
      paymentLabel: "Payment guidance unavailable",
      paymentNote: null,
      pointsEarned: null,
      pointsValueMinor: null,
      rewardFallback: "—",
    };
  }

  return {
    stopId: stop.stop_id,
    poiId: stop.itinerary_poi_id,
    date: stop.date,
    title: stop.title,
    place: stop.place,
    paymentState: stop.payment_state,
    paymentLabel: `${formatCardName(assignment.card_id)} · ${formatChannelName(assignment.channel)}`,
    paymentNote: ticket.payment?.label ?? null,
    pointsEarned: assignment.points_earned,
    pointsValueMinor: assignment.points_value_minor,
    rewardFallback: null,
  };
}

function buildSourceStatuses(report: JapanSampleReport): SourceStatusViewModel[] {
  const seen = new Map<string, SourceStatusViewModel>();

  for (const stop of report.japan_sample.stops) {
    for (const item of stop.evidence ?? []) {
      const key = `${item.kind}:${item.fact_id}`;
      if (seen.has(key)) continue;

      const isPrep = isFixturePreparationDate(item);
      const lastVerified = item.provenance.last_verified ?? "UNKNOWN";
      const verifiedBy = item.provenance.verified_by || "UNVERIFIED";
      const needsVerification =
        Boolean(item.provenance.needs_verification) ||
        verifiedBy.toUpperCase() === "UNVERIFIED";

      seen.set(key, {
        key,
        kind: item.kind,
        kindLabel: formatEvidenceKind(item.kind),
        factId: item.fact_id,
        description: item.description,
        sourceType: item.provenance.source_type.replace(/_/g, " "),
        sourceUrl: item.provenance.source_url ?? null,
        dateLabel: isPrep ? "Fixture prepared" : "Record date",
        dateValue: lastVerified,
        verifiedBy,
        needsVerification,
      });
    }
  }

  return Array.from(seen.values());
}

function buildPaymentStrategy(rows: PaymentStrategyRow[]): PaymentStrategyItemViewModel[] {
  return rows.map((row) => ({
    lineId: row.line_id,
    label: row.label,
    cardName: formatCardName(row.card_id),
    channelLabel: formatChannelName(row.channel),
    actionSentence: row.action_sentence,
  }));
}

/**
 * Pure projection of the validated Japan sample report for LandingSections.
 * Reads computed optimizer/report fields directly; performs zero money math.
 */
export function buildLandingSectionsViewModel(
  report: JapanSampleReport = readJapanSample()
): LandingSectionsViewModel {
  const stopsByDate = new Map<string, StopRowViewModel[]>();
  for (const stop of report.japan_sample.stops) {
    const bucket = stopsByDate.get(stop.date) ?? [];
    bucket.push(buildStopRow(report, stop));
    stopsByDate.set(stop.date, bucket);
  }

  const days: DayGroupViewModel[] = report.itinerary.days.map((day, idx) => ({
    dayNumber: idx + 1,
    date: day.date,
    dateLabel: formatShortDate(day.date),
    stops: stopsByDate.get(day.date) ?? [],
  }));

  const sources = buildSourceStatuses(report);
  const hasUnverifiedTerms =
    (report.provenance_warnings?.length ?? 0) > 0 ||
    sources.some((src) => src.needsVerification);

  const spec = report.trip_spec;

  return {
    currency: report.japan_sample.currency,
    sampleLabel: report.japan_sample.label,
    dateRangeLabel: formatDateRange(spec.start_date, spec.end_date),
    travelers: spec.travelers,
    routeLabel: `${spec.origin_city} → ${spec.destination_city}`,
    walletNames: report.japan_sample.wallet_card_ids.map(formatCardName),
    rewardsValueMinor: report.optimizer_result.rewards_value_minor,
    cashOutlayNowMinor: report.optimizer_result.cash_outlay_now_minor,
    discountsMinor: report.optimizer_result.discounts_minor,
    forexFeesMinor: report.optimizer_result.forex_fees_minor,
    deferredValueMinor: report.optimizer_result.deferred_value_minor,
    hasUnverifiedTerms,
    days,
    summary: report.summary ?? "",
    paymentOverview: report.payment_overview ?? "",
    footer: report.footer ?? "",
    paymentStrategy: buildPaymentStrategy(report.payment_strategy),
    assumptions: [...(report.assumptions ?? [])],
    provenanceWarnings: [...(report.provenance_warnings ?? [])],
    sources,
  };
}
