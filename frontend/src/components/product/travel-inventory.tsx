"use client";

import { useEffect, useState } from "react";
import type { AwardSeatSighting, HotelLoyaltyNote, InventoryQuoteSummary, TravelInventorySummary } from "@/lib/api";
import { formatAirportTime, formatDay, formatMoment } from "@/lib/plan/dates";
import { MoneyText } from "./money-text";
import { TrustChip } from "./trust-chip";

function Quote({ quote, label, currency }: { quote: InventoryQuoteSummary; label: string; currency: string }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  const old = quote.status === "stale" || (["live", "cached"].includes(quote.status) && quote.expires_at != null && now >= Date.parse(quote.expires_at));
  const trust = quote.needs_verification || old || quote.status === "verify_required" ? "needs-verification" : quote.status === "live" ? "verified" : "warning";
  return (
    <article className="space-y-2.5 rounded-xl border border-border bg-surface p-5" data-testid={`inventory-${quote.domain}`}>
      <div className="flex items-center justify-between gap-3">
        <h3 className="text-[17px] font-semibold text-text">{quote.property_name ?? label}</h3>
        <TrustChip variant={trust} label={old ? "Old price · check again" : "Check before booking"} />
      </div>
      {(quote.flight_segments ?? []).map((segment, index) => (
        <p key={`${segment.flight_number}-${index}`} className="text-[14px] text-text-muted">
          {segment.marketing_airline} {segment.flight_number}: {segment.origin} to {segment.destination}, {formatAirportTime(segment.departure_at)} to {formatAirportTime(segment.arrival_at)} (airport local times)
        </p>
      ))}
      <p className="text-[15px] text-text-muted">{quote.attribution ?? quote.provider_id}</p>
      {quote.provider_id === "openbnb" ? <p className="text-[14px] text-text-muted">Found on Airbnb via OpenBnB. Check the price before booking.</p> : null}
      {quote.hotel_loyalty ? <HotelProgram note={quote.hotel_loyalty} /> : null}
      <div className="flex flex-wrap gap-x-5 gap-y-1 text-[15px]">
        <span>Price found: <MoneyText minor={quote.source_amount_minor} currency={quote.source_currency} /></span>
        {quote.converted_amount_minor != null && <span>In your plan: <MoneyText minor={quote.converted_amount_minor} currency={currency} /></span>}
        <span>{quote.price_scope.basis === "party_total" && quote.price_scope.scope_verified ? "Total for the searched trip" : quote.price_scope.basis.startsWith("sample_") ? "Sample estimate" : "Price scope not confirmed"}</span>
      </div>
      {old && <p role="status" className="text-[14px] text-text-muted">This saved price has expired. It remains in your estimate and has not been refreshed.</p>}
      <p className="text-[14px] text-text-muted">Retrieved {formatMoment(quote.retrieved_at)}.</p>
      {(quote.limitations ?? []).map((limitation) => <p key={limitation} className="text-[14px] text-text-muted">{limitation}</p>)}
      {quote.deep_link_url && <a className="inline-flex min-h-11 items-center text-[15px] font-semibold text-primary underline-offset-4 hover:underline" href={quote.deep_link_url} target="_blank" rel="noopener noreferrer">{quote.provider_id === "openbnb" ? "View on Airbnb" : "View provider details"}</a>}
    </article>
  );
}

/** The hotel chain's own points, which a booking on another site usually misses. */
function HotelProgram({ note }: { note: HotelLoyaltyNote }) {
  return (
    <div className="space-y-1.5 rounded-lg bg-accent-2 p-3.5" data-testid="hotel-loyalty">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-[15px] font-semibold text-text">{note.program_name}</p>
        <TrustChip variant="needs-verification" label="Not checked yet" />
      </div>
      <p className="text-[14px] text-text">{note.message}</p>
      {note.source_url && <a className="inline-flex min-h-11 items-center text-[14px] font-semibold text-primary underline-offset-4 hover:underline" href={note.source_url} target="_blank" rel="noopener noreferrer">See the program&rsquo;s rules</a>}
    </div>
  );
}

function waitWords(minutes: number): string {
  const rest = minutes % 60;
  return `${Math.floor(minutes / 60)} h${rest ? ` ${rest} min` : ""}`;
}

