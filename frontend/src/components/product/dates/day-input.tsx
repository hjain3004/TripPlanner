"use client";

import { useState } from "react";
import { CELL_INPUT } from "@/components/ui/field-cell";
import { longDay, readDay } from "@/lib/plan/calendar";
import { opensCalendar, type DayDraft } from "@/lib/plan/calendar-keys";
import { today } from "@/lib/plan/dates";

export const UNREADABLE = "Type a day like 1 Aug 2027, or pick one.";

/** A day in words that can also be typed. Anything that reads as a day counts as soon as it does. */
export function DayInput({ id, value, onChange, onUnreadable, open, onOpen, onEnter, controls, invalid, describedBy, disabled, placeholder = "Pick a day" }: {
  id: string;
  value: string;
  onChange: (day: string) => void;
  onUnreadable: (unreadable: boolean) => void;
  open: boolean;
  onOpen: () => void;
  /** The key that moves from the box into the calendar. */
  onEnter: () => void;
  controls: string;
  invalid?: boolean;
  describedBy?: string;
  disabled?: boolean;
  placeholder?: string;
}) {
  // While someone is typing, their own words stay in the box.
  const [draft, setDraft] = useState<DayDraft | null>(null);
  // A day picked in the calendar replaces half-typed words.
  const text = draft && draft.made === value ? draft.text : value ? longDay(value) : "";
  return (
    <input
      id={id}
      type="text"
      role="combobox"
      autoComplete="off"
      aria-haspopup="dialog"
      aria-expanded={open}
      aria-controls={controls}
      aria-invalid={invalid || undefined}
      aria-describedby={describedBy}
      placeholder={placeholder}
      value={text}
      disabled={disabled}
      onChange={(event) => {
        const made = readDay(event.target.value, today()) ?? "";
        setDraft({ text: event.target.value, made });
        onUnreadable(false);
        onChange(made);
      }}
      onFocus={(event) => event.target.select()}
      onClick={onOpen}
      onBlur={() => {
        if (draft && !draft.made && draft.text.trim() !== "" && !value) onUnreadable(true);
        else setDraft(null);
      }}
      onKeyDown={(event) => {
        if (event.nativeEvent.isComposing || !opensCalendar(event.key, draft)) return;
        event.preventDefault();
        onEnter();
      }}
      className={CELL_INPUT}
    />
  );
}
