/** The one way money is written: Indian grouping, and paise only when there are some. */
export function formatMoney(minor: number, currency = "INR"): string {
  const digits = minor % 100 === 0 ? 0 : 2;
  return new Intl.NumberFormat("en-IN", {
    style: "currency", currency, minimumFractionDigits: digits, maximumFractionDigits: digits,
  }).format(minor / 100);
}
