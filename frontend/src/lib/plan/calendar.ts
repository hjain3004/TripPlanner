import { formatDay } from "@/lib/plan/dates";

/** Calendar days as plain "2027-08-01" text, read in UTC, so no time zone can move one. */
const MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"];

const iso = (year: number, month: number, day: number): string | null => {
  const date = new Date(Date.UTC(year, month - 1, day));
  const real = date.getUTCFullYear() === year && date.getUTCMonth() === month - 1 && date.getUTCDate() === day;
  return real ? date.toISOString().slice(0, 10) : null;
};

/**
 * The day someone typed: "2027-08-01", "1/8/2027" (day first), "1 Aug 2027", "Aug 1" or "Sun 1 Aug".
 * Without a year it is the next such day from `from`. Anything else is null, never a guess.
 */
export function readDay(text: string, from: string): string | null {
  const typed = text.trim().toLowerCase().replaceAll(",", " ").replace(/\s+/g, " ");
  const plain = /^(\d{4})-(\d{1,2})-(\d{1,2})$/.exec(typed);
  if (plain) return iso(Number(plain[1]), Number(plain[2]), Number(plain[3]));
  const numbers = /^(\d{1,2})[/. -](\d{1,2})[/. -](\d{4})$/.exec(typed);
  if (numbers) return iso(Number(numbers[3]), Number(numbers[2]), Number(numbers[1]));
  const words = typed.replace(/^(mon|tue|wed|thu|fri|sat|sun)[a-z]*\.? /, "");
  const dayFirst = /^(\d{1,2})(?:st|nd|rd|th)? ([a-z]{3,9})\.?(?: (\d{4}))?$/.exec(words);
  const monthFirst = /^([a-z]{3,9})\.? (\d{1,2})(?:st|nd|rd|th)?(?: (\d{4}))?$/.exec(words);
  const [day, name, year] = dayFirst ? [dayFirst[1], dayFirst[2], dayFirst[3]] : monthFirst ? [monthFirst[2], monthFirst[1], monthFirst[3]] : [];
  if (!day || !name) return null;
  const month = MONTHS.indexOf(name.slice(0, 3)) + 1;
  if (month === 0) return null;
  if (year) return iso(Number(year), month, Number(day));
  const thisYear = Number(from.slice(0, 4));
  const soon = iso(thisYear, month, Number(day));
  return soon && soon >= from ? soon : iso(thisYear + 1, month, Number(day));
}

export const monthOf = (day: string): string => day.slice(0, 7);

export function addMonths(month: string, count: number): string {
  const date = new Date(`${month}-01T00:00:00Z`);
  date.setUTCMonth(date.getUTCMonth() + count);
  return date.toISOString().slice(0, 7);
}

export function monthName(month: string): string {
  return new Intl.DateTimeFormat("en-GB", { month: "long", year: "numeric", timeZone: "UTC" }).format(new Date(`${month}-01T00:00:00Z`));
}

/** The month as weeks that begin on Monday. Days of the months around it are left empty. */
export function weeksOf(month: string): (string | null)[][] {
  const first = new Date(`${month}-01T00:00:00Z`);
  const lead = (first.getUTCDay() + 6) % 7;
  const length = new Date(Date.UTC(first.getUTCFullYear(), first.getUTCMonth() + 1, 0)).getUTCDate();
  const cells: (string | null)[] = [
    ...Array.from({ length: lead }, () => null),
    ...Array.from({ length }, (_, index) => `${month}-${String(index + 1).padStart(2, "0")}`),
  ];
  while (cells.length % 7 !== 0) cells.push(null);
  return Array.from({ length: cells.length / 7 }, (_, week) => cells.slice(week * 7, week * 7 + 7));
}

/** The same day in another month, or that month's last day when it is shorter. */
export function sameDayIn(month: string, day: string): string {
  const last = weeksOf(month).flat().filter((cell): cell is string => cell !== null).at(-1) ?? `${month}-01`;
  const wanted = `${month}-${day.slice(8)}`;
  return wanted > last ? last : wanted;
}

export const longDay = (day: string): string => formatDay(day, true);
