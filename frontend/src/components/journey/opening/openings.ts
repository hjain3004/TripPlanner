import type { PictureFile } from "../picture-film";
import type { FilmCutName } from "../shot-film";
import { FILM_SIZES } from "../singapore/sg-film";
import type { Focus } from "./opening-path";
import { ASIA, JAPAN_SHOT, LAKE } from "../stops";

/** One encoding of a film, with the still that stands in for it. The still is the film's first picture. */
export type OpeningCut = {
  film: PictureFile;
  poster: string;
  /** The film's last picture. It stays behind the planner when the card leads there with `&from=<id>`. */
  last?: string;
  /** Replaces the opening's own `focus`, for a cut that is already cropped around it. */
  focus?: Focus;
};

/** Everything that differs between two destinations. A new one needs its film files and an entry in `OPENINGS`. */
export type Opening = {
  id: string;
  place: string;
  /** Shown under the name on the globe. */
  sub: string;
  /** What the picture shows at the end, for people who cannot see it. */
  alt: string;
  lat: number;
  lon: number;
  /**
   * `light` and `portrait` are optional: without them phones and slow connections get `full`.
   * Null until there is a film: the flight then ends among the clouds and says the film is still to come.
   */
  cuts: ({ full: OpeningCut } & Partial<Record<FilmCutName, OpeningCut>>) | null;
  /** Screen heights of scrolling for the film. More is slower. Not used without a film. */
  screens: number;
  /** The part of the picture tall windows keep. */
  focus: Focus;
  end: { title: string; text: string; action: string; href: string };
};

/** The files `scripts/import-film.mjs` writes for a destination. */
export function importedCuts(id: string): Record<FilmCutName, OpeningCut> {
  const cut = (name: FilmCutName): OpeningCut => ({
    film: { src: `/journey/${id}/film-${name}.bin`, name: "TWFILM2" },
    poster: `/journey/${id}/poster-${name}.webp`,
  });
  return { full: cut("full"), light: cut("light"), portrait: { ...cut("portrait"), focus: 0.5 } };
}

/** The same with the last pictures, for an opening whose card leads into the planner in one movement. */
function withLast(id: string, tallFocus: Focus): Record<FilmCutName, OpeningCut> {
  const { full, light, portrait } = importedCuts(id), last = (name: FilmCutName) => `/journey/${id}/last-${name}.webp`;
  return { full: { ...full, last: last("full") }, light: { ...light, last: last("light") }, portrait: { ...portrait, last: last("portrait"), focus: tallFocus } };
}

/** A place without a film. Once one is imported, give it `cuts: importedCuts("<id>")` and describe the film in `alt`. */
function waiting(id: string, place: string, sub: string, lat: number, lon: number, end: Opening["end"]): Opening {
  return { id, place, sub, lat, lon, end, alt: `White clouds in a blue sky. The film of ${place} is still to come.`, cuts: null, screens: 9, focus: 0.5 };
}

/** The planner knows these places but has no prices for them, so nothing here may promise a budget. */
const daysOnly = (place: string, code: string): Opening["end"] => ({
  title: `Plan your days in ${place}`,
  text: `Add your dates and get a day-by-day plan. TripWise has no prices for ${place} yet, so it cannot work out the budget.`,
  action: "Plan my trip",
  href: `/plan?quick=1&to=${code}`,
});

/** The planner has no data for these places, so nothing here may promise a plan. */
const notYet = (place: string): Opening["end"] => ({
  title: `${place} is not in the planner yet`,
  text: "TripWise cannot plan a trip here for now. See how it works for the places it covers.",
  action: "See how it works",
  href: "/how-it-works",
});

/** What the globe shows before the flight: Asia for Singapore, otherwise the place itself, above the words. */
export const homeOf = ({ id, lat, lon }: Opening) => (id === "singapore" ? ASIA : { lat: lat - 12, lon: lon + 2 });
/** The first still. It must show the same as `homeOf`; `scripts/globe-still.mjs` makes it. */
export const globeStill = ({ id }: Opening) => `/journey/globe/${id === "singapore" ? "orbit" : `from-${id}`}.webp`;

/** A place on the home page's globe whose film has a page of its own. */
export type Elsewhere = Pick<Opening, "id" | "place" | "sub" | "alt" | "lat" | "lon"> & { href: string; poster: string };

/** What the globe on the home page offers. Only places with a film. */
export const EXPLORE: { ids: readonly string[]; elsewhere: readonly Elsewhere[] } = {
  ids: ["singapore-sunrise", "new-york", "san-francisco", "fuji-rise"],
  elsewhere: [{
    id: "japan",
    place: "Japan",
    sub: "Lake Kawaguchiko and a tea room",
    alt: JAPAN_SHOT.alt.replace(/ Scrolling .*$/, ""),
    lat: LAKE.lat,
    lon: LAKE.lon,
    href: "/journey?fly=1",
    poster: JAPAN_SHOT.still.small,
  }],
};

