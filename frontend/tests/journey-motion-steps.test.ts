import { describe, expect, it } from "vitest";
import { readSteps } from "../src/components/journey/motion-steps";

const file = (steps: { scale: number; bytes: number[] }[], name = "TWMOVE01") => {
  const out = new Uint8Array(12 + 8 * steps.length + steps.reduce((sum, { bytes }) => sum + bytes.length, 0)), view = new DataView(out.buffer);
  out.set(new TextEncoder().encode(name));
  view.setUint32(8, steps.length, true);
  let at = 12 + 8 * steps.length;
  steps.forEach(({ scale, bytes }, i) => { view.setUint32(12 + 8 * i, bytes.length, true); view.setFloat32(16 + 8 * i, scale, true); out.set(bytes, at); at += bytes.length; });
  return out.buffer;
};

describe("the motion file of a film", () => {
  it("gives every step its own scale and picture", async () => {
    const steps = readSteps(file([{ scale: 0.5, bytes: [1, 2, 3] }, { scale: 0.25, bytes: [9] }]));
    expect(steps.map(({ scale }) => scale)).toEqual([0.5, 0.25]);
    expect(steps.map(({ blob }) => blob.size)).toEqual([3, 1]);
  });
  it("refuses another file", () => expect(() => readSteps(file([], "TWDAYS01"))).toThrow("not a motion file"));
  it("refuses a file that was cut off", () => {
    const whole = file([{ scale: 1, bytes: [1, 2, 3, 4] }]);
    expect(() => readSteps(whole.slice(0, -1))).toThrow("cut off");
    expect(() => readSteps(whole.slice(0, 14))).toThrow("cut off");
    expect(() => readSteps(new ArrayBuffer(4))).toThrow("not a motion file");
  });
});
