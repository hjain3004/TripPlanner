import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { AssumptionsFooter } from "@/components/product/assumptions-footer";
import { PriceWarnings } from "@/components/product/plan/price-warnings";

const room = "This sample hotel price covers one room only. Room capacity is unverified; your group may need more rooms and the total may be higher.";
const infant = "Infant fares and hotel capacity are not confirmed; verify them with the airline and hotel because the estimate may change.";

describe("price warnings a group must see", () => {
  it("shows the room and infant warnings in the open, once each", () => {
    const html = renderToStaticMarkup(createElement(PriceWarnings, { assumptions: ["Meals use a daily average.", room, infant, room] }));
    expect(html.split(room)).toHaveLength(2);
    expect(html).toContain(infant);
    expect(html).not.toContain("daily average");
  });
  it("says in the open that a business trip is priced with an economy flight", () => {
    const cabin = "The flight is priced in economy, because our sample prices have no business fare for this route. A business seat usually costs more.";
    expect(renderToStaticMarkup(createElement(PriceWarnings, { assumptions: [cabin] }))).toContain(cabin);
  });
  it("says in the open that the total leaves out the flights or the hotel", () => {
    for (const note of [
      "No live flight price was found from Delhi to Timbuktu, so flights are not in the budget.",
      "Today's limit on live price searches is reached, so we did not look for a flight price and flights are not in the budget. Try again tomorrow.",
      "No live comfort hotel price was found for SIN, so a hotel is not in the budget.",
      "We have no real daily costs for SIN yet, so food and local transport are not in the budget.",
      "No hotel price we have can be used for this trip, so a hotel is not in the budget.",
    ]) expect(renderToStaticMarkup(createElement(PriceWarnings, { assumptions: [note] }))).toContain(note.replaceAll("'", "&#x27;"));
  });
  it("shows nothing when there is nothing to warn about", () => {
    expect(renderToStaticMarkup(createElement(PriceWarnings, { assumptions: ["Meals use a daily average."] }))).toBe("");
  });
  it("does not repeat them in the closed list of assumptions", () => {
    const html = renderToStaticMarkup(createElement(AssumptionsFooter, { assumptions: ["Meals use a daily average.", room, infant] }));
    expect(html).toContain("daily average");
    expect(html).not.toContain(room);
    expect(html).not.toContain(infant);
  });
});
