import { describe, expect, it } from "vitest";
import { DAYS } from "@/components/journey/day/days";
import { keepInside, sightOf } from "@/components/journey/day/look";
import { ROOMS, creditOf, roomsIn, roomsOf, titleOf, toggled } from "@/components/journey/inside/rooms";

const room = (id: string) => {
  const [found] = roomsOf([id]);
  if (!found) throw new Error(`no room ${id}`);
  return found;
};

describe("rooms and places to go into", () => {
  it("are sixteen, each with its own name, in a city that is flown over", () => {
    expect(new Set(ROOMS.map(({ id }) => id)).size).toBe(16);
    expect(DAYS.map(({ id }) => roomsIn(id).length)).toEqual([2, 6, 3, 3, 2]);
  });

  it("are entered from a stop of their own city", () => {
    for (const day of DAYS) for (const { inside = [] } of day.stops) {
      expect(roomsOf(inside).map(({ city }) => city)).toEqual(inside.map(() => day.id));
      expect(roomsOf(inside)).toHaveLength(inside.length);
    }
  });

  it("offer the three rooms of Marina Bay Sands together", () => {
    const stop = DAYS.find(({ id }) => id === "singapore")?.stops.find(({ name }) => name === "Marina Bay Sands");
    expect(roomsOf(stop?.inside ?? []).map(({ name }) => name)).toEqual(["Classic room", "Club room", "Corner suite"]);
  });

  it("never show a price", () => {
    for (const { line, pay = "" } of ROOMS) expect(`${line} ${pay}`).not.toMatch(/[$€£₹]|\bfrom \d/);
  });

  it("say how a hotel can be paid for", () => {
    for (const { kind, pay } of ROOMS) expect(Boolean(pay)).toBe(kind === "stay");
  });

  it("are honest about what they are", () => {
    expect(creditOf(room("savoy"))).toBe("Our own 3D drawing, not a photo. TripWise is not connected to The Savoy.");
    expect(creditOf(room("central-park"))).toBe("Our own 3D drawing, not a photo.");
    expect(creditOf(room("inn"))).toBe("Our own 3D drawing of an invented place.");
  });

  it("are named with the hotel first", () => expect(titleOf(room("club"))).toBe("Marina Bay Sands, club room"));
});

describe("rooms in the trip", () => {
  it("can be put in and taken out", () => {
    expect(toggled([], room("pool"))).toEqual(["pool"]);
    expect(toggled(["pool", "club"], room("pool"))).toEqual(["club"]);
  });
  it("keep one bed in each city", () => {
    expect(toggled(["classic", "pool", "savoy"], room("raffles"))).toEqual(["pool", "savoy", "raffles"]);
  });
});

describe("turning the head where the scenery ends", () => {
  it.each(ROOMS.map((each) => [each.id, each.look] as const))("%s: no window shows more than was drawn", (_, look) => {
    const { left, right, up } = look.ends ?? { left: look.sides, right: look.sides, up: look.up };
    for (const part of [{ width: 1, height: 1 }, { width: 0.7, height: 1 }, { width: 1, height: 0.6 }]) {
      const sight = sightOf(look, 16 / 9, part);
      for (const yaw of [-500, 500]) for (const pitch of [-90, 0, 90]) {
        const held = keepInside(look, sight, yaw, pitch), tilt = ((look.pitch + held.pitch) * Math.PI) / 180;
        for (const x of [-sight.x, sight.x]) for (const y of [-sight.y, 0, sight.y]) {
          const ahead = Math.cos(tilt) - y * Math.sin(tilt), high = Math.sin(tilt) + y * Math.cos(tilt);
          const across = held.yaw + (Math.atan2(x, ahead) * 180) / Math.PI;
          // Straight ahead is always allowed: that is how the film ends.
          if (Math.abs(held.yaw) > 0) {
            expect(across).toBeGreaterThan(-left - 0.01);
            expect(across).toBeLessThan(right + 0.01);
          }
          expect((Math.atan2(high, Math.hypot(x, ahead)) * 180) / Math.PI).toBeLessThan(up + 0.01);
        }
      }
    }
  });

  it("leaves room to look around everywhere", () => {
    for (const { id, look } of ROOMS) {
      const sight = sightOf(look, 16 / 9, { width: 1, height: 1 });
      expect(keepInside(look, sight, 500, 0).yaw - keepInside(look, sight, -500, 0).yaw, id).toBeGreaterThan(25);
    }
  });
});