const CABINS: Record<AwardSeatSighting["cabin"], string> = {
  economy: "Economy", premium: "Premium economy", business: "Business", first: "First",
};

function seatsSeen(row: AwardSeatSighting): string {
  if (row.seats_seen == null) return "Seat count not given";
  return `${row.seats_seen} ${row.seats_seen === 1 ? "seat" : "seats"} seen`;
}

/** Which flights these are. Only what the source gave, so nothing when it gave nothing. */
function AwardFlights({ row }: { row: AwardSeatSighting }) {
  const times = row.departs_local && row.arrives_local
    ? `${formatAirportTime(row.departs_local)} to ${formatAirportTime(row.arrives_local)} (airport local times)`
    : null;
  const line = [row.flight_numbers, times, row.total_minutes ? `${waitWords(row.total_minutes)} in all` : null].filter(Boolean).join(" · ");
  return line ? <p className="text-[14px] text-text">{line}</p> : null;
}

type PointRoute = NonNullable<AwardSeatSighting["point_routes"]>[number];
const count = (points: number) => points.toLocaleString("en-IN");

/** One balance or card, in words. Every number was worked out by the server. */
function routeWords(route: PointRoute, program: string): string {
  const own = !route.provenance?.length;
  const have = route.balance == null ? "" : count(route.balance);
  if (own) return route.enough ? `You have enough ${program} points: ${count(route.points_needed)} of your ${have}.` : `You have ${have} of the ${count(route.points_needed)} ${program} points needed.`;
  const need = `${count(route.points_needed)} ${route.source_name}`;
  const parts = [
    route.enough == null ? `It would take ${need}. Add your balance to see if you have enough.`
      : route.enough ? `You have enough: it would take ${need}, and you have ${have}.`
      : `Not enough yet: it would take ${need}, and you have ${have}.`,
    route.already_there ? `That counts the ${count(route.already_there)} you already have in ${program}.` : "",
    route.via_name ? `The points go through ${route.via_name} first.` : "",
    route.rate_last_day ? `This rate ends after ${formatDay(route.rate_last_day, true)}.` : "",
  ];
  return parts.filter(Boolean).join(" ");
}

function YourPoints({ row, routes }: { row: AwardSeatSighting; routes: PointRoute[] }) {
  const unchecked = routes.some((route) => route.provenance?.some((mark) => mark.needs_verification));
  return (
    <div className="space-y-1.5 rounded-lg bg-accent-2 p-3.5" data-testid="your-points">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-[15px] font-semibold text-text">Your points</p>
        {unchecked ? <TrustChip variant="needs-verification" label="Transfer rate not checked" /> : null}
      </div>
      {routes.length
        ? routes.map((route) => <p key={route.source_id} className="text-[14px] text-text">{routeWords(route, row.program_name)}</p>)
        : <p className="text-[14px] text-text">We don&apos;t have a transfer rate from your points to {row.program_name}.</p>}
    </div>
  );
}

