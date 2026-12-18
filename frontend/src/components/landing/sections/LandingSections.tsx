"use client";

import Link from "next/link";
import { useMemo } from "react";
import { ArrowRight, ArrowUpRight, MapPin } from "lucide-react";
import { MoneyText } from "@/components/product/money-text";
import { NotchLabel } from "@/components/product/notch-label";
import { TrustChip } from "@/components/product/trust-chip";
import {
  buildLandingSectionsViewModel,
  formatPointsCount,
  type LandingSectionsViewModel,
  type StopRowViewModel,
} from "./sample-view-model";

export interface LandingSectionsProps {
  onOpenStop?: (poiId: string) => void;
}

function StopRewardCell({
  row,
  currency,
}: {
  row: StopRowViewModel;
  currency: string;
}) {
  if (row.pointsEarned !== null && row.pointsValueMinor !== null) {
    return (
      <div className="flex flex-col items-start md:items-end gap-0.5">
        <span className="font-mono text-sm font-medium text-text tabular-nums">
          {formatPointsCount(row.pointsEarned)}
        </span>
        <span className="font-mono text-xs text-text-muted">
          <MoneyText minor={row.pointsValueMinor} currency={currency} />
        </span>
      </div>
    );
  }

  return (
    <span className="font-mono text-xs text-text-muted">
      {row.rewardFallback ?? "—"}
    </span>
  );
}

export function LandingSections({ onOpenStop }: LandingSectionsProps) {
  const vm = useMemo(() => buildLandingSectionsViewModel(), []);
  return <LandingSectionsContent vm={vm} onOpenStop={onOpenStop} />;
}

