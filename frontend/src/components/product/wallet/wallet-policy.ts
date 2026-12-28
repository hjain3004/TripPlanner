/**
 * Pure display and request-shaping logic for the wallet surface (A3).
 *
 * Extracted from `wallet-panel.tsx` so it is unit-testable without a DOM, which
 * is this project's existing pattern (see `profile-policy.ts`). Nothing here
 * computes a reward, a fee, or a points valuation — balances are rendered as the
 * server stored them.
 */

export type ApiFailure = { code: string; message: string };

export const WALLET_CONFLICT_CODES = [
  "wallet_version_conflict",
  "wallet_event_conflict",
] as const;

/** Pull the server's typed `{code, message}` out of a FastAPI error envelope. */
export function failureOf(error: unknown): ApiFailure {
  const detail = (error as { detail?: unknown } | undefined)?.detail;
  if (detail !== null && typeof detail === "object" && "code" in detail) {
    const typed = detail as { code?: unknown; message?: unknown };
    return {
      code: typeof typed.code === "string" ? typed.code : "unknown",
      message:
        typeof typed.message === "string"
          ? typed.message
          : "That request could not be completed.",
    };
  }
  return {
    code: "unknown",
    message: "That request could not be completed. Please try again.",
  };
}

export function isConflict(failure: ApiFailure | null): boolean {
  if (failure === null) return false;
  return (WALLET_CONFLICT_CODES as readonly string[]).includes(failure.code);
}

/**
 * Render a stored balance map as text.
 *
 * Values are printed, never summed or converted — the optimizer owns every
 * points calculation.
 */
export function balanceSummary(
  balances: Record<string, number>,
  nameOf: (currency: string) => string = (currency) => currency,
): string {
  const parts = Object.keys(balances)
    .sort()
    .map((currency) => `${(balances[currency] ?? 0).toLocaleString("en-IN")} ${nameOf(currency)}`);
  return parts.length > 0 ? parts.join(" · ") : "No balance recorded";
}

/** Build a `points_balances` map from the chosen program and the typed amount. */
export function balancesFromInput(
  currency: string,
  amount: string,
): Record<string, number> {
  const key = currency.trim();
  if (key === "") return {};
  const parsed = Number.parseInt(amount, 10);
  if (!Number.isFinite(parsed)) return {};
  return { [key]: parsed };
}

/** Replace the balance shown by the compact editor without dropping others. */
export function editedBalances(
  original: Record<string, number>,
  originalCurrency: string,
  currency: string,
  amount: string,
): Record<string, number> {
  const next = { ...original };
  if (originalCurrency !== "") delete next[originalCurrency];
  const replacement = balancesFromInput(currency, amount);
  return { ...next, ...replacement };
}

/** The points only this card holds here, which planning would lose with it. */
export function pointsOnlyOn<T extends { id: string; points_balances: Record<string, number> }>(entry: T, entries: readonly T[]): string[] {
  const holds = (card: T, currency: string) => (card.points_balances[currency] ?? 0) > 0;
  return Object.keys(entry.points_balances)
    .filter((currency) => holds(entry, currency) && !entries.some((other) => other.id !== entry.id && holds(other, currency)))
    .sort();
}

/** The day of the month a bill closes. Null when left out, undefined when it is no day at all. */
export function statementDayFrom(value: string): number | null | undefined {
  if (value === "") return null;
  const day = Number.parseInt(value, 10);
  return day >= 1 && day <= 31 ? day : undefined;
}

/** Each user mutation gets one retry-stable identity for the request attempt. */
export function newClientEventId(): string {
  return crypto.randomUUID();
}

/** Normalise the optional last4 input: blank means "not provided", not "". */
export function last4FromInput(value: string): string | null {
  const trimmed = value.trim();
  return trimmed === "" ? null : trimmed;
}

/** A nickname always has a value; blank falls back rather than failing. */
export function nicknameOr(value: string, fallback: string): string {
  const trimmed = value.trim();
  return trimmed === "" ? fallback : trimmed;
}

/** Keep only the digits someone typed, so "40,000" and "40 000" both count. */
export function digitsOf(value: string, most: number): string {
  return Array.from(value).filter((letter) => letter >= "0" && letter <= "9").slice(0, most).join("");
}

/** A typed amount with its commas back in, the way it will be shown once saved. */
export function shownAmount(amount: string): string {
  return amount === "" ? "" : Number.parseInt(amount, 10).toLocaleString("en-IN");
}