export const OPENINGS: readonly Opening[] = [
  {
    id: "singapore",
    place: "Singapore",
    sub: "Marina Bay and the Supertrees",
    alt: "Marina Bay in early sun, then a flight over the water to the raised walkway between the Supertrees at Gardens by the Bay.",
    lat: 1.283,
    lon: 103.86,
    // The film made for /journey/singapore. Only its full cut does not list its own pictures.
    cuts: {
      ...importedCuts("singapore"),
      full: {
        film: { src: "/journey/singapore/film.bin", name: "TWFILM1", unlisted: { first: "/journey/singapore/start.webp", sizes: FILM_SIZES } },
        poster: "/journey/singapore/start.webp",
      },
    },
    screens: 9,
    focus: 0.5,
    end: {
      title: "Plan Singapore with your own cards",
      text: "Add your dates and the cards you hold. The planner works out the budget and which card to use for each booking.",
      action: "Plan my trip",
      href: "/plan?quick=1&to=SIN",
    },
  },
  {
    // A trial of a longer camera move for the blossom page. /journey/fuji stays as it is until the owner chooses.
    id: "fuji-rise",
    place: "Mount Fuji",
    sub: "Over the cherry blossom",
    alt: "An illustrated spring morning above Fujiyoshida: the camera rises out of cherry trees in flower, past the roof of a red five-storey pagoda, to snow-capped Mount Fuji.",
    lat: LAKE.lat,
    lon: LAKE.lon,
    cuts: importedCuts("fuji-rise"),
    screens: 7,
    focus: 0.5,
    end: {
      title: "Ready to plan Japan?",
      text: "Open a sample trip from Delhi, 4 to 8 April 2027, with the card to use for each booking. Blossom comes at a slightly different time each year.",
      action: "Plan this trip",
      href: "/journey/plan",
    },
  },
  {
    // Real aerial film. A second look at Singapore; /journey/singapore stays the main one until the owner chooses.
    id: "singapore-sunrise",
    place: "Singapore",
    sub: "Sunrise over Marina Bay",
    alt: "Sunrise from the air: past the towers of the financial district to Marina Bay Sands, with ships at anchor on a golden sea.",
    lat: 1.283,
    lon: 103.86,
    // On a phone the sun drifts to the right, so the view follows it. The hotel stays in the picture.
    cuts: withLast("singapore-sunrise", [0.46, 0.65]),
    screens: 8,
    focus: 0.42,
    end: {
      title: "Plan Singapore with your own cards",
      text: "Add your dates and the cards you hold. The planner works out the budget and which card to use for each booking.",
      action: "Plan my trip",
      href: "/plan?quick=1&to=SIN&from=singapore-sunrise",
    },
  },
  {
    // The clip flies away from the city, so it is played backwards.
    id: "new-york",
    place: "New York",
    sub: "The tip of Manhattan",
    alt: "Lower Manhattan from the air under a pink sky, then a flight in over the harbour until the towers fill the view.",
    lat: 40.706,
    lon: -74.012,
    cuts: importedCuts("new-york"),
    screens: 10,
    focus: 0.45,
    end: daysOnly("New York", "NYC"),
  },
  {
    // Played backwards too, with a push-in, because the camera hardly moves.
    id: "san-francisco",
    place: "San Francisco",
    sub: "The Golden Gate",
    alt: "A sea of blue fog under a pink sky, and a slow flight towards a red tower of the Golden Gate Bridge standing out of it.",
    lat: 37.82,
    lon: -122.478,
    cuts: importedCuts("san-francisco"),
    screens: 7,
    focus: 0.7,
    end: notYet("San Francisco"),
  },
  waiting("london", "London", "Along the Thames", 51.505, -0.09, daysOnly("London", "LON")),
  waiting("dubai", "Dubai", "The Burj Khalifa and Downtown", 25.197, 55.274, daysOnly("Dubai", "DXB")),
  waiting("paris", "Paris", "The Eiffel Tower and the Seine", 48.858, 2.295, daysOnly("Paris", "PAR")),
  waiting("vienna", "Vienna", "Schönbrunn and the old town", 48.208, 16.373, notYet("Vienna")),
  waiting("lake-como", "Lake Como", "Bellagio and the mountains", 45.987, 9.262, notYet("Lake Como")),
  waiting("lauterbrunnen", "Lauterbrunnen", "The valley of waterfalls", 46.594, 7.908, notYet("Lauterbrunnen")),
  waiting("munich", "Munich", "The Frauenkirche and the Alps", 48.139, 11.573, notYet("Munich")),
  waiting("yellowstone", "Yellowstone", "Grand Prismatic Spring", 44.525, -110.838, notYet("Yellowstone")),
  waiting("yosemite", "Yosemite", "El Capitan and Half Dome", 37.716, -119.677, notYet("Yosemite")),
  waiting("bryce-canyon", "Bryce Canyon", "The amphitheatre of hoodoos", 37.623, -112.166, notYet("Bryce Canyon")),
  waiting("zion", "Zion", "The canyon between red walls", 37.269, -112.948, notYet("Zion")),
  waiting("arches", "Arches", "Delicate Arch", 38.744, -109.499, notYet("Arches")),
];

/** The opening a visitor has just flown, if its last picture can stay behind the planner. Anything else is ignored. */
export const arrivalFrom = (id: string | null) => OPENINGS.find((opening) => opening.id === id && opening.cuts?.full.last) ?? null;
