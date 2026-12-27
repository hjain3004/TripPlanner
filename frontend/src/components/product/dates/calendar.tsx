"use client";

import { useEffect, useRef, useState } from "react";
import { ChevronLeftIcon, ChevronRightIcon } from "lucide-react";
import { addMonths, longDay, monthName, monthOf, sameDayIn, weeksOf } from "@/lib/plan/calendar";
import { addDays } from "@/lib/plan/dates";
import { cn } from "@/lib/utils";

const WEEKDAYS = [["Mo", "Monday"], ["Tu", "Tuesday"], ["We", "Wednesday"], ["Th", "Thursday"], ["Fr", "Friday"], ["Sa", "Saturday"], ["Su", "Sunday"]] as const;
const TURN = "grid size-11 cursor-pointer place-items-center rounded-full text-text transition-colors hover:bg-accent-2 disabled:cursor-not-allowed disabled:opacity-30";

export interface CalendarProps {
  start: string;
  end?: string;
  /** The first day that can be chosen. */
  from: string;
  /** Where to open when nothing is chosen yet. */
  openAt?: string;
  isOff?: (day: string) => boolean;
  onPick: (day: string) => void;
  /** Shades the days up to the one pointed at, while the second day is still open. */
  reaching?: boolean;
  /** Puts the keyboard on a day as soon as the calendar opens. */
  takeFocus?: boolean;
  className?: string;
}

/** Two months side by side, one on a phone. Arrow keys move by day and week, Page Up and Page Down by month. */
export function Calendar({ start, end = "", from, openAt, isOff = () => false, onPick, reaching = false, takeFocus = false, className }: CalendarProps) {
  const first = start || openAt || from;
  const [month, setMonth] = useState(monthOf(first));
  const [active, setActive] = useState(first < from ? from : first);
  const [pointed, setPointed] = useState<string | null>(null);
  const grid = useRef<HTMLDivElement>(null);
  const wantsFocus = useRef(takeFocus);

  useEffect(() => {
    if (!wantsFocus.current) return;
    wantsFocus.current = false;
    grid.current?.querySelector<HTMLButtonElement>(`[data-day="${active}"]`)?.focus();
  }, [active, month]);

  const goTo = (day: string) => {
    const next = day < from ? from : day;
    const wide = window.matchMedia("(min-width: 40rem)").matches;
    const visible = wide ? [month, addMonths(month, 1)] : [month];
    if (!visible.includes(monthOf(next))) setMonth(monthOf(next) < month || !wide ? monthOf(next) : addMonths(monthOf(next), -1));
    wantsFocus.current = true;
    setActive(next);
    setPointed(next);
  };
  const onKeyDown = (event: React.KeyboardEvent) => {
    const weekday = (new Date(`${active}T00:00:00Z`).getUTCDay() + 6) % 7;
    const next = {
      ArrowLeft: () => addDays(active, -1), ArrowRight: () => addDays(active, 1), ArrowUp: () => addDays(active, -7), ArrowDown: () => addDays(active, 7),
      Home: () => addDays(active, -weekday), End: () => addDays(active, 6 - weekday),
      PageUp: () => sameDayIn(addMonths(monthOf(active), -1), active), PageDown: () => sameDayIn(addMonths(monthOf(active), 1), active),
    }[event.key];
    if (!next) return;
    event.preventDefault();
    goTo(next());
  };

  const last = end || (reaching && start && pointed && pointed > start && !isOff(pointed) ? pointed : "");
  const months = [month, addMonths(month, 1)];
  // Exactly one day answers to Tab: the active one if it is on screen, otherwise the first one that is.
  const tabbable = months.includes(monthOf(active)) ? active : months[0] === monthOf(from) ? from : `${months[0]}-01`;

  return (
    <div ref={grid} className={cn("relative mx-auto w-fit", className)} onKeyDown={onKeyDown} onPointerLeave={() => setPointed(null)}>
      <div className="absolute inset-x-0 top-0 z-10 flex justify-between">
        <button type="button" className={TURN} aria-label="Earlier month" disabled={month <= monthOf(from)} onClick={() => setMonth(addMonths(month, -1))}><ChevronLeftIcon aria-hidden="true" className="size-5" /></button>
        <button type="button" className={TURN} aria-label="Later month" onClick={() => setMonth(addMonths(month, 1))}><ChevronRightIcon aria-hidden="true" className="size-5" /></button>
      </div>
      <div className="flex items-start justify-center gap-9">
        {months.map((shown, index) => (
          <table key={shown} role="grid" aria-label={monthName(shown)} className={cn("border-collapse", index === 1 && "max-sm:hidden")}>
            <caption aria-hidden="true" className="pb-3 pt-2.5 text-[17px] font-semibold leading-6 tracking-[-0.015em] text-text">{monthName(shown)}</caption>
            <thead><tr>{WEEKDAYS.map(([short, long]) => <th key={long} scope="col" abbr={long} className="h-9 w-11 text-[13px] font-medium text-text-muted">{short}</th>)}</tr></thead>
            <tbody>
              {weeksOf(shown).map((week, row) => (
                <tr key={row}>
                  {week.map((day, column) => {
                    if (!day) return <td key={column} />;
                    const off = day < from || isOff(day);
                    const isStart = day === start;
                    const isEnd = day === last;
                    const between = Boolean(start && last && day > start && day < last);
                    return (
                      <td
                        key={column}
                        role="gridcell"
                        aria-selected={isStart || day === end || (between && Boolean(end))}
                        className={cn(
                          "p-0 py-px",
                          between && "bg-accent-1 first:rounded-l-full last:rounded-r-full",
                          isStart && last && "bg-linear-to-r from-transparent from-50% to-accent-1 to-50% last:bg-none",
                          isEnd && start && "bg-linear-to-l from-transparent from-50% to-accent-1 to-50% first:bg-none",
                        )}
                      >
                        <button
                          type="button"
                          data-day={day}
                          tabIndex={day === tabbable ? 0 : -1}
                          aria-disabled={off || undefined}
                          aria-label={`${longDay(day)}${isStart ? ", first day" : day === end ? ", last day" : ""}${off ? ", not available" : ""}`}
                          onClick={() => { if (!off) { setActive(day); onPick(day); } }}
                          onPointerEnter={() => setPointed(day)}
                          className={cn(
                            "grid size-11 place-items-center mx-auto rounded-full text-[16px] [@media(height<62rem)]:size-10 tabular-nums transition-colors",
                            off ? "cursor-not-allowed text-text-faint line-through decoration-1" : "cursor-pointer font-medium text-text hover:bg-primary hover:text-text-on-primary",
                            (isStart || (isEnd && end)) && "bg-primary font-semibold text-text-on-primary no-underline",
                            isEnd && !end && "bg-primary/85 text-text-on-primary",
                          )}
                        >
                          {Number(day.slice(8))}
                        </button>
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        ))}
      </div>
    </div>
  );
}
