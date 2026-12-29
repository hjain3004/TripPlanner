import { describe, expect, it } from "vitest";
import { groupCards } from "@/lib/plan/card-groups";
import { cardLabel } from "@/lib/plan/card-names";

const card = (card_id: string, issuer: string, display_name: string) => ({ card_id, issuer, display_name, is_eligible: true });
const CARDS = [
  card("sc-ultimate", "Standard Chartered India", "Ultimate"),
  card("idfc-wow", "IDFC FIRST Bank", "WOW"),
  card("idfc-classic", "IDFC FIRST Bank", "Classic"),
];

describe("choosing cards from a long list", () => {
  it("groups the cards by bank, in name order", () => {
    expect(groupCards(CARDS).map((group) => [group.bank, group.cards.map((one) => one.display_name)])).toEqual([
      ["IDFC FIRST Bank", ["Classic", "WOW"]],
      ["Standard Chartered India", ["Ultimate"]],
    ]);
  });

  it("finds a card by its bank and name together, and says nothing matched otherwise", () => {
    expect(groupCards(CARDS, " idfc cla").flatMap((group) => group.cards.map((one) => one.card_id))).toEqual(["idfc-classic"]);
    expect(groupCards(CARDS, "platinum")).toEqual([]);
  });
});

describe("card names in a plan", () => {
  it.each([
    ["sc-ultimate", "Standard Chartered Ultimate"],
    ["idfc-lic-classic", "IDFC LIC Classic"],
    ["rbl-irctc", "RBL IRCTC"],
    ["kotak-nri-royale-signature", "Kotak NRI Royale Signature"],
    ["axis-flipkart-axisbank", "Flipkart Axis Bank"],
    ["hdfc-infinia", "HDFC Infinia"],
  ])("writes %s as %s", (id, name) => expect(cardLabel(id)).toBe(name));
});