export function LandingSectionsContent({
  vm,
  onOpenStop,
}: {
  vm: LandingSectionsViewModel;
  onOpenStop?: (poiId: string) => void;
}) {
  return (
    <div
      className="w-full bg-bg text-text font-ui border-t border-border/20"
      data-testid="landing-sections"
    >
      {/* 1. The whole trip */}
      <section
        aria-labelledby="landing-whole-trip-heading"
        data-testid="landing-section-whole-trip"
        className="mx-auto max-w-5xl px-6 md:px-10 py-20 md:py-28"
      >
        <div className="flex flex-col gap-6 pb-10 border-b border-border/20">
          <div className="flex flex-col gap-3">
            <NotchLabel>Sample itinerary</NotchLabel>
            <h2
              id="landing-whole-trip-heading"
              className="text-3xl md:text-4xl font-semibold tracking-tight text-text"
            >
              The whole trip
            </h2>
            <p className="text-base text-text-muted max-w-2xl leading-relaxed">
              {vm.dateRangeLabel} · {vm.routeLabel} · {vm.travelers} travelers ·
              Sample wallet: {vm.walletNames.join(" & ")}.
            </p>
          </div>

          <div
            data-testid="landing-rewards-summary"
            className="flex flex-col md:flex-row md:items-end justify-between gap-6 pt-6 border-t border-border/15"
          >
            <div className="flex flex-col gap-2">
              <div className="flex flex-wrap items-center gap-2.5">
                <span className="font-mono text-xs uppercase tracking-wider text-text-muted">
                  Total estimated rewards value ({vm.currency})
                </span>
                {vm.hasUnverifiedTerms && (
                  <TrustChip variant="needs-verification" label="UNVERIFIED" />
                )}
              </div>
              <div className="flex flex-wrap items-baseline gap-3">
                <MoneyText
                  minor={vm.rewardsValueMinor}
                  currency={vm.currency}
                  className="text-3xl md:text-4xl font-semibold tracking-tight text-text"
                />
                <span className="text-xs text-text-muted">
                  Illustrative sample · unverified card terms
                </span>
              </div>
            </div>

            <dl className="grid grid-cols-2 sm:grid-cols-4 gap-x-6 gap-y-2 text-xs border-t md:border-t-0 border-border/15 pt-4 md:pt-0">
              <div>
                <dt className="font-mono uppercase tracking-wider text-text-muted">
                  Cash outlay
                </dt>
                <dd className="font-mono text-sm text-text mt-0.5">
                  <MoneyText minor={vm.cashOutlayNowMinor} currency={vm.currency} />
                </dd>
              </div>
              <div>
                <dt className="font-mono uppercase tracking-wider text-text-muted">
                  Discounts
                </dt>
                <dd className="font-mono text-sm text-text mt-0.5">
                  <MoneyText minor={vm.discountsMinor} currency={vm.currency} />
                </dd>
              </div>
              <div>
                <dt className="font-mono uppercase tracking-wider text-text-muted">
                  Forex fees
                </dt>
                <dd className="font-mono text-sm text-text mt-0.5">
                  <MoneyText minor={vm.forexFeesMinor} currency={vm.currency} />
                </dd>
              </div>
              <div>
                <dt className="font-mono uppercase tracking-wider text-text-muted">
                  Deferred value
                </dt>
                <dd className="font-mono text-sm text-text mt-0.5">
                  <MoneyText minor={vm.deferredValueMinor} currency={vm.currency} />
                </dd>
              </div>
            </dl>
          </div>
        </div>

        <div className="divide-y divide-border/20">
          {vm.days.map((day) => (
            <div
              key={day.date}
              data-testid={`landing-day-${day.date}`}
              className="py-8 md:py-10 grid grid-cols-1 md:grid-cols-[180px_1fr] gap-6"
            >
              <div className="flex md:flex-col items-baseline md:items-start gap-2 md:gap-1">
                <span className="font-mono text-xs uppercase tracking-wider text-accent-4 font-medium">
                  Day {day.dayNumber}
                </span>
                <span className="font-mono text-sm text-text-muted tabular-nums">
                  {day.dateLabel}
                </span>
              </div>

              <ol className="divide-y divide-border/15 border-t md:border-t-0 border-border/15">
                {day.stops.map((row) => (
                  <li
                    key={row.stopId}
                    data-testid={`landing-stop-row-${row.poiId}`}
                    className="py-4 first:pt-0 last:pb-0 grid grid-cols-1 md:grid-cols-[minmax(0,1.4fr)_minmax(0,1.2fr)_minmax(0,0.8fr)_auto] gap-3 md:gap-6 items-start md:items-center"
                  >
                    <div className="min-w-0">
                      <p className="text-base font-medium text-text leading-snug">
                        {row.title}
                      </p>
                      <p className="mt-0.5 inline-flex items-center gap-1 text-xs text-text-muted">
                        <MapPin className="h-3 w-3 shrink-0" aria-hidden="true" />
                        <span>{row.place}</span>
                      </p>
                    </div>

                    <div className="min-w-0">
                      <p className="text-sm text-text leading-snug">
                        {row.paymentLabel}
                      </p>
                      {row.paymentNote && (
                        <p className="mt-0.5 text-xs text-text-muted">
                          {row.paymentNote}
                        </p>
                      )}
                    </div>

                    <div className="md:text-right">
                      <StopRewardCell row={row} currency={vm.currency} />
                    </div>

                    <div className="md:justify-self-end">
                      <button
                        type="button"
                        data-testid={`landing-see-stop-${row.poiId}`}
                        aria-label={`See ${row.title} on the map`}
                        onClick={() => onOpenStop?.(row.poiId)}
                        className="inline-flex items-center gap-1.5 border border-border/40 bg-surface px-3 py-1.5 text-xs font-medium text-text hover:bg-accent-2/60 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary transition-colors dur-fast cursor-pointer"
                      >
                        <span>See it</span>
                        <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
                      </button>
                    </div>
                  </li>
                ))}
              </ol>
            </div>
          ))}
        </div>
      </section>

      {/* 2. How TripWise chose */}
      <section
        aria-labelledby="landing-how-chose-heading"
        data-testid="landing-section-how-chose"
        className="w-full border-t border-border/20 bg-surface"
      >
        <div className="mx-auto max-w-5xl px-6 md:px-10 py-20 md:py-28 flex flex-col gap-12">
          <div className="flex flex-col gap-3 max-w-3xl">
            <NotchLabel>Decision record</NotchLabel>
            <h2
              id="landing-how-chose-heading"
              className="text-3xl md:text-4xl font-semibold tracking-tight text-text"
            >
              How TripWise chose
            </h2>
            <p className="text-base text-text-muted leading-relaxed">
              {vm.paymentOverview} {vm.summary}
            </p>
          </div>

          {/* Payment strategy */}
          <div className="flex flex-col gap-4 pt-8 border-t border-border/20">
            <h3 className="font-mono text-xs uppercase tracking-wider text-text-muted">
              Payment strategy
            </h3>
            <ul
              data-testid="landing-payment-strategy-list"
              className="divide-y divide-border/15 border-y border-border/20 bg-bg"
            >
              {vm.paymentStrategy.map((item) => (
                <li
                  key={item.lineId}
                  className="px-4 py-3.5 flex flex-col sm:flex-row sm:items-baseline justify-between gap-2"
                >
                  <p className="text-sm text-text leading-relaxed">
                    {item.actionSentence}
                  </p>
                  <span className="font-mono text-xs text-text-muted shrink-0">
                    {item.cardName} · {item.channelLabel}
                  </span>
                </li>
              ))}
            </ul>
          </div>

          {/* Assumptions & Provenance warnings */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-10 pt-8 border-t border-border/20">
            <div className="flex flex-col gap-3">
              <h3 className="font-mono text-xs uppercase tracking-wider text-text-muted">
                Assumptions in this sample
              </h3>
              <ul
                data-testid="landing-assumptions-list"
                className="flex flex-col gap-2.5 text-sm text-text-muted leading-relaxed list-disc pl-4"
              >
                {vm.assumptions.map((assumption) => (
                  <li key={assumption}>{assumption}</li>
                ))}
              </ul>
            </div>

            <div className="flex flex-col gap-3">
              <div className="flex items-center gap-2.5">
                <h3 className="font-mono text-xs uppercase tracking-wider text-text-muted">
                  Provenance warnings
                </h3>
                <TrustChip variant="warning" label="Needs verification" />
              </div>
              <ul
                data-testid="landing-warnings-list"
                className="flex flex-col gap-2.5"
              >
                {vm.provenanceWarnings.map((warning) => (
                  <li
                    key={warning}
                    className="border-l-2 border-accent-4 pl-3 py-1 font-mono text-xs text-text"
                  >
                    {warning}
                  </li>
                ))}
              </ul>
              <p className="mt-2 text-xs text-text-muted leading-relaxed">
                {vm.sampleLabel}.
              </p>
            </div>
          </div>

          {/* Sources and verification status */}
          <div className="flex flex-col gap-4 pt-8 border-t border-border/20">
            <h3 className="font-mono text-xs uppercase tracking-wider text-text-muted">
              Sources and verification status
            </h3>
            <ul
              data-testid="landing-sources-list"
              className="divide-y divide-border/15 border-y border-border/20 bg-bg"
            >
              {vm.sources.map((src) => (
                <li
                  key={src.key}
                  data-testid={`landing-source-${src.factId}`}
                  className="px-4 py-3.5 grid grid-cols-1 md:grid-cols-[140px_1fr_auto] gap-2 md:gap-6 items-start md:items-center"
                >
                  <span className="font-mono text-xs uppercase tracking-wider text-text-muted">
                    {src.kindLabel}
                  </span>
                  <div className="min-w-0">
                    <p className="text-sm text-text leading-snug">
                      {src.description}
                    </p>
                    <p className="mt-1 font-mono text-xs text-text-muted">
                      {src.factId} · {src.sourceType} · {src.dateLabel}:{" "}
                      <span className="tabular-nums">{src.dateValue}</span>
                    </p>
                  </div>
                  <div className="md:justify-self-end">
                    <TrustChip
                      variant={src.needsVerification ? "needs-verification" : "verified"}
                      label={src.verifiedBy}
                    />
                  </div>
                </li>
              ))}
            </ul>
            <p className="text-xs text-text-muted leading-relaxed">
              {vm.footer}
            </p>
          </div>
        </div>
      </section>

      {/* 3. Plan your own trip */}
      <section
        aria-labelledby="landing-plan-own-heading"
        data-testid="landing-section-plan-own"
        className="w-full border-t border-border/20 bg-bg"
      >
        <div className="mx-auto max-w-5xl px-6 md:px-10 py-20 md:py-28 flex flex-col md:flex-row md:items-end justify-between gap-8">
          <div className="flex flex-col gap-3 max-w-xl">
            <NotchLabel>Your itinerary</NotchLabel>
            <h2
              id="landing-plan-own-heading"
              className="text-3xl md:text-4xl font-semibold tracking-tight text-text"
            >
              Plan your own trip
            </h2>
            <p className="text-base text-text-muted leading-relaxed">
              Enter your destination, dates, and cards to generate a tailored
              itinerary and payment plan.
            </p>
          </div>

          <Link
            href="/plan"
            data-testid="landing-plan-cta"
            className="inline-flex items-center justify-center gap-2.5 bg-primary hover:bg-primary-hover text-text-on-primary px-7 py-4 text-sm font-medium tracking-wide transition-colors dur-fast focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary shrink-0"
          >
            <span>Plan your own trip</span>
            <ArrowRight className="h-4 w-4" aria-hidden="true" />
          </Link>
        </div>
      </section>
    </div>
  );
}
