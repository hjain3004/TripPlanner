import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { JAPAN_ROUTE } from "@/lib/japan-route";
import { StopTicket } from "../StopTicket";

const frontend = fileURLToPath(new URL("../../../../../", import.meta.url));
const { stops } = JSON.parse(readFileSync(join(frontend, "public/landing/japan/stops.json"), "utf8")) as { stops: { poi_id: string }[] };

describe("StopTicket", () => {
  it("covers every stop of the landing scene", () => {
    expect(JAPAN_ROUTE.map(({ id }) => id).sort()).toEqual(stops.map(({ poi_id }) => poi_id).sort());
  });

  it.each(JAPAN_ROUTE)("$id says where, what and when, and shows no money", ({ id, title, place, date }) => {
    const out = renderToStaticMarkup(<StopTicket poiId={id} />);
    for (const part of [`data-testid="ticket-${id}"`, title, place, `Date ${date}`, ">Apr</span>", ">2027</span>"]) expect(out).toContain(part);
    expect(out).not.toMatch(/₹|\$|pts|points|Pay with|fee/i);
  });

  it("shows nothing for a stop that is not on the route", () => {
    expect(renderToStaticMarkup(<StopTicket poiId="nowhere" />)).toBe("");
  });
});
