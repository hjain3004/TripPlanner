"use client";

import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { CalendarIcon } from "lucide-react";
import { Popover } from "radix-ui";
import { Calendar } from "@/components/product/dates/calendar";
import { DayInput, UNREADABLE } from "@/components/product/dates/day-input";
import { FieldCell } from "@/components/ui/field-cell";
import { addDays, formatDay, nightsBetween, today } from "@/lib/plan/dates";
import { cn } from "@/lib/utils";

const PANEL = "popup z-50 max-w-[calc(100vw-16px)] origin-(--radix-popover-content-transform-origin) max-h-(--radix-popover-content-available-height) overflow-y-auto overscroll-contain rounded-xl border border-border bg-surface p-4 pb-0 text-text shadow-3 outline-none sm:p-6 sm:pb-0";
const CALENDAR_HEIGHT = 500;
const LENGTHS = [3, 4, 5, 7, 10, 14] as const;

/** The boxes and the calendar that belongs to them. Pressing a box is not "outside" the calendar. */
function Shell({ open, onClose, panelId, label, boxes, children }: { open: boolean; onClose: () => void; panelId: string; label: string; boxes: ReactNode; children: ReactNode }) {
  const anchor = useRef<HTMLDivElement>(null);
  const ownBox = (event: Event) => { if (event.target instanceof Node && anchor.current?.contains(event.target)) event.preventDefault(); };
  // Near the foot of the window the page moves up, so the whole calendar is there without a second scroll.
  useEffect(() => {
    if (!open) return;
    const frame = requestAnimationFrame(() => {
      const top = anchor.current?.getBoundingClientRect().bottom ?? 0;
      const hidden = top + CALENDAR_HEIGHT - window.innerHeight;
      const room = (anchor.current?.getBoundingClientRect().top ?? 0) - 16;
      if (hidden > 0 && room > 0) window.scrollBy({ top: Math.min(hidden, room), behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    });
    return () => cancelAnimationFrame(frame);
  }, [open]);
  return (
    <Popover.Root open={open} onOpenChange={(next) => { if (!next) onClose(); }}>
      <Popover.Anchor asChild><div ref={anchor}>{boxes}</div></Popover.Anchor>
      <Popover.Portal>
        <Popover.Content id={panelId} aria-label={label} align="start" sideOffset={8} collisionPadding={8} className={PANEL} onOpenAutoFocus={(event) => event.preventDefault()} onCloseAutoFocus={(event) => event.preventDefault()} onInteractOutside={ownBox}>
          {children}
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}

/** Leaving and coming back, chosen on one calendar. Trips the planner cannot make are greyed out rather than refused later. */
export function DateRangeFields({ startId, endId, start, end, minNights, maxNights, onChange, startError, endError, disabled, className }: {
  startId: string;
  endId: string;
  start: string;
  end: string;
  minNights: number;
  maxNights: number;
  onChange: (range: { start?: string; end?: string }) => void;
  startError?: string;
  endError?: string;
  disabled?: boolean;
  className?: string;
}) {
  const panelId = useId();
  const [side, setSide] = useState<"start" | "end" | null>(null);
  const [byKeyboard, setByKeyboard] = useState(false);
  const [unreadable, setUnreadable] = useState({ start: false, end: false });
  const now = today();
  const nights = nightsBetween(start, end);
  const goodNights = nights !== null && nights > 0;
  const allowed = `${minNights} to ${maxNights} nights`;
  const open = (next: "start" | "end", keyboard = false) => { setByKeyboard(keyboard); setSide(next === "end" && !start ? "start" : next); };
  const finish = (focus: string) => { setSide(null); document.getElementById(focus)?.focus(); };

  const pick = (day: string) => {
    setUnreadable({ start: false, end: false });
    if (side === "end" && start && day > start) {
      onChange({ end: day });
      finish(endId);
      return;
    }
    // A new first day keeps the old last day only if the trip still has a length we can plan.
    const length = nightsBetween(day, end);
    onChange(length !== null && length >= minNights && length <= maxNights ? { start: day } : { start: day, end: "" });
    setSide("end");
  };
  const startNote = startError ?? (unreadable.start ? UNREADABLE : undefined);
  const endNote = endError ?? (unreadable.end ? UNREADABLE : undefined);

  return (
    <Shell
      open={side !== null}
      onClose={() => setSide(null)}
      panelId={panelId}
      label="Choose your dates"
      boxes={
        <div className={cn("grid gap-3 sm:grid-cols-2", className)}>
          <FieldCell id={startId} label="Leave on" icon={<CalendarIcon />} error={startNote}>
            <DayInput id={startId} value={start} onChange={(day) => onChange({ start: day })} onUnreadable={(bad) => setUnreadable((now) => ({ ...now, start: bad }))} open={side === "start"} onOpen={() => open("start")} onEnter={() => open("start", true)} controls={panelId} invalid={Boolean(startNote)} describedBy={startNote ? `${startId}-note` : undefined} disabled={disabled} />
          </FieldCell>
          <FieldCell id={endId} label="Come back on" hint={goodNights ? `${nights} nights` : undefined} icon={<CalendarIcon />} error={endNote}>
            <DayInput id={endId} value={end} onChange={(day) => onChange({ end: day })} onUnreadable={(bad) => setUnreadable((now) => ({ ...now, end: bad }))} open={side === "end"} onOpen={() => open("end")} onEnter={() => open("end", true)} controls={panelId} invalid={Boolean(endNote)} describedBy={endNote ? `${endId}-note` : undefined} placeholder={allowed} disabled={disabled} />
          </FieldCell>
        </div>
      }
    >
      <Calendar
        key={`${side}-${byKeyboard}`}
        start={start}
        end={end}
        from={now}
        reaching={side === "end"}
        takeFocus={byKeyboard}
        isOff={(day) => side === "end" && Boolean(start) && day > start && (day < addDays(start, minNights) || day > addDays(start, maxNights))}
        onPick={pick}
      />
      <div className="sticky bottom-0 -mx-4 mt-3 flex flex-wrap items-center gap-x-5 gap-y-3 border-t border-border bg-surface px-4 py-3.5 sm:-mx-6 sm:px-6">
        <p role="status" className="mr-auto text-[15px] text-text">
          {!start ? "Pick the day you leave" : !end ? <>Leaving {formatDay(start)}. Now pick the day you come back.</> : <><span className="font-semibold tabular-nums">{formatDay(start)} to {formatDay(end)}</span>{goodNights ? `, ${nights} nights` : ""}</>}
        </p>
        {start ? (
          <div role="group" aria-label="Or choose a length" className="flex flex-wrap gap-1.5">
            {LENGTHS.filter((length) => length >= minNights && length <= maxNights).map((length) => (
              <button key={length} type="button" aria-pressed={nights === length} onClick={() => { onChange({ end: addDays(start, length) }); finish(endId); }} className="min-h-11 cursor-pointer rounded-full border border-text-faint px-4 text-[14px] font-semibold text-text transition-colors hover:border-primary hover:bg-accent-2 aria-pressed:border-primary aria-pressed:bg-primary aria-pressed:text-text-on-primary">{length} nights</button>
            ))}
          </div>
        ) : null}
      </div>
    </Shell>
  );
}

/** One day on its own. */
export function DateField({ id, label, value, onChange, min, max, error, note, disabled, className }: {
  id: string;
  label: string;
  value: string;
  onChange: (day: string) => void;
  min?: string;
  max?: string;
  error?: string;
  note?: ReactNode;
  disabled?: boolean;
  className?: string;
}) {
  const panelId = useId();
  const [open, setOpen] = useState<"pointer" | "keyboard" | null>(null);
  const [unreadable, setUnreadable] = useState(false);
  const wrong = error ?? (unreadable ? UNREADABLE : undefined);
  return (
    <Shell
      open={open !== null}
      onClose={() => setOpen(null)}
      panelId={panelId}
      label={`Choose a day: ${label}`}
      boxes={
        <FieldCell id={id} label={label} icon={<CalendarIcon />} error={wrong} note={note} className={className}>
          <DayInput id={id} value={value} onChange={onChange} onUnreadable={setUnreadable} open={open !== null} onOpen={() => setOpen("pointer")} onEnter={() => setOpen("keyboard")} controls={panelId} invalid={Boolean(wrong)} describedBy={wrong || note ? `${id}-note` : undefined} disabled={disabled} />
        </FieldCell>
      }
    >
      <Calendar key={open} className="pb-4 sm:pb-6" start={value} from={min ?? today()} takeFocus={open === "keyboard"} isOff={(day) => Boolean(max && day > max)} onPick={(day) => { setUnreadable(false); onChange(day); setOpen(null); document.getElementById(id)?.focus(); }} />
    </Shell>
  );
}
