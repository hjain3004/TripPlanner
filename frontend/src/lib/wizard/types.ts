export interface WizardData {
  /** Place codes, or "" while nothing is chosen. */
  origin: string;
  destination: string;
  startDate: string;
  endDate: string;
  /** null while the box is empty. */
  travelers: number | null;
  cardIds: string[];
  pointsBalances: Record<string, number>;
  budgetStyle: "budget" | "balanced" | "luxury";
  pace: "relaxed" | "moderate" | "packed";
  interests: string[];
  stay: "hotel" | "rental";
  /** The seat chosen on the way here; "" when none was. */
  cabin: "" | "economy" | "premium" | "business";
  /** Hotel rooms and places chosen on the way here, by their names in `ROOMS`. */
  rooms: string[];
}

export const EMPTY_WIZARD: WizardData = {
  origin: "",
  destination: "",
  startDate: "",
  endDate: "",
  travelers: 1,
  cardIds: [],
  pointsBalances: {},
  budgetStyle: "balanced",
  pace: "moderate",
  interests: [],
  stay: "hotel",
  cabin: "",
  rooms: [],
};
