import type { FilmCutName } from "./shot-film";
import type { ShotAssets, ShotLife } from "./shot-scene";

/** One resting stop of the landing journey: a still, the splat made from it, and the camera move. */
export type CameraPose = {
  /** Metres-like splat units from the original viewpoint: right, up, forward. */
  x: number; y: number; z: number;
};

export type SplatStopConfig = {
  id: string;
  /** Itinerary poi id in the sample report; decides which ticket is shown. Null when the ticket belongs to a later scene. */
  poiId: string | null;
  place: string;
  alt: string;
  still: { large: string; small: string; aspect: number };
  splat: string;
  /** Same framing as the still. Red = water, green = mist, blue = water depth as (ln(z) - 2.5) / 4. */
  mask: string | null;
  /** Focal length stored by SHARP, as a fraction of the still's height. */
  focal: number;
  /** Depth the camera keeps aiming at while it moves. */
  aim: number;
  /** Where the move ends. Must stay inside the tested limits: left 4, right 3, up 2, down 1, forward 8. */
  arrive: CameraPose;
  life: { water: number; mist: number; waterSpeed: number; mistSpeed: number };
};

export const KAWAGUCHIKO: SplatStopConfig = {
  id: "kawaguchiko",
  poiId: null, // its ticket is in the tea room, at the end of JAPAN_SHOT
  place: "Lake Kawaguchiko",
  alt: "Lake Kawaguchiko in soft morning light: a wooden inn and tiled roofs on the shore, a long white bridge, and snow-capped Mount Fuji behind.",
  still: {
    large: "/journey/kawaguchiko/still-2560.webp",
    small: "/journey/kawaguchiko/still-1440.webp",
    aspect: 16 / 9,
  },
  splat: "/journey/kawaguchiko/scene.sog",
  mask: "/journey/kawaguchiko/mask.png",
  focal: 2036.5884 / 1440,
  aim: 47,
  arrive: { x: -2.5, y: 0.6, z: 7 },
  life: { water: 1, mist: 1, waterSpeed: 2.2, mistSpeed: 1 },
};

/** A single camera move from an aerial still to a room, with a ticket at the end. */
export type JourneyShotConfig = {
  id: string;
  poiId: string;
  place: string;
  alt: string;
  roomAlt: string;
  still: { large: string; small: string; portrait: string };
  assets: Omit<ShotAssets, "aerial" | "film">;
  /** The opening still and the film, per cut. The still must be cropped like the film. */
  cuts: Record<FilmCutName, Pick<ShotAssets, "aerial" | "film">>;
  life: ShotLife;
};

export const JAPAN_SHOT: JourneyShotConfig = {
  id: "shot",
  poiId: "kawaguchiko-dining",
  place: "Lake Kawaguchiko",
  alt: "Lake Kawaguchiko from above in low sun: a wooden inn and tiled roofs on the shore, a long white bridge, and snow-capped Mount Fuji behind. Scrolling flies down to the inn and walks inside.",
  roomAlt: "A tatami tea room with a sunken hearth, an iron kettle and cushions, open to a view of Mount Fuji across the lake.",
  still: { large: "/journey/shot/aerial-2560.webp", small: "/journey/shot/aerial-1440.webp", portrait: "/journey/shot/aerial-portrait.webp" },
  cuts: {
    full: { aerial: "/journey/shot/aerial-2560.webp", film: "/journey/shot/film.bin" },
    light: { aerial: "/journey/shot/aerial-1440.webp", film: "/journey/shot/film-light.bin" },
    portrait: { aerial: "/journey/shot/aerial-portrait.webp", film: "/journey/shot/film-portrait.bin" },
  },
  assets: {
    flow: "/journey/shot/flow.webp",
    lifeMask: "/journey/shot/life-mask.png",
    door: "/journey/shot/door.webp",
    corridor: "/journey/shot/corridor.webp",
    room: "/journey/shot/tea-room.webp",
  },
  life: { water: 1, mist: 1, waterSpeed: 2.2, mistSpeed: 1 },
};

export const LAKE = { lat: 35.505, lon: 138.76 };
/** Where the globe starts: from Dubai to Japan. */
export const ASIA = { lat: 19, lon: 98 };
/** Tall windows show a narrow strip of the globe. Around `ASIA` that strip leaves out Japan. */
export const TALL_WINDOW = "(max-aspect-ratio: 4/5)";
export const japanHome = () => (window.matchMedia(TALL_WINDOW).matches ? { lat: 25, lon: 135 } : ASIA);
export const PLACES = [
  { id: 'japan', name: 'Japan', sub: 'Lake Kawaguchiko, Mount Fuji and a tea room', lat: LAKE.lat, lon: LAKE.lon, live: true },
  { id: 'singapore', name: 'Singapore', sub: 'Coming next', lat: 1.283, lon: 103.86, live: false },
  { id: 'dubai', name: 'Dubai', sub: 'Coming later', lat: 25.2, lon: 55.27, live: false },
];
