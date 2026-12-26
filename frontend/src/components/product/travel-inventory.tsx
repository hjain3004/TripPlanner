"use client";

import { useEffect, useState } from "react";
import type { InventoryQuoteSummary, TravelInventorySummary } from "@/lib/api";
import { MoneyText } from "./money-text";
import { TrustChip } from "./trust-chip";

function Quote({ quote, label }: { quote: InventoryQuoteSummary; label: string }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  const old = quote.status === "stale" || (["live", "cached"].includes(quote.status) && quote.expires_at != null && now >= Date.parse(quote.expires_at));
  const trust = quote.needs_verification || old || quote.status === "verify_required" ? "needs-verification" : quote.status === "live" ? "verified" : "warning";
  return (
    <article className="space-y-2.5 rounded-lg border border-border bg-surface p-5" data-testid={`inventory-${quote.domain}`}>
      <div className="flex items-center justify-between gap-3">
        <h3 className="text-[17px] font-semibold text-text">{quote.property_name ?? label}</h3>
        <TrustChip variant={trust} label={old ? "Old price · check again" : "Check before booking"} />
      </div>
      {(quote.flight_segments ?? []).map((segment, index) => (
        <p key={`${segment.flight_number}-${index}`} className="text-[14px] text-text-muted">
          {segment.marketing_airline} {segment.flight_number}: {segment.origin} to {segment.destination}, {segment.departure_at.slice(0, 16).replace("T", " ")} to {segment.arrival_at.slice(0, 16).replace("T", " ")} (airport local times)
        </p>
      ))}
      <p className="text-[15px] text-text-muted">{quote.attribution ?? quote.provider_id}</p>
      <div className="flex flex-wrap gap-x-5 gap-y-1 text-[15px]">
        <span>Source: <MoneyText minor={quote.source_amount_minor} currency={quote.source_currency} /></span>
        {quote.converted_amount_minor != null && <span>Computed line: <MoneyText minor={quote.converted_amount_minor} /></span>}
        <span>{quote.price_scope.basis === "party_total" ? "Total for the searched trip" : quote.price_scope.basis.startsWith("sample_") ? "Sample estimate" : "Price scope not confirmed"}</span>
      </div>
      {old && <p role="status" className="text-[14px] text-text-muted">This saved price has expired. It remains in your estimate and has not been refreshed.</p>}
      <p className="text-[14px] text-text-muted">Retrieved {new Date(quote.retrieved_at).toLocaleString()}.</p>
      {(quote.limitations ?? []).map((limitation) => <p key={limitation} className="text-[14px] text-text-muted">{limitation}</p>)}
      {quote.deep_link_url && <a className="inline-flex min-h-11 items-center text-[15px] font-semibold text-primary underline-offset-4 hover:underline" href={quote.deep_link_url} target="_blank" rel="noopener noreferrer">View provider details</a>}
    </article>
  );
}

export function TravelInventory({ inventory }: { inventory: TravelInventorySummary }) {
  const quotes = [
    inventory.flight ? <Quote key="flight" quote={inventory.flight} label="Flight evidence" /> : null,
    inventory.hotel ? <Quote key="hotel" quote={inventory.hotel} label="Stay evidence" /> : null,
  ].filter(Boolean);
  return (
    <section aria-label="Travel inventory evidence" className="space-y-5" data-testid="travel-inventory">
      <div>
        <h2 className="font-ui text-h2 font-semibold tracking-[-0.02em]">Travel inventory evidence</h2>
        <p className="mt-2 max-w-[70ch] text-[16px] text-text-muted">These saved prices are estimates. Check price, fees and availability before booking.</p>
      </div>
      <div className="grid gap-5 md:grid-cols-2">{quotes}</div>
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
      {inventory.alternatives?.length ? <p className="text-[14px] text-text-muted">{inventory.alternatives.length} alternative quote(s) retained for comparison.</p> : null}
    </section>
  );
}
