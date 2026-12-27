import { LONDON, TOKYO, type City } from "../city/cities";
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
  /** Flown through live in Google's 3D on laptops. Without it, or when Google does not answer, `cuts` are shown. */
  city?: City;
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
function withLast(id: string, tallFocus: Focus = 0.5): Record<FilmCutName, OpeningCut> {
  const { full, light, portrait } = importedCuts(id), last = (name: FilmCutName) => `/journey/${id}/last-${name}.webp`;
  return { full: { ...full, last: last("full") }, light: { ...light, last: last("light") }, portrait: { ...portrait, last: last("portrait"), focus: tallFocus } };
}

/** A place without a film. Once one is imported, give it `cuts: importedCuts("<id>")` and describe the film in `alt`. */
function waiting(id: string, place: string, sub: string, lat: number, lon: number, end: Opening["end"]): Opening {
  return { id, place, sub, lat, lon, end, alt: `White clouds in a blue sky. The film of ${place} is still to come.`, cuts: null, screens: 9, focus: 0.5 };
}

/** The planner knows these places but has no prices for them, so nothing here may promise a budget. */
const daysOnly = (place: string, code: string, from?: string): Opening["end"] => ({
  title: `Plan your days in ${place}`,
  text: `Add your dates and get a day-by-day plan. TripWise has no prices for ${place} yet, so it cannot work out the budget.`,
  action: "Plan my trip",
  href: `/plan?quick=1&to=${code}${from ? `&from=${from}` : ""}`,
});

/** The planner has no data for these places, or their list is still too weak to switch on (Dubai, New York), so nothing here may promise a plan. */
const notYet = (place: string): Opening["end"] => ({
  title: `${place} is not in the planner yet`,
  text: "TripWise cannot plan a trip here for now. See how it works for the places it covers.",
  action: "See how it works",
  href: "/how-it-works",
});

/** What the globe shows before the flight: Asia for Singapore, otherwise the place itself, above the words. */
const seenFromAsia = (id: string) => id === "singapore" || id === "tokyo";
export const homeOf = ({ id, lat, lon }: Opening) => (seenFromAsia(id) ? ASIA : { lat: lat - 12, lon: lon + 2 });
/** The first still. It must show the same as `homeOf`; `scripts/globe-still.mjs` makes it. */
export const globeStill = ({ id }: Opening) => `/journey/globe/${seenFromAsia(id) ? "orbit" : `from-${id.replace("-live", "")}`}.webp`;

/** A place on the home page's globe whose film has a page of its own. */
export type Elsewhere = Pick<Opening, "id" | "place" | "sub" | "alt" | "lat" | "lon"> & { href: string; poster: string };

