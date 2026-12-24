"use client";

import { useId, useState } from "react";
import { Input } from "@/components/ui/input";
import { CoverImage, coverFor, hasOwnCover } from "@/components/product/city-cover";
import type { PlaceOption } from "@/lib/api";
import { exactPlace, matchingPlaces, placeLabel } from "@/lib/plan/places";
import { cn } from "@/lib/utils";

interface CityPickerProps {
  id: string;
  label: string;
  options: PlaceOption[];
  /** A place code, or "" while nothing is chosen. */
  value: string;
  onChange: (code: string) => void;
  error?: string;
  disabled?: boolean;
}

/** Type a city or airport, or pick one from the list. */
export function CityPicker({ id, label, options, value, onChange, error, disabled }: CityPickerProps) {
  const listId = useId();
  const chosen = options.find((place) => place.code === value);
  // While someone is typing, their own words stay in the box; otherwise it shows the choice.
  const [draft, setDraft] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const text = draft ?? (chosen ? placeLabel(chosen) : value);
  const matches = matchingPlaces(options, draft ?? "");
  const unknown = draft !== null && draft.trim() !== "" && matches.length === 0;

  const pick = (place: PlaceOption) => {
    onChange(place.code);
    setDraft(null);
    setOpen(false);
    setActive(-1);
  };
  const type = (next: string) => {
    setDraft(next);
    setOpen(true);
    setActive(-1);
    onChange(exactPlace(options, next)?.code ?? "");
  };
  const onKeyDown = (event: React.KeyboardEvent) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      setOpen(true);
      if (matches.length > 0) {
        const step = event.key === "ArrowDown" ? 1 : -1;
        setActive((current) => (current === -1 && step === -1 ? matches.length - 1 : (current + step + matches.length) % matches.length));
      }
    } else if (event.key === "Enter" && open) {
      const place = matches[active] ?? (draft && matches.length === 1 ? matches[0] : undefined);
      if (place) { event.preventDefault(); pick(place); }
    } else if (event.key === "Escape" && open) {
      event.preventDefault();
      setOpen(false);
    }
  };

  return (
    <div className="relative">
      <label htmlFor={id} className="mb-1.5 block text-[15px] font-semibold text-text">{label}</label>
      <Input
        id={id}
        role="combobox"
        autoComplete="off"
        aria-expanded={open}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={open && active >= 0 ? `${listId}-${active}` : undefined}
        aria-invalid={error ? true : undefined}
        aria-describedby={error || unknown ? `${id}-note` : undefined}
        placeholder="City or airport"
        value={text}
        disabled={disabled}
        onChange={(event) => type(event.target.value)}
        onFocus={(event) => event.target.select()}
        onClick={() => setOpen(true)}
        onBlur={() => {
          setOpen(false);
          if (chosen || draft?.trim() === "") setDraft(null);
        }}
        onKeyDown={onKeyDown}
      />
      {open && matches.length > 0 ? (
        <ul id={listId} role="listbox" aria-label={label} className="absolute inset-x-0 top-full z-20 mt-1.5 max-h-80 overflow-y-auto rounded-lg bg-surface p-1.5 shadow-3">
          {matches.map((place, index) => (
            <li
              key={place.code}
              id={`${listId}-${index}`}
              role="option"
              aria-selected={place.code === value}
              // Keep focus in the box, so its blur does not close the list before the click lands.
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => pick(place)}
              className={cn(
                "flex min-h-14 cursor-pointer items-center gap-3 rounded-md px-2 py-1.5 text-[16px] text-text hover:bg-accent-2",
                index === active ? "bg-accent-2" : "",
              )}
            >
              {hasOwnCover(place.code) ? <span className="relative h-10 w-14 shrink-0 overflow-hidden rounded-sm bg-deep"><CoverImage view={coverFor(place.code)} sizes="56px" /></span> : null}
              <span className="mr-auto"><span className="font-semibold">{place.name}</span> <span className="text-text-muted">{place.code}</span></span>
              {!place.available ? <span className="text-[13px] text-text-muted">Not ready yet</span>
                : !place.prices_available ? <span className="text-[13px] text-text-muted">No prices yet</span> : null}
            </li>
          ))}
        </ul>
      ) : null}
      {error ? <p id={`${id}-note`} role="alert" className="mt-1.5 text-[14px] font-medium text-danger">{error}</p>
        : unknown ? <p id={`${id}-note`} role="status" className="mt-1.5 text-[14px] text-text">We don&rsquo;t cover {draft?.trim()} yet.</p> : null}
    </div>
  );
}
