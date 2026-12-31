"use client";

import { useState } from "react";
import {
  apiClient,
  csrfHeaders,
  lookupTripadvisorRatingPlacesTripadvisorPost,
  type TripadvisorRatingResponse,
} from "@/lib/api";

function safeTripadvisorHref(raw: string): string | null {
  try {
    const parsed = new URL(raw);
    if (parsed.protocol !== "https:") return null;
    const host = parsed.hostname.toLowerCase();
    if (host === "tripadvisor.com" || host.endsWith(".tripadvisor.com")) {
      return parsed.toString();
    }
    return null;
  } catch {
    return null;
  }
}

function formatReadTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

interface TripadvisorRatingButtonProps {
  destination: string;
  placeId: string;
  placeName: string;
}

/** On-demand Tripadvisor rating lookup kept only in component memory. */
export function TripadvisorRatingButton({
  destination,
  placeId,
  placeName,
}: TripadvisorRatingButtonProps) {
  const [loading, setLoading] = useState(false);
  const [data, setData] = useState<TripadvisorRatingResponse | null>(null);
  const [errorText, setErrorText] = useState<string | null>(null);

  const handleClick = async () => {
    if (loading) return;
    setLoading(true);
    setErrorText(null);
    try {
      const response = await lookupTripadvisorRatingPlacesTripadvisorPost({
        client: apiClient,
        headers: csrfHeaders(),
        body: { destination, place_id: placeId },
      });
      if (response.data) {
        setData(response.data);
      } else if (response.response?.status === 401) {
        setErrorText("Sign in to check Tripadvisor ratings.");
      } else if (response.response?.status === 429) {
        setErrorText("Daily Tripadvisor check limit reached.");
      } else if (response.response?.status === 404) {
        setData({ status: "not_found", read_at: new Date().toISOString() });
      } else {
        setErrorText("Tripadvisor is not reachable right now.");
      }
    } catch {
      setErrorText("Tripadvisor is not reachable right now.");
    } finally {
      setLoading(false);
    }
  };

  const result = data?.status === "found" ? data.result ?? null : null;
  const href = result ? safeTripadvisorHref(result.tripadvisor_url) : null;

  return (
    <div className="mx-4 border-t border-border py-2" data-testid="tripadvisor-rating-section">
      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          onClick={() => void handleClick()}
          disabled={loading}
          aria-busy={loading}
          className="inline-flex min-h-11 cursor-pointer items-center rounded-md text-[15px] font-semibold text-primary transition-colors hover:text-primary-hover disabled:cursor-not-allowed disabled:opacity-50"
        >
          {loading ? "Checking Tripadvisor..." : "Tripadvisor rating"}
        </button>
      </div>

      {errorText && (
        <p role="status" className="pb-2 text-[14px] text-text-muted">
          {errorText}
        </p>
      )}

      {data && data.status === "not_found" && (
        <p role="status" className="pb-2 text-[14px] text-text-muted">
          We couldn&apos;t find this place on Tripadvisor.
        </p>
      )}

      {data && data.status === "unavailable" && (
        <p role="status" className="pb-2 text-[14px] text-text-muted">
          Tripadvisor is unavailable right now{data.reason ? ` (${data.reason}).` : "."}
        </p>
      )}

      {data && data.status === "found" && result && href && (
        <div
          role="region"
          aria-label={`From Tripadvisor for ${placeName}`}
          className="mt-1 mb-2 rounded-lg border border-border bg-surface px-3 py-2.5 text-[14px] leading-relaxed text-text"
        >
          <p className="text-[12px] font-semibold uppercase tracking-wide text-text-muted">
            From Tripadvisor · read at {formatReadTime(data.read_at)}
          </p>
          <div className="mt-1 flex flex-wrap items-baseline gap-x-3 gap-y-1">
            <a
              href={href}
              target="_blank"
              rel="noopener noreferrer"
              className="break-words font-semibold text-primary underline underline-offset-2 hover:text-primary-hover"
            >
              {placeName}
            </a>
            {result.rating != null ? (
              <span className="tabular-nums text-text">{result.rating} / 5</span>
            ) : (
              <span className="text-text-muted">No rating listed</span>
            )}
            {result.review_count != null && (
              <a
                href={href}
                target="_blank"
                rel="noopener noreferrer"
                className="tabular-nums text-primary underline underline-offset-2 hover:text-primary-hover"
              >
                {result.review_count} reviews
              </a>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
