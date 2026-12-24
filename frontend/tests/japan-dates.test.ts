import { describe, expect, it } from "vitest";
import { LAKE_DAY, loadTrip } from "../src/components/planner/trip-data";

describe("dates of the sample Japan trip", () => {
  it("has a map view for each of the five days, and a lake day that visits the lake", () => {
    const { report, days } = loadTrip();
    expect(days.map(({ date }) => date)).toEqual(["2027-04-04", "2027-04-05", "2027-04-06", "2027-04-07", "2027-04-08"]);
    expect([report.trip_spec?.start_date, report.trip_spec?.end_date]).toEqual([days[0]?.date, days.at(-1)?.date]);
    expect(days.find(({ date }) => date === LAKE_DAY)?.itemIds).toContain("kawaguchiko-lakeshore");
  });
});
