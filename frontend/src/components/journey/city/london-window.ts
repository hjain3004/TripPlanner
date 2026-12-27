import { LONDON, type City, type Spot } from "./cities";

const SECONDS = 43;
/** The first sight begins once the clouds are behind the camera. Then every sight has the same time. */
const FIRST = 3;
const EACH = (SECONDS - FIRST) / 5;
/** While a sight is told about, the eye stays on it: two poses in a row with the same aim. */
const BRIDGE: Spot = [51.5055, -0.0754, 42];
const DOME: Spot = [51.5138, -0.0984, 72];
const WHEEL: Spot = [51.5033, -0.1196, 72];
const BIG_BEN: Spot = [51.50073, -0.12463, 62];
const PALACE: Spot = [51.50136, -0.14189, 18];
const LINES = [
  ["tower-bridge", "Opened in 1894. The road still lifts for tall boats."],
  ["st-pauls", "Christopher Wren's great dome."],
  ["eye", "135 metres high. One turn takes about 30 minutes."],
  ["big-ben", "The name of the bell. The tower is the Elizabeth Tower."],
  ["palace", "The King's official London home."],
] as const;

/**
 * London from the plane window. The same city, flown by the clock: a slow look at each sight, and a quick way on to the next,
 * so that a sight, its words and its line at the bottom begin and end together.
 */
export const LONDON_FROM_WINDOW: City = {
  ...LONDON,
  seconds: SECONDS,
  flight: [
    { at: 0, eye: [51.503, -0.043, 760], aim: [51.507, -0.082, 60] },
    { at: 3, eye: [51.5033, -0.0575, 360], aim: [51.5061, -0.0775, 48] },
    { at: 5.5, eye: [51.5038, -0.066, 172], aim: BRIDGE },
    { at: 8.8, eye: [51.5046, -0.0708, 102], aim: BRIDGE },
    { at: 11, eye: [51.5066, -0.0795, 124], aim: [51.5112, -0.0925, 72] },
    { at: 13.4, eye: [51.509, -0.0887, 138], aim: DOME },
    { at: 17.6, eye: [51.5113, -0.0966, 120], aim: DOME },
    { at: 19.8, eye: [51.5108, -0.1033, 130], aim: [51.5108, -0.112, 74] },
    { at: 22, eye: [51.5088, -0.1098, 124], aim: WHEEL },
    { at: 26.2, eye: [51.506, -0.1166, 100], aim: WHEEL },
    { at: 28.2, eye: [51.5052, -0.1197, 97], aim: [51.5015, -0.1235, 64] },
    { at: 30, eye: [51.5042, -0.1214, 95], aim: BIG_BEN },
    { at: 34, eye: [51.5027, -0.1231, 86], aim: BIG_BEN },
    { at: 36, eye: [51.5026, -0.128, 116], aim: [51.5013, -0.1375, 36] },
    { at: 38.2, eye: [51.5028, -0.1335, 86], aim: PALACE },
    { at: SECONDS, eye: [51.50272, -0.1385, 54], aim: PALACE },
  ],
  chapters: LINES.map(([id, line], i) => ({ id, line, from: (FIRST + EACH * i) / SECONDS, to: (FIRST + EACH * (i + 1)) / SECONDS })),
  seat: { eye: [51.5118, -0.1135, 430], aim: [51.5015, -0.1222, 40] },
};
