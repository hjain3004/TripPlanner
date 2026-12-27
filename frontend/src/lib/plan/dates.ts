/** Trip dates arrive as plain calendar days, so they are read and shown in UTC. */
const DAY_MS = 86_400_000;

function parse(day: string | null | undefined): Date | null {
  if (!day || !/^\d{4}-\d{2}-\d{2}/.test(day)) return null;
  const date = new Date(`${day.slice(0, 10)}T00:00:00Z`);
  return Number.isNaN(date.getTime()) ? null : date;
}

/** "Wed 10 Feb", or "Wed 10 Feb 2027" with the year. Unreadable input is returned as it came. */
export function formatDay(day: string | null | undefined, withYear = false): string {
  const date = parse(day);
  if (!date) return day ?? "";
  const part = (options: Intl.DateTimeFormatOptions) =>
    new Intl.DateTimeFormat("en-GB", { ...options, timeZone: "UTC" }).format(date);
  const text = `${part({ weekday: "short" })} ${part({ day: "numeric" })} ${part({ month: "short" })}`;
  return withYear ? `${text} ${part({ year: "numeric" })}` : text;
}

export function nightsBetween(start: string, end: string): number | null {
  const from = parse(start);
  const to = parse(end);
  return from && to ? Math.round((to.getTime() - from.getTime()) / DAY_MS) : null;
}

export function addDays(day: string, days: number): string {
  const date = parse(day);
  return date ? new Date(date.getTime() + days * DAY_MS).toISOString().slice(0, 10) : "";
}

/** The visitor's own calendar day. */
export function today(): string {
  const now = new Date();
  return new Date(now.getTime() - now.getTimezoneOffset() * 60_000).toISOString().slice(0, 10);
}

/** An airport's own clock as the airline gave it: "Wed 10 Feb, 09:00". Never shifted to another time zone. */
export function formatAirportTime(local: string): string {
  return `${formatDay(local)}, ${local.slice(11, 16)}`;
}

/** A moment on the reader's own clock, to the minute: "27 Dec 2026, 00:21". */
export function formatMoment(instant: string): string {
  const date = new Date(instant);
  if (Number.isNaN(date.getTime())) return instant;
  return new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }).format(date);
}
