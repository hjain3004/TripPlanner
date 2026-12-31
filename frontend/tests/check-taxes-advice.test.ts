import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { TransferPlanPanel } from "../src/components/product/transfer-plan-panel";
import { createCheckTaxesReport } from "../src/mocks/handlers";

const text = renderToStaticMarkup(createElement(TransferPlanPanel, { advice: createCheckTaxesReport().transfer_advice!, currency: "INR" }))
  .replace(/<[^>]+>/g, " ").replace(/&#x27;/g, "'").replace(/\s+/g, " ");

describe("points advice when the airline does not list taxes", () => {
  it("says to check taxes first and gives the limit", () => {
    for (const part of ["Check taxes first", "₹13,400 or less in total", "Not in the airline's price list"]) expect(text).toContain(part);
  });

  it("marks every figure as before taxes and uses real program names", () => {
    for (const part of ["Value per point, before taxes", "Savings vs cash, before taxes", "Effective cost, before taxes", "Air India Maharaja Club"]) expect(text).toContain(part);
    expect(text).not.toContain("maharaja-club");
  });
});
