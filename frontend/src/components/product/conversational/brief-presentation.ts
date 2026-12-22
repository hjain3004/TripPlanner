import type { PlanOptionsOut, SessionOut } from "@/lib/api";
import { formatDay } from "@/lib/plan/dates";
import { formatMoney } from "@/lib/plan/money";
import { placeName } from "@/lib/plan/places";
import type { TripBriefPresentation } from "./conversational-types";

const SECTIONS: ReadonlyArray<readonly [string, string]> = [
  ["trip_essentials", "Your trip"],
  ["purpose_and_party", "Who is going"],
  ["budget_and_objective", "Budget"],
  ["flight_preferences", "Flights"],
  ["stay_preferences", "Where you stay"],
  ["daily_rhythm", "Your days"],
  ["experiences_and_food", "Things to do and eat"],
  ["hard_constraints", "Must-haves"],
];

const LABELS: Record<string, string> = {
  origin: "Leaving from",
  destination: "Going to",
  start_date: "Leave on",
  end_date: "Come back on",
  date_flexibility_days: "Days you could shift",
  budget_minor: "Budget",
  objective: "What matters most",
  points_priority: "Using points",
  has_constraints: "Anything to plan around",
  max_stops: "Most stops",
  children_ages: "Children’s ages",
  location_price_tradeoff: "Location or price",
  downtime_minutes: "Free time each day (minutes)",
  transit_tolerance_minutes: "Longest journey (minutes)",
  iconic_local_balance: "Famous or local",
};

const words = (value: string) => {
  const text = value.replaceAll("_", " ").trim();
  return text.charAt(0).toUpperCase() + text.slice(1);
};

function shown(field: string, value: unknown, section: Record<string, unknown>, options: PlanOptionsOut | undefined): string | null {
  if (value === null || value === undefined || value === "" || field === "currency") return null;
  if (Array.isArray(value)) return value.length > 0 ? value.map((item) => words(String(item))).join(", ") : null;
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "number") return field.endsWith("_minor") ? formatMoney(value, typeof section.currency === "string" ? section.currency : "INR") : String(value);
  if (typeof value !== "string") return null;
  if (field === "origin" || field === "destination") return placeName([...(options?.origins ?? []), ...(options?.destinations ?? [])], value);
  if (field.endsWith("_date")) return formatDay(value, true);
  return words(value);
}

/** The confirmed answers in the traveler's own terms: names, days and money, never field names. */
export function presentBrief(session: SessionOut, options: PlanOptionsOut | undefined): TripBriefPresentation {
  if (!session.brief) return { sections: [], unresolvedRequirements: ["Answer the remaining questions first."] };
  const brief = session.brief as unknown as Record<string, unknown>;
  const fromProfile = new Set(session.brief.applied_profile_sections ?? []);
  const sections = SECTIONS.flatMap(([id, title]) => {
    const value = brief[id];
    if (!value || typeof value !== "object" || Array.isArray(value)) return [];
    const fields = value as Record<string, unknown>;
    const source = session.answers[id as keyof typeof session.answers]?.delegated ? "delegated" as const
      : fromProfile.has(id.replace("_preferences", "") as never) ? "profile" as const : "trip" as const;
    const items = Object.entries(fields).flatMap(([field, item]) => {
      const text = shown(field, item, fields, options);
      return text === null ? [] : [{ id: `${id}-${field}`, label: LABELS[field] ?? words(field), value: text, source }];
    });
    return [{ id, title, items: items.length > 0 ? items : [{ id: `${id}-none`, label: "Your answer", value: "Nothing specific", source }] }];
  });
  return {
    title: "Check your trip",
    subtitle: "Change anything that looks wrong. We start planning when you say so.",
    sections,
    assumptions: session.brief.assumptions ?? [],
    pendingProfileChanges: session.pending_profile_updates.map((proposal) => ({
      id: proposal.proposal_id,
      label: `${words(proposal.section)} preference`,
      value: "From your answers for this trip",
      reason: "Save it only if you want it filled in next time.",
    })),
  };
}