/** What the globe on the home page offers. Only places with a film. */
export const EXPLORE: { ids: readonly string[]; elsewhere: readonly Elsewhere[] } = {
  ids: ["singapore-sunrise", "new-york", "san-francisco", "fuji-rise", "vienna", "milan", "lake-como", "lauterbrunnen", "london", "dubai", "munich"],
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
    end: notYet("New York"),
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
  {
    id: "vienna",
    place: "Vienna",
    sub: "St Stephen's Cathedral",
    alt: "St Stephen's Cathedral from the air, with its patterned tile roof. The camera draws back until the whole spire stands over the old town, with hills behind.",
    lat: 48.208,
    lon: 16.373,
    cuts: withLast("vienna"),
    screens: 7,
    focus: 0.36,
    end: daysOnly("Vienna", "VIE", "vienna"),
  },
  {
    // Filmed upright: the wide cut glides up the front, the tall one shows all of it.
    id: "milan",
    place: "Milan",
    sub: "Evening light on the Duomo",
    alt: "The marble front of Milan Cathedral in low orange sun, and a slow rise past its windows to the spires on the roof.",
    lat: 45.464,
    lon: 9.19,
    cuts: withLast("milan"),
    screens: 6,
    focus: 0.5,
    end: daysOnly("Milan", "MIL", "milan"),
  },
  {
    // Filmed upright too.
    id: "lake-como",
    place: "Lake Como",
    sub: "Varenna from the water",
    alt: "A red wooden motorboat on Lake Como in front of Varenna, then a rise over the coloured houses to the church tower and the green mountain behind.",
    lat: 46.01,
    lon: 9.284,
    cuts: withLast("lake-como"),
    screens: 9,
    focus: 0.5,
    end: { ...daysOnly("Lake Como", "XCO", "lake-como"), title: "Plan your days at Lake Como" },
  },
  {
    id: "lauterbrunnen",
    place: "Lauterbrunnen",
    sub: "Below the Jungfrau",
    alt: "The deep Lauterbrunnen valley between cliffs and autumn woods, and a slow flight towards the snow-covered Jungfrau above it.",
    lat: 46.594,
    lon: 7.908,
    cuts: withLast("lauterbrunnen"),
    screens: 9,
    focus: 0.42,
    end: { ...daysOnly("Interlaken", "XIN", "lauterbrunnen"), title: "Plan your days around Interlaken", text: "TripWise plans Lauterbrunnen and the villages around it from Interlaken. Add your dates and get a day-by-day plan. It has no prices here yet, so it cannot work out the budget." },
  },
  {
    // The clip flies away from the bridge, so it is played backwards.
    id: "london",
    place: "London",
    sub: "Up the Thames to Tower Bridge",
    alt: "The Thames from the air on a clear day, and a flight up the river until Tower Bridge fills the view, with the Shard on the left and the City on the right.",
    lat: 51.505,
    lon: -0.09,
    cuts: withLast("london"),
    screens: 8,
    focus: 0.5,
    end: daysOnly("London", "LON", "london"),
  },
  {
    // The camera hardly moves, so the film pushes in on the tower. The planner's place list for Dubai is switched off.
    id: "dubai",
    place: "Dubai",
    sub: "The Burj Khalifa and Downtown",
    alt: "Downtown Dubai under broken cloud, with wide roads below, and a slow push towards the Burj Khalifa high above the other towers.",
    lat: 25.197,
    lon: 55.274,
    cuts: importedCuts("dubai"),
    screens: 6,
    focus: 0.4,
    end: notYet("Dubai"),
  },
  waiting("paris", "Paris", "The Eiffel Tower and the Seine", 48.858, 2.295, daysOnly("Paris", "PAR")),
  {
    // The phone cut travels sideways with the camera; a still one would lose either the church or the town hall.
    id: "munich",
    place: "Munich",
    sub: "The Frauenkirche and the old town",
    alt: "The two green-domed towers of Munich's Frauenkirche over red roofs, and a flight past them to the New Town Hall on Marienplatz.",
    lat: 48.139,
    lon: 11.573,
    cuts: importedCuts("munich"),
    screens: 8,
    focus: [0.22, 0.78],
    end: notYet("Munich"),
  },
  {
    // For the owner to compare with the film above. Once chosen, `city` moves to the entry "london" and this one goes.
    id: "london-live",
    place: "London",
    sub: "Tower Bridge, Big Ben and Buckingham Palace",
    alt: "London in 3D from the air: up the Thames over Tower Bridge, past St Paul's Cathedral, the London Eye and Big Ben, to Buckingham Palace.",
    lat: 51.505,
    lon: -0.09,
    cuts: withLast("london"),
    city: LONDON,
    screens: 8,
    focus: 0.5,
    end: daysOnly("London", "LON", "london"),
  },
  {
    // The first trial of a live city. Not on the home page.
    id: "tokyo",
    place: "Tokyo",
    sub: "Over Shinjuku",
    alt: "Tokyo in 3D from the air: past the garden Shinjuku Gyoen and round the towers of Shinjuku.",
    lat: 35.69,
    lon: 139.7,
    cuts: null,
    city: TOKYO,
    screens: 9,
    focus: 0.5,
    end: notYet("Tokyo"),
  },
  waiting("yellowstone", "Yellowstone", "Grand Prismatic Spring", 44.525, -110.838, notYet("Yellowstone")),
  waiting("yosemite", "Yosemite", "El Capitan and Half Dome", 37.716, -119.677, notYet("Yosemite")),
  waiting("bryce-canyon", "Bryce Canyon", "The amphitheatre of hoodoos", 37.623, -112.166, notYet("Bryce Canyon")),
  waiting("zion", "Zion", "The canyon between red walls", 37.269, -112.948, notYet("Zion")),
  waiting("arches", "Arches", "Delicate Arch", 38.744, -109.499, notYet("Arches")),
];

/** The opening a visitor has just flown, if its last picture can stay behind the planner. Anything else is ignored. */
export const arrivalFrom = (id: string | null) => OPENINGS.find((opening) => opening.id === id && opening.cuts?.full.last) ?? null;
