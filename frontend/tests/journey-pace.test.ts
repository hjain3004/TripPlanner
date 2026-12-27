import { describe, expect, it } from "vitest";
import { pace } from "../src/components/journey/scroll-pace";
import { FLIGHT_TRAVEL } from "../src/components/journey/singapore/sg-film";
import { travelAt } from "../src/components/journey/singapore/sg-timeline";
import { shotAt } from "../src/components/journey/shot-timeline";

const steps = Array.from({ length: 401 }, (_, i) => i / 400);

describe("journey pace", () => {
  it("adds and removes scrolling only inside its stretches", () => {
    const move = pace(10, [{ from: 0, to: 1, by: 0.5 }, { from: 4, to: 6, by: -0.7 }]);
    expect(move.length).toBeCloseTo(9.8);
    expect(move.at(0)).toBeCloseTo(0);
    expect(move.at(1.5)).toBeCloseTo(1);
    expect(move.at(3.5)).toBeCloseTo(3);
    expect(move.at(5.8)).toBeCloseTo(6);
    expect(move.at(9.8)).toBeCloseTo(10);
  });

  it("flies over Singapore from the first picture to the last without turning back", () => {
    const travel = steps.map(travelAt);
    expect(travel[0]).toBeCloseTo(0);
    expect(travel.at(-1)).toBeCloseTo(FLIGHT_TRAVEL.at(-1) ?? 0);
    travel.slice(1).forEach((value, i) => expect(value).toBeGreaterThanOrEqual((travel[i] ?? 0) - 1e-6));
  });

  it("walks from the lake to the tea room without turning back", () => {
    const walk = steps.map(shotAt).flatMap((at) => (at.part === "walk" ? [at.toDoor] : []));
    expect(walk.at(-1)).toBeCloseTo(-0.3 - 0.6833);
    walk.slice(1).forEach((value, i) => expect(value).toBeLessThanOrEqual((walk[i] ?? 0) + 1e-6));
  });
});
