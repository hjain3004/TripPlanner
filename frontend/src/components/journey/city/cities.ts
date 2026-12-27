/** Latitude, longitude, and metres above the city's own zero height. */
export type Spot = readonly [lat: number, lon: number, up: number];
/** Where the camera is and what it looks at. `at`: when, in seconds of the flight. Either every pose of a flight has it or none. */
export type Pose = { eye: Spot; aim: Spot; at?: number };

/** Everything that differs between two cities flown through in Google's photographed 3D. */
export type City = {
  /** The middle of the map. `height` is the city's zero height in metres above the ellipsoid Google measures from. */
  centre: { lat: number; lon: number; height: number };
  /** The flight. The camera slows down by itself when it gets low. */
  flight: readonly Pose[];
  /** Seconds the flight takes by itself, and its length in screens for people who scroll. */
  seconds: number;
  screens: number;
  /** Which way the light comes from: degrees clockwise from north, and above the horizon. Match the shadows in the pictures. */
  sun: { from: number; up: number };
  /** The river: the height of its surface, how wide it may get to either side, and its course. Ground outside is never flooded. */
  river?: { level: number; reach: number; course: readonly (readonly [lat: number, lon: number])[] };
  /** What the visitor can fly on to at the end. `up` in `at` is where the name hangs. */
  places: readonly { id: string; name: string; sub: string; at: Spot; view: Spot }[];
  /** For the flight from the plane window: what is told about which place, from and to as shares of the flight. Each begins where the last one ends. */
  chapters?: readonly { id: string; from: number; to: number; line: string }[];
  /** What lies outside the plane window at the end. */
  seat?: Pose;
};

export const LONDON: City = {
  centre: { lat: 51.506, lon: -0.112, height: 48 },
  flight: [
    { eye: [51.503, -0.04, 820], aim: [51.5075, -0.088, 60] },
    { eye: [51.5033, -0.0545, 420], aim: [51.507, -0.087, 50] },
    { eye: [51.5038, -0.0655, 170], aim: [51.5063, -0.081, 45] },
    { eye: [51.5049, -0.0725, 98], aim: [51.5068, -0.084, 48] },
    { eye: [51.5062, -0.0785, 96], aim: [51.5092, -0.092, 55] },
    { eye: [51.5081, -0.0875, 118], aim: [51.5128, -0.099, 65] },
    { eye: [51.5093, -0.097, 135], aim: [51.5115, -0.1085, 60] },
    { eye: [51.5097, -0.1065, 135], aim: [51.5062, -0.119, 70] },
    { eye: [51.5087, -0.1148, 118], aim: [51.5035, -0.1205, 72] },
    { eye: [51.5062, -0.1199, 100], aim: [51.501, -0.1238, 62] },
    { eye: [51.5025, -0.1223, 84], aim: [51.5002, -0.1251, 62] },
    { eye: [51.5019, -0.1268, 112], aim: [51.501, -0.1355, 45] },
    { eye: [51.5028, -0.1328, 105], aim: [51.5014, -0.1418, 22] },
    { eye: [51.50272, -0.1385, 54], aim: [51.50136, -0.14189, 18] },
  ],
  seconds: 44,
  screens: 18,
  sun: { from: 200, up: 42 },
  river: {
    level: 1.2,
    reach: 230,
    course: [
      [51.4925, -0.0325], [51.5025, -0.0275], [51.5085, -0.0375], [51.506, -0.047], [51.5015, -0.056], [51.5038, -0.068], [51.5056, -0.0755],
      [51.5078, -0.084], [51.5088, -0.0945], [51.5096, -0.1045], [51.508, -0.1155], [51.5035, -0.1215], [51.496, -0.124], [51.4875, -0.127],
      [51.4845, -0.139], [51.4845, -0.151],
    ],
  },
  places: [
    { id: "big-ben", name: "Big Ben", sub: "And Parliament", at: [51.50073, -0.12463, 100], view: [51.5023, -0.1209, 82] },
    { id: "eye", name: "London Eye", sub: "The giant wheel", at: [51.5033, -0.1196, 140], view: [51.5046, -0.1246, 96] },
    { id: "palace", name: "Buckingham Palace", sub: "The King's London home", at: [51.50136, -0.14189, 34], view: [51.50272, -0.1385, 54] },
    { id: "hyde-park", name: "Hyde Park", sub: "Lake, lawns and trees", at: [51.5055, -0.163, 24], view: [51.5022, -0.1525, 170] },
    { id: "tower-bridge", name: "Tower Bridge", sub: "Over the Thames", at: [51.5055, -0.0754, 78], view: [51.5042, -0.0708, 60] },
    { id: "st-pauls", name: "St Paul's Cathedral", sub: "The great dome", at: [51.5138, -0.0984, 122], view: [51.5127, -0.0954, 104] },
  ],
};

export const TOKYO: City = {
  centre: { lat: 35.6903, lon: 139.6995, height: 77 },
  flight: [
    { eye: [35.7007, 139.7316, 980], aim: [35.688, 139.6918, 60] },
    { eye: [35.6937, 139.7189, 640], aim: [35.689, 139.6924, 90] },
    { eye: [35.6847, 139.7079, 440], aim: [35.6905, 139.6938, 110] },
    { eye: [35.6816, 139.6978, 380], aim: [35.6908, 139.6942, 120] },
    { eye: [35.6829, 139.6876, 400], aim: [35.6907, 139.6959, 110] },
  ],
  seconds: 18,
  screens: 9,
  sun: { from: 225, up: 35 },
  places: [
    { id: "gyoen", name: "Shinjuku Gyoen", sub: "Garden", at: [35.6852, 139.71, 45], view: [35.6815, 139.7135, 230] },
    { id: "kabukicho", name: "Kabukicho", sub: "Food and nightlife", at: [35.6951, 139.702, 150], view: [35.6912, 139.7055, 230] },
    { id: "omoide", name: "Omoide Yokocho", sub: "Alley of small grills", at: [35.6931, 139.6995, 60], view: [35.6905, 139.7035, 210] },
    { id: "tocho", name: "Tokyo Metropolitan Government Building", sub: "Observation deck", at: [35.6896, 139.6921, 262], view: [35.6862, 139.6965, 290] },
  ],
};
