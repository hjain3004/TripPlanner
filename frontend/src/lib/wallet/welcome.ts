import { rupeesToMinor } from "@/lib/advisor/form";
import type { WelcomeWindowReport } from "@/lib/api";
import type { ApiFailure } from "@/lib/api/failure";
import { formatDay } from "@/lib/plan/dates";

/**
 * What someone typed as already spent, in minor units. Blank means they did not say, which is
 * not the same as zero, so the two stay apart. `undefined` means it could not be read.
 */
export function spentToMinor(text: string): number | null | undefined {
  const typed = text.replace(/[₹,\s]/g, "");
  if (typed === "") return null;
  if (/^0{1,9}(?:\.0{1,2})?$/.test(typed)) return 0;
  return rupeesToMinor(typed) ?? undefined;
}

const has = (report: WelcomeWindowReport, code: string) => report.limitations.some((item) => item.code === code);

/** True when the answer rests on real terms and a known last day. */
export function hasWindow(report: WelcomeWindowReport): boolean {
  return report.offer !== null && report.window_closes_on !== null;
}

/** The answer in one line. Amounts are left to the figures below it. */
export function welcomeHeadline(report: WelcomeWindowReport): string {
  const lastDay = formatDay(report.window_closes_on, true);
  switch (report.status) {
    case "met": return "By your own figure, you have spent enough";
    case "expired": return `The time for this offer ended on ${lastDay}`;
    case "closing_soon": return `Not long left: the last day is ${lastDay}`;
    case "active": return `You have until ${lastDay}`;
    default: break;
  }
  if (has(report, "NO_APPROVED_OFFER")) return "We don’t have checked welcome-offer terms for this card yet";
  if (has(report, "AMBIGUOUS_OFFER")) return "We can’t tell which offer you were given";
  if (has(report, "OFFER_NOT_IN_FORCE_AT_OPEN_DATE")) return "The offer we know about didn’t cover the day you opened this card";
  if (has(report, "OFFER_TERMS_INCOMPLETE")) return "The offer terms we have are incomplete";
  if (has(report, "OPENED_ON_UNKNOWN")) return "Add the day you opened this card to see your last day";
  if (has(report, "OPENED_ON_IN_FUTURE")) return "The opening date saved for this card hasn’t happened yet";
  return "We can’t work this out yet";
}

/** Things to keep in mind, for the limits that change what the figures mean. */
export function welcomeNotes(report: WelcomeWindowReport): string[] {
  const notes: string[] = [];
  if (has(report, "DUPLICATE_CARD_ENTRIES")) notes.push("You have saved this card more than once, so we can’t tell which one this trip’s spending goes on. Remove the extra one if it is a mistake.");
  if (has(report, "CARD_NOT_IN_PLANNED_WALLET")) notes.push("This trip was planned without this card, so none of its spending goes on it.");
  if (has(report, "CURRENCY_MISMATCH")) notes.push("This trip and the offer use different currencies, so we don’t compare them.");
  if (report.offer && has(report, "PRIOR_SPEND_UNKNOWN")) notes.push("Type what you have already spent on this card to see how much is left.");
  if (has(report, "POINTS_PROGRAM_NOT_ESTABLISHED")) notes.push("We don’t put a money value on these points.");
  if (hasWindow(report) && has(report, "OPENED_ON_IN_FUTURE")) notes.push("Check the opening date saved for this card.");
  return notes;
}

/** Trip spending can only be put against this card when the server could tell it apart. */
export function tripSpendIsKnown(report: WelcomeWindowReport): boolean {
  return !has(report, "DUPLICATE_CARD_ENTRIES") && !has(report, "CURRENCY_MISMATCH");
}

const TIMING: Record<WelcomeWindowReport["lines"][number]["assessment"], string> = {
  could_count_if_paid_by_close: "Could count if you pay in time",
  outside_window: "Outside the offer’s dates",
  straddles_window_unknown: "Partly outside the offer’s dates",
  window_unknown: "Can’t tell yet",
  currency_mismatch: "Different currency",
  ambiguous_card_entry: "Can’t tell which card",
};
export const timingWords = (assessment: keyof typeof TIMING) => TIMING[assessment];

export type WelcomeProblem = { text: string; way: "sign-in" | "reload-wallet" | "reload-trips" | "open-trip" | "retry" };

/** What went wrong and the one way out of it. */
export function welcomeProblem({ status, code, message }: ApiFailure): WelcomeProblem {
  if (status === 401 || status === 403) return { text: "Your sign-in has expired. Sign in again to carry on.", way: "sign-in" };
  if (code === "WALLET_ENTRY_NOT_FOUND" || code === "wallet_entry_not_found") return { text: "This card isn’t in your wallet any more. It may have been removed in another tab.", way: "reload-wallet" };
  if (code === "wallet_version_conflict") return { text: "This card was changed in another tab. Load the latest, then try again.", way: "reload-wallet" };
  if (code === "TRIP_NOT_FOUND" || code === "REVISION_NOT_FOUND") return { text: "That trip isn’t saved in your account any more. It may have been deleted in another tab.", way: "reload-trips" };
  if (code === "REVISION_NOT_READABLE") return { text: "We can’t read the prices in this saved trip. Pick another trip, or open this one to update it.", way: "open-trip" };
  if (code === "network") return { text: message, way: "retry" };
  return { text: "We couldn’t check this just now. Nothing was changed.", way: "retry" };
}

/** Only a plain, secure web address may become a link: no sign-in part, no odd characters. */
export function webLink(url: string | null | undefined): string | null {
  if (!url || !/^[!-[\]-~]+$/.test(url) || !/^https:\/\/[^/?#@]+(?:[/?#]|$)/.test(url)) return null;
  return URL.canParse(url) ? url : null;
}
