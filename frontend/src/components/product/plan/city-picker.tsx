"use client";

import { use, useId, useState } from "react";
import { CheckIcon, MapPinIcon, PlaneTakeoffIcon } from "lucide-react";
import { CoverImage } from "@/components/product/city-cover";
import { ScenePreview } from "@/components/product/scene-backdrop";
import { coverFor, hasOwnCover } from "@/lib/scenes/scenes";
import { CELL_INPUT, FieldCell } from "@/components/ui/field-cell";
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
  /** Where the trip begins shows a plane; where it ends shows a pin. */
  leaving?: boolean;
}

/** Type a city or airport, or pick one from the list, where a city we can show is shown. */
export function CityPicker({ id, label, options, value, onChange, error, disabled, leaving = false }: CityPickerProps) {
  const listId = useId();
  const chosen = options.find((place) => place.code === value);
  // While someone is typing, their own words stay in the box; otherwise it shows the choice.
  const [draft, setDraft] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  // The place a trip goes to is shown behind the page while it is pointed at.
  const showBehind = use(ScenePreview);
  const preview = (place?: PlaceOption) => { if (!leaving) showBehind?.(place && hasOwnCover(place.code) ? coverFor(place.code) : null); };
  const text = draft ?? (chosen ? placeLabel(chosen) : value);
  const matches = matchingPlaces(options, draft ?? "");
  const unknown = draft !== null && draft.trim() !== "" && matches.length === 0;

  const pick = (place: PlaceOption) => {
    onChange(place.code);
    setDraft(null);
    setOpen(false);
    setActive(-1);
    preview();
  };
  const type = (next: string) => {
    setDraft(next);
    setOpen(true);
    setActive(-1);
    onChange(exactPlace(options, next)?.code ?? "");
  };
  const point = (index: number) => {
    setActive(index);
    preview(matches[index]);
    document.getElementById(`${listId}-${index}`)?.scrollIntoView({ block: "nearest" });
  };
  const onKeyDown = (event: React.KeyboardEvent) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      setOpen(true);
      if (matches.length > 0) {
        const step = event.key === "ArrowDown" ? 1 : -1;
        point(active === -1 && step === -1 ? matches.length - 1 : (active + step + matches.length) % matches.length);
      }
    } else if (event.key === "Enter" && open) {
      const place = matches[active] ?? (draft && matches.length === 1 ? matches[0] : undefined);
      if (place) { event.preventDefault(); pick(place); }
    } else if (event.key === "Escape" && open) {
      event.preventDefault();
      setOpen(false);
      preview();
    }
  };

  return (
    <div className="relative">
      <FieldCell id={id} label={label} icon={leaving ? <PlaneTakeoffIcon /> : <MapPinIcon />} error={error} note={unknown ? <p role="status" className="text-text">We don&rsquo;t cover {draft?.trim()} yet.</p> : undefined}>
        <input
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
            preview();
            if (chosen || draft?.trim() === "") setDraft(null);
          }}
          onKeyDown={onKeyDown}
          className={CELL_INPUT}
        />
      </FieldCell>
      {open && matches.length > 0 ? (
        <ul id={listId} role="listbox" aria-label={label} onPointerLeave={() => preview()} className="popup absolute left-0 top-[86px] z-30 max-h-[min(440px,56svh)] w-full min-w-[min(340px,calc(100vw-40px))] origin-top overflow-y-auto overscroll-contain rounded-xl border border-border bg-surface p-2 shadow-3">
          {matches.map((place, index) => {
            const picked = place.code === value;
            return (
              <li
                key={place.code}
                id={`${listId}-${index}`}
                role="option"
                aria-selected={picked}
                // Keep focus in the box, so its blur does not close the list before the click lands.
                onMouseDown={(event) => event.preventDefault()}
                onClick={() => pick(place)}
                onPointerEnter={(event) => { if (event.pointerType === "mouse") preview(place); }}
                className={cn("cover flex min-h-16 cursor-pointer items-center gap-3.5 rounded-lg p-2 pr-3 text-text hover:bg-accent-2", index === active && "bg-accent-2")}
              >
                {hasOwnCover(place.code)
                  ? <span className="relative h-13 w-20 shrink-0 overflow-hidden rounded-md bg-deep"><CoverImage view={coverFor(place.code)} sizes="160px" /></span>
                  : <span aria-hidden="true" className="grid h-13 w-20 shrink-0 place-items-center rounded-md bg-accent-1 text-[15px] font-semibold tracking-[0.02em] text-primary-hover">{place.code}</span>}
                <span className="min-w-0 flex-1">
                  <span className="block text-[17px] font-semibold leading-snug tracking-[-0.012em]">{place.name} <span className="font-normal text-text-muted">{place.code}</span></span>
                  {!place.available ? <span className="block text-[14px] text-text-muted">Not ready yet</span>
                    : !place.prices_available ? <span className="block text-[14px] text-text-muted">Day plan, no prices yet</span> : null}
                </span>
                {picked ? <CheckIcon aria-hidden="true" className="size-5 shrink-0 text-primary" /> : null}
              </li>
            );
          })}
        </ul>
      ) : null}
    </div>
  );
}
