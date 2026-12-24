"use client";

import React, { useState, useEffect } from "react";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { TrustChip } from "./trust-chip";
import type { PlaceSearchResult } from "@/lib/api";
import { Search, MapPin } from "lucide-react";

interface ActivityPickerDialogProps {
  isOpen: boolean;
  onClose: () => void;
  destination: string;
  onSelect: (poiId: string) => void;
  title: string;
  currentPoiId?: string;
}

const CATEGORIES = [
  { value: "all", label: "All" },
  { value: "food", label: "Food" },
  { value: "culture", label: "Culture" },
  { value: "nature", label: "Nature" },
  { value: "attractions", label: "Attractions" },
];

export function ActivityPickerDialog({
  isOpen,
  onClose,
  destination,
  onSelect,
  title,
  currentPoiId,
}: ActivityPickerDialogProps) {
  const [query, setQuery] = useState("");
  const [selectedCategory, setSelectedCategory] = useState("all");
  const [results, setResults] = useState<PlaceSearchResult[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);

  const handleClose = () => {
    setQuery("");
    setSelectedCategory("all");
    setResults([]);
    setSearchError(null);
    onClose();
  };

  useEffect(() => {
    if (!isOpen) return;

    const timer = setTimeout(async () => {
      setIsLoading(true);
      setSearchError(null);
      try {
        const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";
        const resp = await fetch(`${apiBase}/places/search`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            destination,
            query,
            category: selectedCategory === "all" ? null : selectedCategory,
            limit: 15,
          }),
        });
        if (!resp.ok) {
          throw new Error(`Search failed (${resp.status}): ${resp.statusText}`);
        }
        const data = await resp.json();
        setResults(data.results || []);
      } catch (err: unknown) {
        setSearchError(err instanceof Error ? err.message : "Failed to search places");
      } finally {
        setIsLoading(false);
      }
    }, 200);

    return () => clearTimeout(timer);
  }, [isOpen, query, selectedCategory, destination]);

  return (
    <Dialog open={isOpen} onOpenChange={(open) => !open && handleClose()}>
      <DialogContent className="flex max-h-[85vh] flex-col overflow-hidden sm:max-w-xl">
        <DialogHeader>
          <DialogTitle className="font-ui text-h3 text-text font-semibold">{title}</DialogTitle>
        </DialogHeader>

        <div className="space-y-3 my-2">
          <div className="relative">
            <Search className="absolute left-3.5 top-4 size-4 text-text-muted" />
            <Input
              type="search"
              placeholder="Search places by name or category"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              className="pl-10"
              autoFocus
            />
          </div>

          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Filter by category">
            {CATEGORIES.map((cat) => (
              <button
                key={cat.value}
                type="button"
                onClick={() => setSelectedCategory(cat.value)}
                className={`min-h-11 cursor-pointer rounded-md px-4 text-[15px] font-semibold transition-colors ${
                  selectedCategory === cat.value
                    ? "bg-primary text-text-on-primary"
                    : "bg-accent-2 text-text hover:bg-accent-1"
                }`}
                aria-pressed={selectedCategory === cat.value}
              >
                {cat.label}
              </button>
            ))}
          </div>
        </div>

        {searchError && (
          <div className="my-2 rounded-lg border border-danger px-4 py-3 text-[15px] text-danger" role="alert">
            {searchError}
          </div>
        )}

        <div className="flex-1 overflow-y-auto my-2 divide-y divide-border pr-1" role="list">
          {isLoading && (
            <div className="py-8 text-center text-[15px] text-text-muted">
              Looking for places
            </div>
          )}

          {!isLoading && results.length === 0 && (
            <div className="py-8 text-center text-[15px] text-text-muted">
              No venues found matching your search in {destination}.
            </div>
          )}

          {!isLoading &&
            results.map((place) => {
              const isCurrent = place.poi_id === currentPoiId;

              return (
                <div
                  key={place.poi_id}
                  role="listitem"
                  className={`flex items-center justify-between gap-4 py-4 ${
                    isCurrent ? "opacity-60" : ""
                  }`}
                >
                  <div className="space-y-1 flex-1 min-w-0">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="break-words text-[16px] font-semibold text-text">{place.name}</span>
                      <span className="text-[14px] capitalize text-text-muted">{place.category}</span>
                    </div>

                    {place.area && (
                      <div className="flex items-center gap-1.5 text-[14px] text-text-muted">
                        <MapPin className="size-3.5 shrink-0" />
                        <span>{place.area}</span>
                      </div>
                    )}

                    <div className="pt-1">
                      <TrustChip
                        variant={place.evidence.needs_verification ? "needs-verification" : "verified"}
                        label={place.evidence.needs_verification ? "Needs verification" : place.evidence.status}
                      />
                    </div>
                  </div>

                  <Button
                    type="button"
                    disabled={isCurrent}
                    onClick={() => {
                      onSelect(place.poi_id);
                      handleClose();
                    }}
                    className="shrink-0"
                    aria-label={`Select ${place.name}`}
                  >
                    {isCurrent ? "Current" : "Select"}
                  </Button>
                </div>
              );
            })}
        </div>
      </DialogContent>
    </Dialog>
  );
}
