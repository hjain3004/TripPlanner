/** Reads what a visitor typed into a number box: "18,000", "₹18,000" and "18000" are the same. */
export function wholeNumber(text: string): number | null {
  const value = Number(text.replace(/[₹,\s]/g, ""));
  return Number.isInteger(value) && value > 0 && value <= 999_999_999 ? value : null;
}

/** Rupees as typed, in paise, which is how the API wants every amount. */
export function rupeesToMinor(text: string): number | null {
  const match = /^(\d{1,9})(?:\.(\d{1,2}))?$/.exec(text.replace(/[₹,\s]/g, ""));
  if (!match?.[1]) return null;
  const minor = Number(match[1] + (match[2] ?? "").padEnd(2, "0"));
  return minor > 0 ? minor : null;
}
