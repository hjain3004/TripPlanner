import type { PictureFile } from "../picture-film";
import type { FilmCutName } from "../shot-film";
import { FILM_SIZES } from "../singapore/sg-film";

/** One encoding of a film, with the still that stands in for it. The still is the film's first picture. */
export type OpeningCut = {
  film: PictureFile;
  poster: string;
  /** Replaces the opening's own `focus`, for a cut that is already cropped around it. */
  focus?: number;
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
  /** The part of the picture tall windows keep, 0 (left) to 1 (right). */
  focus: number;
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
  // These three wait for their films. Once one is imported: `cuts: importedCuts("<id>")`, and describe the film in `alt`.
  {
    id: "new-york",
    place: "New York",
    sub: "The tip of Manhattan",
    alt: "White clouds in a blue sky. The film of New York is still to come.",
    lat: 40.706,
    lon: -74.012,
    cuts: null,
    screens: 9,
    focus: 0.5,
    end: {
      title: "Plan your days in New York",
      text: "Add your dates and get a day-by-day plan. TripWise has no prices for New York yet, so it cannot work out the budget.",
      action: "Plan my trip",
      href: "/plan?quick=1&to=NYC",
    },
  },
  {
    id: "london",
    place: "London",
    sub: "Along the Thames",
    alt: "White clouds in a blue sky. The film of London is still to come.",
    lat: 51.505,
    lon: -0.09,
    cuts: null,
    screens: 9,
    focus: 0.5,
    end: {
      title: "Plan your days in London",
      text: "Add your dates and get a day-by-day plan. TripWise has no prices for London yet, so it cannot work out the budget.",
      action: "Plan my trip",
      href: "/plan?quick=1&to=LON",
    },
  },
  {
    id: "san-francisco",
    place: "San Francisco",
    sub: "The Golden Gate",
    alt: "White clouds in a blue sky. The film of San Francisco is still to come.",
    lat: 37.82,
    lon: -122.478,
    cuts: null,
    screens: 9,
    focus: 0.5,
    // The planner has no San Francisco data, so nothing here may promise a plan.
    end: {
      title: "San Francisco is not in the planner yet",
      text: "TripWise cannot plan a trip here for now. The home page shows how it works for the places it covers.",
      action: "Go to the TripWise home page",
      href: "/",
    },
  },
];
