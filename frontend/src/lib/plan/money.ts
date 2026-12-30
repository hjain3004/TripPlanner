import type { FinalReport } from "@/lib/api";

/** The money a plan is counted in: that of the country the traveler starts from. */
export const planCurrency = (report: Pick<FinalReport, "costed_trip">): string => report.costed_trip?.home_currency ?? "INR";

/** Rupees are grouped in lakhs (12,34,567); other money is grouped in thousands. */
export const localeOf = (currency: string) => (currency === "INR" ? "en-IN" : "en-AE");

/** A headline amount: paise dropped, never rounded up, exactly as the plan's own sentences write it. */
export function wholeMoney(minor: number, currency: string): string {
  return formatMoney(Math.trunc(minor / 100) * 100, currency);
}

/** The one way money is written: cents only when there are some, and lakhs grouping only for rupees. */
export function formatMoney(minor: number, currency: string): string {
  const digits = minor % 100 === 0 ? 0 : 2;
  return new Intl.NumberFormat(localeOf(currency), {
    style: "currency", currency, minimumFractionDigits: digits, maximumFractionDigits: digits,
  }).format(minor / 100);
}