function AwardSeats({ rows }: { rows: AwardSeatSighting[] }) {
  const first = rows[0];
  if (!first) return null;
  const { origin, destination, depart_date: departs } = first;
  const day = formatDay(departs, true);
  return (
    <section aria-labelledby="award-seats-heading" className="space-y-4" data-testid="award-seats">
      <div>
        <h3 id="award-seats-heading" className="text-[17px] font-semibold text-text">Flights you might book with points · not in your budget</h3>
        <p className="mt-1.5 max-w-[70ch] text-[15px] text-text-muted">Seats someone saw earlier from {origin} to {destination} on {day}, one way. They may be gone. Check with the airline program first, and only then think about moving points: transfers can&apos;t be undone.</p>
      </div>
      <ul className="grid gap-5 md:grid-cols-2">
        {rows.map((row) => (
          <li key={row.sighting_id} className="space-y-2 rounded-xl border border-border bg-surface p-5">
            <div className="flex items-center justify-between gap-3">
              <p className="text-[16px] font-semibold text-text">{row.program_name}</p>
              <TrustChip variant="needs-verification" label={row.status === "stale" ? "Old sighting · check again" : "Seen earlier · not confirmed"} />
            </div>
            <p className="text-[15px] text-text">
              <span className="font-semibold tabular-nums">{row.points_total.toLocaleString("en-IN")} points</span>
              {row.travelers > 1 ? ` for ${row.travelers} travelers` : ""}
              {row.fees_minor != null && row.fees_currency ? <> + <MoneyText minor={row.fees_minor} currency={row.fees_currency} /> in taxes</> : ", taxes not given"}
            </p>
            <p className="text-[14px] text-text-muted">{[CABINS[row.cabin], row.stops == null ? null : row.stops === 0 ? "Nonstop" : `${row.stops} ${row.stops === 1 ? "stop" : "stops"}`, seatsSeen(row)].filter(Boolean).join(" · ")}</p>
            <AwardFlights row={row} />
            {row.point_routes ? <YourPoints row={row} routes={row.point_routes} /> : null}
            {row.long_layover_airport && row.long_layover_minutes ? <p className="text-[14px] font-medium text-text">Long wait in {row.long_layover_airport}: {waitWords(row.long_layover_minutes)}.</p> : null}
            <p className="text-[14px] text-text-muted">Last seen <time dateTime={row.last_seen_at}>{formatMoment(row.last_seen_at)}</time>{row.attribution ? ` by ${row.attribution}` : ""}.</p>
            {row.source_url && <a className="inline-flex min-h-11 items-center text-[15px] font-semibold text-primary underline-offset-4 hover:underline" href={row.source_url} target="_blank" rel="noopener noreferrer" aria-label={`See the ${row.program_name} sighting (opens in a new tab)`}>See this sighting</a>}
          </li>
        ))}
      </ul>
    </section>
  );
}

export function TravelInventory({ inventory, currency }: { inventory: TravelInventorySummary; currency: string }) {
  const quotes = [
    inventory.flight ? <Quote key="flight" quote={inventory.flight} label="Flight" currency={currency} /> : null,
    inventory.hotel ? <Quote key="hotel" quote={inventory.hotel} label="Hotel" currency={currency} /> : null,
  ].filter(Boolean);
  return (
    <section aria-label="Flight and hotel prices" className="space-y-5" data-testid="travel-inventory">
      <div>
        <h2 className="font-ui text-h2 font-semibold tracking-[-0.02em]">Flight and hotel prices</h2>
        <p className="mt-2 max-w-[70ch] text-[16px] text-text-muted">The plan is worked out from these. Check the price, fees and availability before you book.</p>
      </div>
      <div className="grid gap-5 md:grid-cols-2">{quotes}</div>
      {inventory.award_sightings?.length ? <AwardSeats rows={inventory.award_sightings} /> : null}
      {inventory.rental_discoveries?.length ? <div className="space-y-3" aria-label="Rental discoveries">
        <h3 className="font-semibold text-text">Rental discoveries · not included in budget</h3>
        {inventory.rental_discoveries.map((item, index) => <article key={`${item.listing_id ?? "unidentified"}-${index}`} className="rounded-lg border border-border bg-surface p-5 text-text">
          <p className="font-semibold">{item.title ?? "Rental listing"}</p>
          <p className="text-sm text-text-muted">{item.check_in} to {item.check_out} · {item.origin === "synthetic_fixture" ? "Synthetic sample" : "OpenBnB listing"}</p>
          {item.advertised_nightly_minor != null && item.currency ? <p>Advertised nightly: <MoneyText minor={item.advertised_nightly_minor} currency={item.currency} /></p> : null}
          <p className="text-sm text-text-muted">{item.reason.replaceAll("_", " ")}.</p>
          {(item.limitations ?? []).map((text) => <p className="text-sm text-text-muted" key={text}>{text}</p>)}
          {item.source_url ? <a className="underline" href={item.source_url} target="_blank" rel="noopener noreferrer">View listing details</a> : null}
        </article>)}
      </div> : null}
      {inventory.limitations?.map((limitation) => <p key={limitation} className="text-[14px] text-text-muted">{limitation}</p>)}
      {inventory.alternatives?.length ? <p className="text-[14px] text-text-muted">{inventory.alternatives.length} other {inventory.alternatives.length === 1 ? "price was" : "prices were"} compared.</p> : null}
    </section>
  );
}
